"""LangGraph 5-node ETL StateGraph with real interrupt() HITL gate and commit."""

from __future__ import annotations

import logging
import time
import uuid
from typing import Any, TypedDict

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from etlgraph.config import Settings
from etlgraph.mapper import propose_mappings
from etlgraph.profiler import profile_columns
from etlgraph.schemas import TargetSchemaSpec
from etlgraph.storage import StorageBackend
from etlgraph.validators import normalize_and_audit_rows

logger = logging.getLogger("etlgraph.graph")


class ETLState(TypedDict, total=False):
    batch_id: str
    workspace_id: str
    filename: str
    source_format: str
    encoding_used: str
    delimiter_used: str
    target_schema: str
    date_locale: str
    headers: list[str]
    rows: list[dict[str, str]]
    profiles: list[dict[str, Any]]
    mappings: list[dict[str, Any]]
    audit: dict[str, Any]
    requires_hitl: bool
    gate_reasons: list[str]
    decision: dict[str, Any]
    committed_batch: dict[str, Any]
    node_timings_ms: dict[str, float]


def _compute_gate_reasons(
    mappings: list[dict[str, Any]],
    audit: dict[str, Any],
    confidence_threshold: float,
) -> list[str]:
    reasons: list[str] = []
    low_conf = [m["source_column"] for m in mappings if m["confidence"] < confidence_threshold]
    if low_conf:
        reasons.append(
            f"Low mapping confidence (<{int(confidence_threshold * 100)}%) on: {', '.join(low_conf)}."
        )
    unmapped = [m["source_column"] for m in mappings if m["target_field"] is None]
    if unmapped:
        reasons.append(f"Unmapped source columns: {', '.join(unmapped)}.")
    dup_targets = audit.get("duplicate_targets") or []
    if dup_targets:
        reasons.append(f"Duplicate target field assignment: {', '.join(dup_targets)}.")
    anomalies = audit.get("anomalies") or []
    if anomalies:
        summary = ", ".join(f"{a['code']} ({a['count']})" for a in anomalies[:5])
        reasons.append(f"Data quality anomalies detected: {summary}.")
    return reasons


