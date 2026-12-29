"""Persistence layer with Supabase Postgres REST backend and local SQLite WAL fallback."""

from __future__ import annotations

import datetime as dt
import json
import logging
import re
import sqlite3
import threading
import uuid
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

import httpx

from etlgraph.config import Settings

logger = logging.getLogger("etlgraph.storage")


def _utc_now_iso() -> str:
    return dt.datetime.now(dt.UTC).isoformat()


class StorageBackend(ABC):
    backend_name: str

    @abstractmethod
    def consume_rate_limit(self, bucket_key: str, limit: int, window_seconds: int = 60) -> tuple[bool, int]:
        raise NotImplementedError

    @abstractmethod
    def upsert_batch(self, batch: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    def get_batch(self, workspace_id: str, batch_id: str) -> dict[str, Any] | None:
        raise NotImplementedError

    @abstractmethod
    def list_batches(self, workspace_id: str, limit: int = 25, offset: int = 0) -> tuple[list[dict[str, Any]], int]:
        raise NotImplementedError

    @abstractmethod
    def delete_batch(self, workspace_id: str, batch_id: str) -> bool:
        raise NotImplementedError

    @abstractmethod
    def commit_batch_atomic(
        self,
        workspace_id: str,
        batch_id: str,
        batch_update: dict[str, Any],
        clean_records: list[dict[str, Any]],
        quarantine_rows: list[dict[str, Any]],
    ) -> dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    def list_clean_records(
        self,
        workspace_id: str,
        batch_id: str | None = None,
        target_schema: str | None = None,
        search: str | None = None,
        limit: int = 25,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        raise NotImplementedError

    @abstractmethod
    def list_quarantine(
        self,
        workspace_id: str,
        batch_id: str | None = None,
        issue_code: str | None = None,
        limit: int = 25,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        raise NotImplementedError


class SQLiteStorage(StorageBackend):
    backend_name = "sqlite_wal"

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        self._lock = threading.Lock()
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS etlgraph_batches (
                    batch_id TEXT PRIMARY KEY,
                    workspace_id TEXT NOT NULL DEFAULT 'demo',
                    filename TEXT NOT NULL,
                    source_format TEXT NOT NULL DEFAULT 'csv',
                    target_schema TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'awaiting_review',
                    total_rows INTEGER NOT NULL DEFAULT 0,
                    clean_rows INTEGER NOT NULL DEFAULT 0,
                    fixed_rows INTEGER NOT NULL DEFAULT 0,
                    quarantined_rows INTEGER NOT NULL DEFAULT 0,
                    duplicates_skipped INTEGER NOT NULL DEFAULT 0,
                    encoding_used TEXT NOT NULL DEFAULT 'utf-8',
                    delimiter_used TEXT NOT NULL DEFAULT ',',
                    date_locale TEXT NOT NULL DEFAULT 'auto',
                    mapping_json TEXT NOT NULL DEFAULT '[]',
                    anomalies_json TEXT NOT NULL DEFAULT '[]',
                    policy_json TEXT NOT NULL DEFAULT '{}',
                    summary_json TEXT NOT NULL DEFAULT '{}',
                    custom_schema_json TEXT,
                    raw_payload_json TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    committed_at TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_batches_ws_created
                    ON etlgraph_batches (workspace_id, created_at DESC);

                CREATE TABLE IF NOT EXISTS etlgraph_clean_records (
                    id TEXT PRIMARY KEY,
                    batch_id TEXT NOT NULL REFERENCES etlgraph_batches (batch_id) ON DELETE CASCADE,
                    workspace_id TEXT NOT NULL DEFAULT 'demo',
                    target_schema TEXT NOT NULL,
                    record_key TEXT NOT NULL,
                    normalized_json TEXT NOT NULL,
                    rag_text TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE (workspace_id, record_key)
                );
                CREATE INDEX IF NOT EXISTS idx_clean_ws_updated
                    ON etlgraph_clean_records (workspace_id, updated_at DESC);
                CREATE INDEX IF NOT EXISTS idx_clean_batch
                    ON etlgraph_clean_records (batch_id);

                CREATE TABLE IF NOT EXISTS etlgraph_quarantine (
                    id TEXT PRIMARY KEY,
                    batch_id TEXT NOT NULL REFERENCES etlgraph_batches (batch_id) ON DELETE CASCADE,
                    workspace_id TEXT NOT NULL DEFAULT 'demo',
                    row_index INTEGER NOT NULL,
                    raw_json TEXT NOT NULL,
                    attempted_json TEXT NOT NULL DEFAULT '{}',
                    issues TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_quarantine_ws_created
                    ON etlgraph_quarantine (workspace_id, created_at DESC);
                CREATE INDEX IF NOT EXISTS idx_quarantine_batch
                    ON etlgraph_quarantine (batch_id, row_index);

                CREATE TABLE IF NOT EXISTS etlgraph_rate_limits (
                    bucket_key TEXT NOT NULL,
                    window_start INTEGER NOT NULL,
                    request_count INTEGER NOT NULL DEFAULT 1,
                    PRIMARY KEY (bucket_key, window_start)
                );
                """
            )

    @staticmethod
    def _decode_batch(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "batch_id": row["batch_id"],
            "workspace_id": row["workspace_id"],
            "filename": row["filename"],
            "source_format": row["source_format"],
            "target_schema": row["target_schema"],
            "status": row["status"],
            "total_rows": row["total_rows"],
            "clean_rows": row["clean_rows"],
            "fixed_rows": row["fixed_rows"],
            "quarantined_rows": row["quarantined_rows"],
            "duplicates_skipped": row["duplicates_skipped"],
            "encoding_used": row["encoding_used"],
            "delimiter_used": row["delimiter_used"],
            "date_locale": row["date_locale"],
            "mapping_json": json.loads(row["mapping_json"] or "[]"),
            "anomalies_json": json.loads(row["anomalies_json"] or "[]"),
            "policy_json": json.loads(row["policy_json"] or "{}"),
            "summary_json": json.loads(row["summary_json"] or "{}"),
            "custom_schema_json": json.loads(row["custom_schema_json"]) if row["custom_schema_json"] else None,
            "raw_payload_json": json.loads(row["raw_payload_json"] or "[]"),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "committed_at": row["committed_at"],
        }

    def consume_rate_limit(self, bucket_key: str, limit: int, window_seconds: int = 60) -> tuple[bool, int]:
        now_epoch = int(dt.datetime.now(dt.UTC).timestamp())
        window_start = (now_epoch // max(window_seconds, 1)) * max(window_seconds, 1)
        cutoff = now_epoch - 3600
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM etlgraph_rate_limits WHERE window_start < ?", (cutoff,))
            conn.execute(
                """
                INSERT INTO etlgraph_rate_limits (bucket_key, window_start, request_count)
                VALUES (?, ?, 1)
                ON CONFLICT (bucket_key, window_start)
                DO UPDATE SET request_count = request_count + 1
                """,
                (bucket_key, window_start),
            )
            cur = conn.execute(
                "SELECT request_count FROM etlgraph_rate_limits WHERE bucket_key = ? AND window_start = ?",
                (bucket_key, window_start),
            )
            count = int(cur.fetchone()["request_count"])
        allowed = count <= max(limit, 1)
        remaining = max(max(limit, 1) - count, 0)
        return allowed, remaining

    def upsert_batch(self, batch: dict[str, Any]) -> dict[str, Any]:
        now = _utc_now_iso()
        batch.setdefault("created_at", now)
        batch["updated_at"] = now
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO etlgraph_batches (
                    batch_id, workspace_id, filename, source_format, target_schema, status,
                    total_rows, clean_rows, fixed_rows, quarantined_rows, duplicates_skipped,
                    encoding_used, delimiter_used, date_locale,
                    mapping_json, anomalies_json, policy_json, summary_json,
                    custom_schema_json, raw_payload_json, created_at, updated_at, committed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (batch_id) DO UPDATE SET
                    status = excluded.status,
                    total_rows = excluded.total_rows,
                    clean_rows = excluded.clean_rows,
                    fixed_rows = excluded.fixed_rows,
                    quarantined_rows = excluded.quarantined_rows,
                    duplicates_skipped = excluded.duplicates_skipped,
                    date_locale = excluded.date_locale,
                    mapping_json = excluded.mapping_json,
                    anomalies_json = excluded.anomalies_json,
                    policy_json = excluded.policy_json,
                    summary_json = excluded.summary_json,
                    updated_at = excluded.updated_at,
                    committed_at = excluded.committed_at
                """,
                (
                    batch["batch_id"],
                    batch["workspace_id"],
                    batch["filename"],
                    batch.get("source_format", "csv"),
                    batch["target_schema"],
                    batch.get("status", "awaiting_review"),
                    int(batch.get("total_rows", 0)),
                    int(batch.get("clean_rows", 0)),
                    int(batch.get("fixed_rows", 0)),
                    int(batch.get("quarantined_rows", 0)),
                    int(batch.get("duplicates_skipped", 0)),
                    batch.get("encoding_used", "utf-8"),
                    batch.get("delimiter_used", ","),
                    batch.get("date_locale", "auto"),
                    json.dumps(batch.get("mapping_json", []), ensure_ascii=False),
                    json.dumps(batch.get("anomalies_json", []), ensure_ascii=False),
                    json.dumps(batch.get("policy_json", {}), ensure_ascii=False),
                    json.dumps(batch.get("summary_json", {}), ensure_ascii=False),
                    json.dumps(batch["custom_schema_json"], ensure_ascii=False)
                    if batch.get("custom_schema_json") is not None
                    else None,
                    json.dumps(batch.get("raw_payload_json", []), ensure_ascii=False),
                    batch["created_at"],
                    batch["updated_at"],
                    batch.get("committed_at"),
                ),
            )
        return batch

    def get_batch(self, workspace_id: str, batch_id: str) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM etlgraph_batches WHERE batch_id = ? AND workspace_id = ?",
                (batch_id, workspace_id),
            ).fetchone()
        return self._decode_batch(row) if row else None

    def list_batches(self, workspace_id: str, limit: int = 25, offset: int = 0) -> tuple[list[dict[str, Any]], int]:
        with self._lock, self._connect() as conn:
            total = int(
                conn.execute(
                    "SELECT COUNT(*) AS c FROM etlgraph_batches WHERE workspace_id = ?",
                    (workspace_id,),
                ).fetchone()["c"]
            )
            rows = conn.execute(
                """
                SELECT * FROM etlgraph_batches
                WHERE workspace_id = ?
                ORDER BY created_at DESC
                LIMIT ? OFFSET ?
                """,
                (workspace_id, limit, offset),
            ).fetchall()
        items = []
        for row in rows:
            decoded = self._decode_batch(row)
            decoded.pop("raw_payload_json", None)
            items.append(decoded)
        return items, total

    def delete_batch(self, workspace_id: str, batch_id: str) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM etlgraph_batches WHERE batch_id = ? AND workspace_id = ?",
                (batch_id, workspace_id),
            )
            return cur.rowcount > 0

    def commit_batch_atomic(
        self,
        workspace_id: str,
        batch_id: str,
        batch_update: dict[str, Any],
        clean_records: list[dict[str, Any]],
        quarantine_rows: list[dict[str, Any]],
    ) -> dict[str, Any]:
        now = _utc_now_iso()
        with self._lock, self._connect() as conn:
            # Replace quarantine entries for idempotent re-commit on the same batch.
            conn.execute(
                "DELETE FROM etlgraph_quarantine WHERE workspace_id = ? AND batch_id = ?",
                (workspace_id, batch_id),
            )
            for rec in clean_records:
                conn.execute(
                    """
                    INSERT INTO etlgraph_clean_records (
                        id, batch_id, workspace_id, target_schema, record_key,
                        normalized_json, rag_text, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT (workspace_id, record_key) DO UPDATE SET
                        batch_id = excluded.batch_id,
                        target_schema = excluded.target_schema,
                        normalized_json = excluded.normalized_json,
                        rag_text = excluded.rag_text,
                        updated_at = excluded.updated_at
                    """,
                    (
                        str(uuid.uuid4()),
                        batch_id,
                        workspace_id,
                        rec["target_schema"],
                        rec["record_key"],
                        json.dumps(rec["normalized_json"], ensure_ascii=False),
                        rec["rag_text"],
                        now,
                        now,
                    ),
                )
            for q in quarantine_rows:
                conn.execute(
                    """
                    INSERT INTO etlgraph_quarantine (
                        id, batch_id, workspace_id, row_index, raw_json,
                        attempted_json, issues, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(uuid.uuid4()),
                        batch_id,
                        workspace_id,
                        int(q["row_index"]),
                        json.dumps(q["raw_json"], ensure_ascii=False),
                        json.dumps(q["attempted_json"], ensure_ascii=False),
                        json.dumps(q["issues"], ensure_ascii=False),
                        now,
                    ),
                )
            conn.execute(
                """
                UPDATE etlgraph_batches
                SET status = ?, clean_rows = ?, fixed_rows = ?, quarantined_rows = ?,
                    duplicates_skipped = ?, date_locale = ?, mapping_json = ?,
                    anomalies_json = ?, policy_json = ?, summary_json = ?,
                    updated_at = ?, committed_at = ?
                WHERE batch_id = ? AND workspace_id = ?
                """,
                (
                    "committed",
                    int(batch_update["clean_rows"]),
                    int(batch_update["fixed_rows"]),
                    int(batch_update["quarantined_rows"]),
                    int(batch_update["duplicates_skipped"]),
                    batch_update["date_locale"],
                    json.dumps(batch_update["mapping_json"], ensure_ascii=False),
                    json.dumps(batch_update["anomalies_json"], ensure_ascii=False),
                    json.dumps(batch_update["policy_json"], ensure_ascii=False),
                    json.dumps(batch_update["summary_json"], ensure_ascii=False),
                    now,
                    now,
                    batch_id,
                    workspace_id,
                ),
            )
            row = conn.execute(
                "SELECT * FROM etlgraph_batches WHERE batch_id = ? AND workspace_id = ?",
                (batch_id, workspace_id),
            ).fetchone()
        return self._decode_batch(row)

    def list_clean_records(
        self,
        workspace_id: str,
        batch_id: str | None = None,
        target_schema: str | None = None,
        search: str | None = None,
        limit: int = 25,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        where = ["workspace_id = ?"]
        params: list[Any] = [workspace_id]
        if batch_id:
            where.append("batch_id = ?")
            params.append(batch_id)
        if target_schema:
            where.append("target_schema = ?")
            params.append(target_schema)
        if search:
            escaped = search.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            where.append("(record_key LIKE ? ESCAPE '\\' OR rag_text LIKE ? ESCAPE '\\')")
            like = f"%{escaped}%"
            params.extend([like, like])
        clause = " AND ".join(where)

        with self._lock, self._connect() as conn:
            total = int(
                conn.execute(f"SELECT COUNT(*) AS c FROM etlgraph_clean_records WHERE {clause}", params).fetchone()["c"]
            )
            rows = conn.execute(
                f"""
                SELECT * FROM etlgraph_clean_records
                WHERE {clause}
                ORDER BY updated_at DESC
                LIMIT ? OFFSET ?
                """,
                [*params, limit, offset],
            ).fetchall()
        items = [
            {
                "id": r["id"],
                "batch_id": r["batch_id"],
                "workspace_id": r["workspace_id"],
                "target_schema": r["target_schema"],
                "record_key": r["record_key"],
                "normalized_json": json.loads(r["normalized_json"] or "{}"),
                "rag_text": r["rag_text"],
                "created_at": r["created_at"],
                "updated_at": r["updated_at"],
            }
            for r in rows
        ]
        return items, total

    def list_quarantine(
        self,
        workspace_id: str,
        batch_id: str | None = None,
        issue_code: str | None = None,
        limit: int = 25,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        where = ["workspace_id = ?"]
        params: list[Any] = [workspace_id]
        if batch_id:
            where.append("batch_id = ?")
            params.append(batch_id)
        if issue_code:
            where.append("issues LIKE ?")
            params.append(f'%"{issue_code}"%')
        clause = " AND ".join(where)

        with self._lock, self._connect() as conn:
            total = int(
                conn.execute(f"SELECT COUNT(*) AS c FROM etlgraph_quarantine WHERE {clause}", params).fetchone()["c"]
            )
            rows = conn.execute(
                f"""
                SELECT * FROM etlgraph_quarantine
                WHERE {clause}
                ORDER BY created_at DESC, row_index ASC
                LIMIT ? OFFSET ?
                """,
                [*params, limit, offset],
            ).fetchall()
        items = [
            {
                "id": r["id"],
                "batch_id": r["batch_id"],
                "workspace_id": r["workspace_id"],
                "row_index": r["row_index"],
                "raw_json": json.loads(r["raw_json"] or "{}"),
                "attempted_json": json.loads(r["attempted_json"] or "{}"),
                "issues": json.loads(r["issues"] or "[]"),
                "created_at": r["created_at"],
            }
            for r in rows
        ]
        return items, total


class SupabaseStorage(StorageBackend):
    backend_name = "supabase_postgres"

    def __init__(self, url: str, api_key: str) -> None:
        self.base_url = f"{url.rstrip('/')}/rest/v1"
        self.headers = {
            "apikey": api_key,
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        self._fallback_lock = threading.Lock()
        self._fallback_windows: dict[tuple[str, int], int] = {}

    def _ws_headers(self, workspace_id: str, extra: dict[str, str] | None = None) -> dict[str, str]:
        headers = {**self.headers, "X-Workspace-Id": workspace_id}
        if extra:
            headers.update(extra)
        return headers

    def _consume_local_fallback(self, bucket_key: str, limit: int, window_seconds: int) -> tuple[bool, int]:
        now_epoch = int(dt.datetime.now(dt.UTC).timestamp())
        window_start = (now_epoch // max(window_seconds, 1)) * max(window_seconds, 1)
        with self._fallback_lock:
            stale_keys = [k for k in self._fallback_windows if k[1] < now_epoch - 3600]
            for k in stale_keys:
                self._fallback_windows.pop(k, None)
            key = (bucket_key, window_start)
            count = self._fallback_windows.get(key, 0) + 1
            self._fallback_windows[key] = count
        allowed = count <= max(limit, 1)
        remaining = max(max(limit, 1) - count, 0)
        return allowed, remaining

    def _parse_total(self, resp: httpx.Response, fallback: int) -> int:
        content_range = resp.headers.get("content-range", "")
        if "/" in content_range:
            total_str = content_range.rsplit("/", 1)[1]
            if total_str.isdigit():
                return int(total_str)
        return fallback

    def consume_rate_limit(self, bucket_key: str, limit: int, window_seconds: int = 60) -> tuple[bool, int]:
        workspace_id = bucket_key.split(":", 1)[0]
        try:
            with httpx.Client(timeout=5.0) as client:
                resp = client.post(
                    f"{self.base_url}/rpc/etlgraph_consume_rate_limit",
                    headers=self._ws_headers(workspace_id),
                    json={
                        "p_bucket_key": bucket_key,
                        "p_limit": limit,
                        "p_window_seconds": window_seconds,
                    },
                )
                resp.raise_for_status()
                rows = resp.json()
                if rows:
                    return bool(rows[0]["allowed"]), int(rows[0]["remaining"])
        except Exception as exc:  # noqa: BLE001
            logger.warning("supabase_rate_limit_fallback error=%s", type(exc).__name__)
            return self._consume_local_fallback(bucket_key, limit, window_seconds)
        return self._consume_local_fallback(bucket_key, limit, window_seconds)

    def upsert_batch(self, batch: dict[str, Any]) -> dict[str, Any]:
        now = _utc_now_iso()
        payload = {**batch, "updated_at": now}
        payload.setdefault("created_at", now)
        headers = self._ws_headers(
            batch["workspace_id"],
            {"Prefer": "resolution=merge-duplicates,return=representation"},
        )
        with httpx.Client(timeout=10.0) as client:
            resp = client.post(f"{self.base_url}/etlgraph_batches", headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
            return data[0] if isinstance(data, list) and data else payload

    def get_batch(self, workspace_id: str, batch_id: str) -> dict[str, Any] | None:
        with httpx.Client(timeout=10.0) as client:
            resp = client.get(
                f"{self.base_url}/etlgraph_batches",
                headers=self._ws_headers(workspace_id),
                params={"workspace_id": f"eq.{workspace_id}", "batch_id": f"eq.{batch_id}", "limit": "1"},
            )
            resp.raise_for_status()
            rows = resp.json()
            return rows[0] if rows else None

    def list_batches(self, workspace_id: str, limit: int = 25, offset: int = 0) -> tuple[list[dict[str, Any]], int]:
        select = (
            "batch_id,workspace_id,filename,source_format,target_schema,status,"
            "total_rows,clean_rows,fixed_rows,quarantined_rows,duplicates_skipped,"
            "encoding_used,delimiter_used,date_locale,mapping_json,anomalies_json,"
            "policy_json,summary_json,created_at,updated_at,committed_at"
        )
        headers = self._ws_headers(workspace_id, {"Prefer": "count=exact"})
        with httpx.Client(timeout=10.0) as client:
            resp = client.get(
                f"{self.base_url}/etlgraph_batches",
                headers=headers,
                params={
                    "select": select,
                    "workspace_id": f"eq.{workspace_id}",
                    "order": "created_at.desc",
                    "limit": str(limit),
                    "offset": str(offset),
                },
            )
            resp.raise_for_status()
            items = resp.json()
            return items, self._parse_total(resp, len(items))

    def delete_batch(self, workspace_id: str, batch_id: str) -> bool:
        headers = self._ws_headers(workspace_id, {"Prefer": "return=representation"})
        with httpx.Client(timeout=10.0) as client:
            resp = client.delete(
                f"{self.base_url}/etlgraph_batches",
                headers=headers,
                params={"workspace_id": f"eq.{workspace_id}", "batch_id": f"eq.{batch_id}"},
            )
            resp.raise_for_status()
            rows = resp.json()
            return bool(rows)

    def commit_batch_atomic(
        self,
        workspace_id: str,
        batch_id: str,
        batch_update: dict[str, Any],
        clean_records: list[dict[str, Any]],
        quarantine_rows: list[dict[str, Any]],
    ) -> dict[str, Any]:
        payload = {
            "p_workspace_id": workspace_id,
            "p_batch_id": batch_id,
            "p_batch_update": {
                "clean_rows": int(batch_update["clean_rows"]),
                "fixed_rows": int(batch_update["fixed_rows"]),
                "quarantined_rows": int(batch_update["quarantined_rows"]),
                "duplicates_skipped": int(batch_update["duplicates_skipped"]),
                "date_locale": batch_update["date_locale"],
                "mapping_json": batch_update["mapping_json"],
                "anomalies_json": batch_update["anomalies_json"],
                "policy_json": batch_update["policy_json"],
                "summary_json": batch_update["summary_json"],
            },
            "p_clean_records": [
                {
                    "target_schema": r["target_schema"],
                    "record_key": r["record_key"],
                    "normalized_json": r["normalized_json"],
                    "rag_text": r["rag_text"],
                }
                for r in clean_records
            ],
            "p_quarantine_rows": [
                {
                    "row_index": int(q["row_index"]),
                    "raw_json": q["raw_json"],
                    "attempted_json": q["attempted_json"],
                    "issues": q["issues"],
                }
                for q in quarantine_rows
            ],
        }
        with httpx.Client(timeout=15.0) as client:
            resp = client.post(
                f"{self.base_url}/rpc/etlgraph_commit_batch",
                headers=self._ws_headers(workspace_id),
                json=payload,
            )
            resp.raise_for_status()
            data = resp.json()
            return data if isinstance(data, dict) else (data[0] if data else payload["p_batch_update"])

    def list_clean_records(
        self,
        workspace_id: str,
        batch_id: str | None = None,
        target_schema: str | None = None,
        search: str | None = None,
        limit: int = 25,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        params: dict[str, str] = {
            "workspace_id": f"eq.{workspace_id}",
            "order": "updated_at.desc",
            "limit": str(limit),
            "offset": str(offset),
        }
        if batch_id:
            params["batch_id"] = f"eq.{batch_id}"
        if target_schema:
            params["target_schema"] = f"eq.{target_schema}"
        if search:
            safe_q = re.sub(r"[*,()\"'\\]", " ", search.strip())
            safe_q = re.sub(r"\s+", " ", safe_q).strip()
            if safe_q:
                params["or"] = f"(record_key.ilike.*{safe_q}*,rag_text.ilike.*{safe_q}*)"
        headers = self._ws_headers(workspace_id, {"Prefer": "count=exact"})
        with httpx.Client(timeout=10.0) as client:
            resp = client.get(f"{self.base_url}/etlgraph_clean_records", headers=headers, params=params)
            resp.raise_for_status()
            items = resp.json()
            return items, self._parse_total(resp, len(items))

    def list_quarantine(
        self,
        workspace_id: str,
        batch_id: str | None = None,
        issue_code: str | None = None,
        limit: int = 25,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        params: dict[str, str] = {
            "workspace_id": f"eq.{workspace_id}",
            "order": "created_at.desc,row_index.asc",
            "limit": str(limit),
            "offset": str(offset),
        }
        if batch_id:
            params["batch_id"] = f"eq.{batch_id}"
        if issue_code:
            params["issues"] = f"cs.{json.dumps([{'code': issue_code}])}"
        headers = self._ws_headers(workspace_id, {"Prefer": "count=exact"})
        with httpx.Client(timeout=10.0) as client:
            resp = client.get(f"{self.base_url}/etlgraph_quarantine", headers=headers, params=params)
            resp.raise_for_status()
            items = resp.json()
            return items, self._parse_total(resp, len(items))


def create_storage(settings: Settings) -> StorageBackend:
    if settings.uses_supabase:
        return SupabaseStorage(settings.supabase_url, settings.supabase_anon_key)
    return SQLiteStorage(settings.sqlite_path)
