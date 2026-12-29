"""FastAPI REST and SSE server for etlgraph."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from typing import Any

from fastapi import FastAPI, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response, StreamingResponse

from etlgraph import __version__
from etlgraph.config import DEFAULT_PAGE_LIMIT, MAX_PAGE_LIMIT, MAX_UPLOAD_BYTES, get_settings
from etlgraph.exporters import (
    export_clean_csv,
    export_quarantine_csv,
    export_rag_jsonl,
    export_upsert_sql,
    safe_download_filename,
)
from etlgraph.graph import ETLPipelineRunner
from etlgraph.mapper import propose_mappings
from etlgraph.profiler import UploadValidationError, parse_tabular_content, profile_columns
from etlgraph.schemas import (
    TARGET_SCHEMAS,
    AnalyzeJsonRequest,
    CommitRequest,
    CustomFieldInput,
    PreviewRequest,
    resolve_target_schema,
    serialize_schema,
    validate_workspace_id,
)
from etlgraph.seed import get_demo_dataset, list_demo_datasets
from etlgraph.storage import create_storage
from etlgraph.validators import ISSUE_LABELS, normalize_and_audit_rows

logging.basicConfig(
    level=logging.INFO,
    format='{"ts":"%(asctime)s","level":"%(levelname)s","logger":"%(name)s","msg":"%(message)s"}',
)
logger = logging.getLogger("etlgraph.api")

settings = get_settings()
storage = create_storage(settings)
runner = ETLPipelineRunner(settings, storage)

app = FastAPI(
    title="etlgraph API",
    version=__version__,
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_origins),
    allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-Workspace-Id"],
)


@app.middleware("http")
async def security_headers_and_logging(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    elapsed_ms = round((time.perf_counter() - start) * 1000, 1)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    logger.info(
        "method=%s path=%s status=%d duration_ms=%.1f",
        request.method,
        request.url.path,
        response.status_code,
        elapsed_ms,
    )
    return response


def _check_rate_limit(request: Request, workspace_id: str, action: str) -> None:
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    if os.getenv("VERCEL") and forwarded:
        client_ip = forwarded
    else:
        client_ip = request.client.host if request.client else "unknown"
    ip_hash = hashlib.sha256(client_ip.encode("utf-8")).hexdigest()[:12]
    bucket = f"{workspace_id}:{action}:{ip_hash}"
    allowed, remaining = storage.consume_rate_limit(bucket, settings.rate_limit_per_min, 60)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="Rate limit exceeded. Please wait a minute before retrying.",
            headers={"X-RateLimit-Remaining": str(remaining)},
        )


def _ws(x_workspace_id: str | None) -> str:
    try:
        return validate_workspace_id(x_workspace_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _resolve_batch_schema(batch: dict[str, Any]):
    custom_raw = batch.get("custom_schema_json")
    custom_fields = [CustomFieldInput.model_validate(f) for f in custom_raw] if custom_raw else None
    return resolve_target_schema(batch["target_schema"], custom_fields)


def _resolve_payload_from_json(body: AnalyzeJsonRequest) -> tuple[str, dict[str, Any]]:
    if body.dataset_id:
        ds = get_demo_dataset(body.dataset_id)
        if not ds:
            raise HTTPException(status_code=404, detail=f"Demo dataset {body.dataset_id!r} not found.")
        raw_bytes = ds["raw_content"].encode("utf-8")
        return ds["filename"], parse_tabular_content(raw_bytes, ds["filename"], ds["source_format"])
    if body.raw_content is not None:
        raw_bytes = body.raw_content.encode("utf-8")
        return body.filename, parse_tabular_content(raw_bytes, body.filename, body.source_format)
    raise HTTPException(status_code=400, detail="Provide either dataset_id or raw_content.")


@app.get("/api/health")
def health_check() -> dict[str, Any]:
    return {
        "status": "ok",
        "version": __version__,
        "storage_backend": storage.backend_name,
        "schemas_available": len(TARGET_SCHEMAS),
        "confidence_threshold": settings.confidence_threshold,
        "llm_tiebreak_enabled": settings.llm_enabled,
        "max_upload_bytes": MAX_UPLOAD_BYTES,
    }


@app.get("/api/schemas")
def list_schemas() -> dict[str, Any]:
    return {"schemas": [serialize_schema(s) for s in TARGET_SCHEMAS.values()]}


@app.get("/api/datasets")
def get_datasets() -> dict[str, Any]:
    return {"datasets": list_demo_datasets()}


@app.get("/api/datasets/{dataset_id}/raw")
def get_dataset_raw(dataset_id: str) -> dict[str, Any]:
    ds = get_demo_dataset(dataset_id)
    if not ds:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    return ds


@app.post("/api/batches/analyze")
async def analyze_batch(
    request: Request,
    x_workspace_id: str | None = Header(default=None),
) -> JSONResponse:
    workspace_id = _ws(x_workspace_id)
    _check_rate_limit(request, workspace_id, "analyze")
    content_type = request.headers.get("content-type", "")

    try:
        custom_schema_raw: list[dict[str, Any]] | None = None
        if "multipart/form-data" in content_type:
            form = await request.form()
            upload = form.get("file")
            if not isinstance(upload, UploadFile):
                raise HTTPException(status_code=400, detail="Multipart upload requires a 'file' field.")
            raw_bytes = await upload.read(MAX_UPLOAD_BYTES + 1)
            filename = upload.filename or "upload.csv"
            target_schema_id = str(form.get("target_schema") or "invoices")
            date_locale = str(form.get("date_locale") or "auto")
            custom_json_str = str(form.get("custom_fields") or "").strip()
            custom_fields = None
            if custom_json_str:
                raw_list = json.loads(custom_json_str)
                custom_fields = [CustomFieldInput.model_validate(item) for item in raw_list]
                custom_schema_raw = [f.model_dump() for f in custom_fields]
            schema = resolve_target_schema(target_schema_id, custom_fields)
            parsed = parse_tabular_content(raw_bytes, filename, "auto")
        else:
            payload = await request.json()
            body = AnalyzeJsonRequest.model_validate(payload)
            if body.custom_fields:
                custom_schema_raw = [f.model_dump() for f in body.custom_fields]
            schema = resolve_target_schema(body.target_schema, body.custom_fields)
            filename, parsed = _resolve_payload_from_json(body)
            date_locale = body.date_locale

        result = runner.analyze(
            workspace_id=workspace_id,
            filename=filename,
            parsed=parsed,
            schema=schema,
            custom_schema_json=custom_schema_raw,
            date_locale=date_locale,
        )
        return JSONResponse(status_code=200, content=result)
    except (UploadValidationError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.exception("analyze_failed error=%s", type(exc).__name__)
        raise HTTPException(status_code=500, detail="Failed to analyze batch.") from exc


@app.post("/api/batches/analyze/stream")
async def analyze_batch_stream(
    request: Request,
    x_workspace_id: str | None = Header(default=None),
) -> StreamingResponse:
    workspace_id = _ws(x_workspace_id)
    _check_rate_limit(request, workspace_id, "analyze_stream")
    try:
        payload = await request.json()
        body = AnalyzeJsonRequest.model_validate(payload)
        custom_schema_raw = [f.model_dump() for f in body.custom_fields] if body.custom_fields else None
        schema = resolve_target_schema(body.target_schema, body.custom_fields)
        filename, parsed = _resolve_payload_from_json(body)
    except (UploadValidationError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    def event_generator():
        try:
            for item in runner.analyze_stream(
                workspace_id=workspace_id,
                filename=filename,
                parsed=parsed,
                schema=schema,
                custom_schema_json=custom_schema_raw,
                date_locale=body.date_locale,
            ):
                yield f"event: {item['event']}\ndata: {json.dumps(item['data'], ensure_ascii=False)}\n\n"
        except Exception as exc:  # noqa: BLE001
            logger.exception("stream_failed error=%s", type(exc).__name__)
            err = json.dumps({"message": "Pipeline execution failed."}, ensure_ascii=False)
            yield f"event: error\ndata: {err}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.post("/api/batches/upload/stream")
async def upload_batch_stream(
    request: Request,
    file: UploadFile = File(...),  # noqa: B008
    target_schema: str = Form("invoices"),
    date_locale: str = Form("auto"),
    custom_fields: str = Form(""),
    x_workspace_id: str | None = Header(default=None),
) -> StreamingResponse:
    workspace_id = _ws(x_workspace_id)
    _check_rate_limit(request, workspace_id, "upload_stream")
    try:
        raw_bytes = await file.read(MAX_UPLOAD_BYTES + 1)
        parsed_custom = None
        custom_schema_raw = None
        if custom_fields.strip():
            raw_list = json.loads(custom_fields)
            parsed_custom = [CustomFieldInput.model_validate(item) for item in raw_list]
            custom_schema_raw = [f.model_dump() for f in parsed_custom]
        schema = resolve_target_schema(target_schema, parsed_custom)
        filename = file.filename or "upload.csv"
        parsed = parse_tabular_content(raw_bytes, filename, "auto")
    except (UploadValidationError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    def event_generator():
        try:
            for item in runner.analyze_stream(
                workspace_id=workspace_id,
                filename=filename,
                parsed=parsed,
                schema=schema,
                custom_schema_json=custom_schema_raw,
                date_locale=date_locale,
            ):
                yield f"event: {item['event']}\ndata: {json.dumps(item['data'], ensure_ascii=False)}\n\n"
        except Exception as exc:  # noqa: BLE001
            logger.exception("upload_stream_failed error=%s", type(exc).__name__)
            err = json.dumps({"message": "Pipeline execution failed."}, ensure_ascii=False)
            yield f"event: error\ndata: {err}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.post("/api/batches/{batch_id}/preview")
def preview_batch(
    batch_id: str,
    body: PreviewRequest,
    request: Request,
    x_workspace_id: str | None = Header(default=None),
) -> dict[str, Any]:
    workspace_id = _ws(x_workspace_id)
    _check_rate_limit(request, workspace_id, "preview")
    batch = storage.get_batch(workspace_id, batch_id)
    if not batch:
        raise HTTPException(status_code=404, detail="Batch not found.")

    schema = _resolve_batch_schema(batch)
    raw_payload = batch.get("raw_payload_json") or {}
    headers = raw_payload.get("headers") or []
    rows = raw_payload.get("rows") or []

    profiles = profile_columns(headers, rows)
    mappings = propose_mappings(profiles, schema, settings, overrides=body.mapping_overrides)
    audit = normalize_and_audit_rows(
        rows=rows,
        schema=schema,
        mappings=mappings,
        date_locale=body.date_locale,
        policies=body.policies,
    )
    return {
        "batch_id": batch_id,
        "target_schema": schema.id,
        "date_locale": body.date_locale,
        "date_locales": audit["date_locales"],
        "duplicate_targets": audit["duplicate_targets"],
        "mappings": mappings,
        "anomalies": audit["anomalies"],
        "policies": audit["policies"],
        "counts": audit["counts"],
        "rows": audit["rows"],
    }


@app.post("/api/batches/{batch_id}/commit")
def commit_batch(
    batch_id: str,
    body: CommitRequest,
    request: Request,
    x_workspace_id: str | None = Header(default=None),
) -> dict[str, Any]:
    workspace_id = _ws(x_workspace_id)
    _check_rate_limit(request, workspace_id, "commit")
    batch = storage.get_batch(workspace_id, batch_id)
    if not batch:
        raise HTTPException(status_code=404, detail="Batch not found.")
    if batch.get("status") == "committed":
        raise HTTPException(status_code=409, detail="Batch is already committed.")

    try:
        schema = _resolve_batch_schema(batch)
        if body.mapping_overrides:
            raw_payload = batch.get("raw_payload_json") or {}
            profiles = profile_columns(raw_payload.get("headers") or [], raw_payload.get("rows") or [])
            candidate_mappings = propose_mappings(profiles, schema, settings, overrides=body.mapping_overrides)
            targets_seen: set[str] = set()
            dup_targets: list[str] = []
            for m in candidate_mappings:
                tf = m.get("target_field")
                if tf:
                    if tf in targets_seen:
                        dup_targets.append(tf)
                    targets_seen.add(tf)
            if dup_targets:
                raise HTTPException(
                    status_code=400,
                    detail=f"Duplicate target field assignment: {', '.join(sorted(set(dup_targets)))}. Resolve collisions before committing.",
                )
        decision = body.model_dump()
        res = runner.commit(
            workspace_id=workspace_id,
            batch=batch,
            schema=schema,
            decision=decision,
        )
        res["export_urls"] = {
            "csv": f"/api/exports/{batch_id}/csv",
            "sql": f"/api/exports/{batch_id}/sql",
            "jsonl": f"/api/exports/{batch_id}/jsonl",
            "quarantine_csv": f"/api/exports/{batch_id}/quarantine_csv",
        }
        return res
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        logger.exception("commit_failed batch_id=%s error=%s", batch_id, type(exc).__name__)
        raise HTTPException(status_code=500, detail="Failed to commit batch.") from exc


@app.get("/api/batches")
def list_batches(
    limit: int = Query(default=DEFAULT_PAGE_LIMIT, ge=1, le=MAX_PAGE_LIMIT),
    offset: int = Query(default=0, ge=0),
    x_workspace_id: str | None = Header(default=None),
) -> dict[str, Any]:
    workspace_id = _ws(x_workspace_id)
    items, total = storage.list_batches(workspace_id, limit=limit, offset=offset)
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@app.get("/api/batches/{batch_id}")
def get_batch(
    batch_id: str,
    x_workspace_id: str | None = Header(default=None),
) -> dict[str, Any]:
    workspace_id = _ws(x_workspace_id)
    batch = storage.get_batch(workspace_id, batch_id)
    if not batch:
        raise HTTPException(status_code=404, detail="Batch not found.")
    sanitized = {k: v for k, v in batch.items() if k != "raw_payload_json"}
    return sanitized


@app.delete("/api/batches/{batch_id}")
def delete_batch(
    batch_id: str,
    x_workspace_id: str | None = Header(default=None),
) -> dict[str, Any]:
    workspace_id = _ws(x_workspace_id)
    deleted = storage.delete_batch(workspace_id, batch_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Batch not found.")
    return {"deleted": True, "batch_id": batch_id}


@app.get("/api/quarantine")
def list_quarantine(
    batch_id: str | None = Query(default=None),
    issue_code: str | None = Query(default=None),
    limit: int = Query(default=DEFAULT_PAGE_LIMIT, ge=1, le=MAX_PAGE_LIMIT),
    offset: int = Query(default=0, ge=0),
    x_workspace_id: str | None = Header(default=None),
) -> dict[str, Any]:
    workspace_id = _ws(x_workspace_id)
    if issue_code and issue_code not in ISSUE_LABELS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported issue_code {issue_code!r}.",
        )
    items, total = storage.list_quarantine(
        workspace_id=workspace_id,
        batch_id=batch_id,
        issue_code=issue_code,
        limit=limit,
        offset=offset,
    )
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@app.get("/api/records")
def list_records(
    batch_id: str | None = Query(default=None),
    target_schema: str | None = Query(default=None),
    q: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=DEFAULT_PAGE_LIMIT, ge=1, le=MAX_PAGE_LIMIT),
    offset: int = Query(default=0, ge=0),
    x_workspace_id: str | None = Header(default=None),
) -> dict[str, Any]:
    workspace_id = _ws(x_workspace_id)
    items, total = storage.list_clean_records(
        workspace_id=workspace_id,
        batch_id=batch_id,
        target_schema=target_schema,
        search=q,
        limit=limit,
        offset=offset,
    )
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@app.get("/api/exports/{batch_id}/{fmt}")
def export_batch(
    batch_id: str,
    fmt: str,
    x_workspace_id: str | None = Header(default=None),
) -> Response:
    workspace_id = _ws(x_workspace_id)
    if fmt not in ("csv", "sql", "jsonl", "quarantine_csv"):
        raise HTTPException(status_code=400, detail="Unsupported export format.")
    batch = storage.get_batch(workspace_id, batch_id)
    if not batch:
        raise HTTPException(status_code=404, detail="Batch not found.")
    schema = _resolve_batch_schema(batch)

    if fmt == "quarantine_csv":
        q_rows, _ = storage.list_quarantine(workspace_id, batch_id=batch_id, limit=MAX_PAGE_LIMIT * 5, offset=0)
        content = export_quarantine_csv(q_rows)
        filename = safe_download_filename(batch["filename"], "quarantine.csv")
        return Response(
            content=content,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    clean_rows, _ = storage.list_clean_records(workspace_id, batch_id=batch_id, limit=MAX_PAGE_LIMIT * 5, offset=0)
    if fmt == "csv":
        content = export_clean_csv(clean_rows, schema)
        filename = safe_download_filename(batch["filename"], "clean.csv")
        return Response(
            content=content,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if fmt == "sql":
        content = export_upsert_sql(clean_rows, schema)
        filename = safe_download_filename(batch["filename"], "upsert.sql")
        return Response(
            content=content,
            media_type="application/sql; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    content = export_rag_jsonl(clean_rows, batch_id)
    filename = safe_download_filename(batch["filename"], "rag.jsonl")
    return Response(
        content=content,
        media_type="application/x-ndjson; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