class ETLPipelineRunner:
    """Manages compiled LangGraph execution, SSE telemetry, and durable HITL resume."""

    def __init__(self, settings: Settings, storage: StorageBackend) -> None:
        self.settings = settings
        self.storage = storage
        self.checkpointer = MemorySaver()

    def _build_graph(self, schema: TargetSchemaSpec):
        settings = self.settings
        storage = self.storage

        def node_profile(state: ETLState) -> dict[str, Any]:
            t0 = time.perf_counter()
            profiles = profile_columns(state["headers"], state["rows"])
            timings = dict(state.get("node_timings_ms") or {})
            timings["profile_schema"] = round((time.perf_counter() - t0) * 1000, 2)
            return {"profiles": profiles, "node_timings_ms": timings}

        def node_map(state: ETLState) -> dict[str, Any]:
            t0 = time.perf_counter()
            mappings = propose_mappings(state["profiles"], schema, settings)
            timings = dict(state.get("node_timings_ms") or {})
            timings["propose_mapping"] = round((time.perf_counter() - t0) * 1000, 2)
            return {"mappings": mappings, "node_timings_ms": timings}

        def node_audit(state: ETLState) -> dict[str, Any]:
            t0 = time.perf_counter()
            audit = normalize_and_audit_rows(
                rows=state["rows"],
                schema=schema,
                mappings=state["mappings"],
                date_locale=state.get("date_locale", "auto"),
            )
            gate_reasons = _compute_gate_reasons(
                state["mappings"],
                audit,
                settings.confidence_threshold,
            )
            timings = dict(state.get("node_timings_ms") or {})
            timings["normalize_and_audit"] = round((time.perf_counter() - t0) * 1000, 2)
            return {
                "audit": audit,
                "gate_reasons": gate_reasons,
                "requires_hitl": bool(gate_reasons),
                "node_timings_ms": timings,
            }

        def node_hitl_gate(state: ETLState) -> dict[str, Any]:
            if not state.get("requires_hitl"):
                return {
                    "decision": {
                        "mapping_overrides": {},
                        "date_locale": state.get("date_locale", "auto"),
                        "policies": state["audit"]["policies"],
                    }
                }
            # Real LangGraph interrupt() pauses execution until human submits Command(resume=...).
            human_decision = interrupt(
                {
                    "batch_id": state["batch_id"],
                    "reasons": state.get("gate_reasons", []),
                    "mappings": state["mappings"],
                    "anomalies": state["audit"]["anomalies"],
                    "counts": state["audit"]["counts"],
                    "date_locales": state["audit"]["date_locales"],
                }
            )
            return {"decision": human_decision or {}}

        def node_commit(state: ETLState) -> dict[str, Any]:
            t0 = time.perf_counter()
            decision = state.get("decision") or {}
            overrides = decision.get("mapping_overrides") or {}
            chosen_locale = decision.get("date_locale") or state.get("date_locale", "auto")
            chosen_policies = decision.get("policies") or {}

            final_mappings = (
                propose_mappings(state["profiles"], schema, settings, overrides=overrides)
                if overrides
                else state["mappings"]
            )
            final_audit = normalize_and_audit_rows(
                rows=state["rows"],
                schema=schema,
                mappings=final_mappings,
                date_locale=chosen_locale,
                policies=chosen_policies,
            )
            timings = dict(state.get("node_timings_ms") or {})
            timings["atomic_pg_commit"] = round((time.perf_counter() - t0) * 1000, 2)

            summary = {
                "reviewer_note": decision.get("reviewer_note") or "",
                "date_locales": final_audit["date_locales"],
                "duplicate_targets": final_audit["duplicate_targets"],
                "node_timings_ms": timings,
                "storage_backend": storage.backend_name,
            }
            batch_update = {
                "clean_rows": final_audit["counts"]["clean_rows"],
                "fixed_rows": final_audit["counts"]["fixed_rows"],
                "quarantined_rows": final_audit["counts"]["quarantined_rows"],
                "duplicates_skipped": final_audit["counts"]["duplicates_skipped"],
                "date_locale": chosen_locale,
                "mapping_json": final_mappings,
                "anomalies_json": final_audit["anomalies"],
                "policy_json": final_audit["policies"],
                "summary_json": summary,
            }
            committed = storage.commit_batch_atomic(
                workspace_id=state["workspace_id"],
                batch_id=state["batch_id"],
                batch_update=batch_update,
                clean_records=final_audit["clean_records"],
                quarantine_rows=final_audit["quarantine_rows"],
            )
            return {
                "mappings": final_mappings,
                "audit": final_audit,
                "committed_batch": committed,
                "node_timings_ms": timings,
            }

        builder = StateGraph(ETLState)
        builder.add_node("profile_schema", node_profile)
        builder.add_node("propose_mapping", node_map)
        builder.add_node("normalize_and_audit", node_audit)
        builder.add_node("hitl_gate", node_hitl_gate)
        builder.add_node("atomic_pg_commit", node_commit)

        builder.add_edge(START, "profile_schema")
        builder.add_edge("profile_schema", "propose_mapping")
        builder.add_edge("propose_mapping", "normalize_and_audit")
        builder.add_edge("normalize_and_audit", "hitl_gate")
        builder.add_edge("hitl_gate", "atomic_pg_commit")
        builder.add_edge("atomic_pg_commit", END)
        return builder.compile(checkpointer=self.checkpointer)

    def analyze(
        self,
        *,
        workspace_id: str,
        filename: str,
        parsed: dict[str, Any],
        schema: TargetSchemaSpec,
        custom_schema_json: list[dict[str, Any]] | None = None,
        date_locale: str = "auto",
    ) -> dict[str, Any]:
        batch_id = f"batch_{uuid.uuid4().hex[:12]}"
        graph = self._build_graph(schema)
        config = {"configurable": {"thread_id": batch_id}}

        # Persist initial batch row before running commit edge so FK constraints always hold.
        self.storage.upsert_batch(
            {
                "batch_id": batch_id,
                "workspace_id": workspace_id,
                "filename": filename,
                "source_format": parsed["source_format"],
                "target_schema": schema.id,
                "status": "processing",
                "total_rows": len(parsed["rows"]),
                "encoding_used": parsed["encoding_used"],
                "delimiter_used": parsed["delimiter_used"],
                "date_locale": date_locale,
                "custom_schema_json": custom_schema_json,
                "raw_payload_json": {
                    "headers": parsed["headers"],
                    "rows": parsed["rows"],
                },
            }
        )

        initial_state: ETLState = {
            "batch_id": batch_id,
            "workspace_id": workspace_id,
            "filename": filename,
            "source_format": parsed["source_format"],
            "encoding_used": parsed["encoding_used"],
            "delimiter_used": parsed["delimiter_used"],
            "target_schema": schema.id,
            "date_locale": date_locale,
            "headers": parsed["headers"],
            "rows": parsed["rows"],
            "node_timings_ms": {},
        }

        result = graph.invoke(initial_state, config=config)
        snapshot = graph.get_state(config)
        paused = bool(result.get("__interrupt__")) or bool(snapshot.next)

        audit = result["audit"]
        mappings = result["mappings"]
        gate_reasons = result.get("gate_reasons") or []
        timings = result.get("node_timings_ms") or {}

        status = "awaiting_review" if paused else "committed"
        if paused:
            self.storage.upsert_batch(
                {
                    "batch_id": batch_id,
                    "workspace_id": workspace_id,
                    "filename": filename,
                    "source_format": parsed["source_format"],
                    "target_schema": schema.id,
                    "status": "awaiting_review",
                    "total_rows": audit["counts"]["total_rows"],
                    "clean_rows": audit["counts"]["clean_rows"],
                    "fixed_rows": audit["counts"]["fixed_rows"],
                    "quarantined_rows": audit["counts"]["quarantined_rows"],
                    "duplicates_skipped": audit["counts"]["duplicates_skipped"],
                    "encoding_used": parsed["encoding_used"],
                    "delimiter_used": parsed["delimiter_used"],
                    "date_locale": date_locale,
                    "mapping_json": mappings,
                    "anomalies_json": audit["anomalies"],
                    "policy_json": audit["policies"],
                    "summary_json": {
                        "gate_reasons": gate_reasons,
                        "date_locales": audit["date_locales"],
                        "duplicate_targets": audit["duplicate_targets"],
                        "node_timings_ms": timings,
                        "storage_backend": self.storage.backend_name,
                    },
                    "custom_schema_json": custom_schema_json,
                    "raw_payload_json": {
                        "headers": parsed["headers"],
                        "rows": parsed["rows"],
                    },
                }
            )

        return {
            "batch_id": batch_id,
            "workspace_id": workspace_id,
            "filename": filename,
            "source_format": parsed["source_format"],
            "encoding_used": parsed["encoding_used"],
            "delimiter_used": parsed["delimiter_used"],
            "target_schema": schema.id,
            "status": status,
            "paused_at_hitl": paused,
            "gate_reasons": gate_reasons,
            "date_locale": date_locale,
            "date_locales": audit["date_locales"],
            "duplicate_targets": audit["duplicate_targets"],
            "confidence_threshold": self.settings.confidence_threshold,
            "llm_tiebreak_active": self.settings.llm_enabled,
            "profiles": result["profiles"],
            "mappings": mappings,
            "anomalies": audit["anomalies"],
            "policies": audit["policies"],
            "counts": audit["counts"],
            "rows": audit["rows"],
            "node_timings_ms": timings,
        }

    def analyze_stream(
        self,
        *,
        workspace_id: str,
        filename: str,
        parsed: dict[str, Any],
        schema: TargetSchemaSpec,
        custom_schema_json: list[dict[str, Any]] | None = None,
        date_locale: str = "auto",
    ):
        """Yield SSE event dicts for every real LangGraph node transition."""
        batch_id = f"batch_{uuid.uuid4().hex[:12]}"
        graph = self._build_graph(schema)
        config = {"configurable": {"thread_id": batch_id}}

        self.storage.upsert_batch(
            {
                "batch_id": batch_id,
                "workspace_id": workspace_id,
                "filename": filename,
                "source_format": parsed["source_format"],
                "target_schema": schema.id,
                "status": "processing",
                "total_rows": len(parsed["rows"]),
                "encoding_used": parsed["encoding_used"],
                "delimiter_used": parsed["delimiter_used"],
                "date_locale": date_locale,
                "custom_schema_json": custom_schema_json,
                "raw_payload_json": {
                    "headers": parsed["headers"],
                    "rows": parsed["rows"],
                },
            }
        )

        yield {
            "event": "pipeline_started",
            "data": {"batch_id": batch_id, "filename": filename, "target_schema": schema.id},
        }

        initial_state: ETLState = {
            "batch_id": batch_id,
            "workspace_id": workspace_id,
            "filename": filename,
            "source_format": parsed["source_format"],
            "encoding_used": parsed["encoding_used"],
            "delimiter_used": parsed["delimiter_used"],
            "target_schema": schema.id,
            "date_locale": date_locale,
            "headers": parsed["headers"],
            "rows": parsed["rows"],
            "node_timings_ms": {},
        }

        paused = False
        for update in graph.stream(initial_state, config=config, stream_mode="updates"):
            if "__interrupt__" in update:
                paused = True
                yield {
                    "event": "interrupt_required",
                    "data": {"node": "hitl_gate", "batch_id": batch_id},
                }
                continue
            for node_name, node_payload in update.items():
                timings = (node_payload or {}).get("node_timings_ms") or {}
                yield {
                    "event": "node_completed",
                    "data": {
                        "node": node_name,
                        "duration_ms": timings.get(node_name, 0.0),
                    },
                }

        snapshot = graph.get_state(config)
        final_vals = snapshot.values
        paused = paused or bool(snapshot.next)
        audit = final_vals["audit"]
        mappings = final_vals["mappings"]
        gate_reasons = final_vals.get("gate_reasons") or []
        timings = final_vals.get("node_timings_ms") or {}
        status = "awaiting_review" if paused else "committed"

        if paused:
            self.storage.upsert_batch(
                {
                    "batch_id": batch_id,
                    "workspace_id": workspace_id,
                    "filename": filename,
                    "source_format": parsed["source_format"],
                    "target_schema": schema.id,
                    "status": "awaiting_review",
                    "total_rows": audit["counts"]["total_rows"],
                    "clean_rows": audit["counts"]["clean_rows"],
                    "fixed_rows": audit["counts"]["fixed_rows"],
                    "quarantined_rows": audit["counts"]["quarantined_rows"],
                    "duplicates_skipped": audit["counts"]["duplicates_skipped"],
                    "encoding_used": parsed["encoding_used"],
                    "delimiter_used": parsed["delimiter_used"],
                    "date_locale": date_locale,
                    "mapping_json": mappings,
                    "anomalies_json": audit["anomalies"],
                    "policy_json": audit["policies"],
                    "summary_json": {
                        "gate_reasons": gate_reasons,
                        "date_locales": audit["date_locales"],
                        "duplicate_targets": audit["duplicate_targets"],
                        "node_timings_ms": timings,
                        "storage_backend": self.storage.backend_name,
                    },
                    "custom_schema_json": custom_schema_json,
                    "raw_payload_json": {
                        "headers": parsed["headers"],
                        "rows": parsed["rows"],
                    },
                }
            )

        yield {
            "event": "analysis_complete",
            "data": {
                "batch_id": batch_id,
                "workspace_id": workspace_id,
                "filename": filename,
                "source_format": parsed["source_format"],
                "encoding_used": parsed["encoding_used"],
                "delimiter_used": parsed["delimiter_used"],
                "target_schema": schema.id,
                "status": status,
                "paused_at_hitl": paused,
                "gate_reasons": gate_reasons,
                "date_locale": date_locale,
                "date_locales": audit["date_locales"],
                "duplicate_targets": audit["duplicate_targets"],
                "confidence_threshold": self.settings.confidence_threshold,
                "llm_tiebreak_active": self.settings.llm_enabled,
                "profiles": final_vals["profiles"],
                "mappings": mappings,
                "anomalies": audit["anomalies"],
                "policies": audit["policies"],
                "counts": audit["counts"],
                "rows": audit["rows"],
                "node_timings_ms": timings,
            },
        }

    def commit(
        self,
        *,
        workspace_id: str,
        batch: dict[str, Any],
        schema: TargetSchemaSpec,
        decision: dict[str, Any],
    ) -> dict[str, Any]:
        """Resume paused LangGraph interrupt() (with stateless serverless replay fallback)."""
        batch_id = batch["batch_id"]
        graph = self._build_graph(schema)
        config = {"configurable": {"thread_id": batch_id}}

        snapshot = graph.get_state(config)
        if not snapshot.next:
            # Stateless cold-start recovery: replay deterministic nodes up to interrupt().
            raw_payload = batch.get("raw_payload_json") or {}
            headers = raw_payload.get("headers") or []
            rows = raw_payload.get("rows") or []
            if not rows:
                raise ValueError("Batch has no raw payload available for commit replay.")
            initial_state: ETLState = {
                "batch_id": batch_id,
                "workspace_id": workspace_id,
                "filename": batch["filename"],
                "source_format": batch.get("source_format", "csv"),
                "encoding_used": batch.get("encoding_used", "utf-8"),
                "delimiter_used": batch.get("delimiter_used", ","),
                "target_schema": schema.id,
                "date_locale": batch.get("date_locale", "auto"),
                "headers": headers,
                "rows": rows,
                "node_timings_ms": {},
            }
            graph.invoke(initial_state, config=config)

        snapshot = graph.get_state(config)
        if snapshot.next:
            result = graph.invoke(Command(resume=decision), config=config)
        else:
            # Edge case: batch required zero HITL interrupt; execute commit directly.
            result = graph.invoke(
                {**snapshot.values, "decision": decision},
                config=config,
            )

        audit = result["audit"]
        return {
            "batch": result["committed_batch"],
            "mappings": result["mappings"],
            "anomalies": audit["anomalies"],
            "policies": audit["policies"],
            "counts": audit["counts"],
            "rows": audit["rows"],
            "date_locales": audit["date_locales"],
            "duplicate_targets": audit["duplicate_targets"],
            "node_timings_ms": result.get("node_timings_ms") or {},
        }
