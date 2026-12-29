"""Comprehensive pytest suite for etlgraph deterministic core, LangGraph HITL, and API."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from etlgraph.config import get_settings
from etlgraph.exporters import (
    export_clean_csv,
    export_rag_jsonl,
    export_upsert_sql,
    sanitize_csv_cell,
)
from etlgraph.mapper import propose_mappings
from etlgraph.profiler import UploadValidationError, parse_tabular_content, profile_columns
from etlgraph.schemas import resolve_target_schema
from etlgraph.seed import DEMO_DATASETS
from etlgraph.validators import (
    infer_column_date_locale,
    normalize_email,
    normalize_phone,
    parse_date_value,
    parse_money_to_cents,
    validate_iban_mod97,
)


def test_iban_mod97_valid_and_invalid() -> None:
    valid_ibans = [
        "DE89 3704 0044 0532 0130 00",
        "DE44 5001 0517 5407 3249 31",
        "de12-5001-0517-0648-4898-90",
        "RO49 AAAA 1B31 0075 9384 0000",
        "AT61 1904 3002 3457 3201",
        "MD24 AG00 0225 1000 1310 4168",
        "DE75 5121 0800 1245 1261 99",
    ]
    for iban in valid_ibans:
        ok, clean, _, _ = validate_iban_mod97(iban)
        assert ok, f"Expected valid IBAN: {iban} -> {clean}"
        assert " " not in clean and "-" not in clean

    ok, _, code, _ = validate_iban_mod97("DE89 3704 0044 0532 0130 99")
    assert not ok and code == "INVALID_IBAN_MOD97"

    ok, _, code, _ = validate_iban_mod97("DE89370400440532")
    assert not ok and code == "INVALID_IBAN_MOD97"


def test_date_locale_locking_and_ambiguity() -> None:
    dmy_info = infer_column_date_locale(["21/12/2026", "03/04/2026"])
    assert dmy_info == {"locale": "DMY", "ambiguous": False, "mixed": False}
    ok, iso, _, _ = parse_date_value("03/04/2026", dmy_info)
    assert ok and iso == "2026-04-03"

    mdy_info = infer_column_date_locale(["12/21/2026", "03/04/2026"])
    assert mdy_info == {"locale": "MDY", "ambiguous": False, "mixed": False}
    ok, iso, _, _ = parse_date_value("03/04/2026", mdy_info)
    assert ok and iso == "2026-03-04"

    amb_info = infer_column_date_locale(["03/04/2026", "05/06/2026"])
    assert amb_info["ambiguous"] is True
    ok, iso, code, _ = parse_date_value("03/04/2026", amb_info)
    assert ok and code == "AMBIGUOUS_DATE_LOCALE" and iso == "2026-04-03"

    mixed_info = infer_column_date_locale(["21/12/2026", "12/21/2026"])
    assert mixed_info["mixed"] is True

    ok, _, code, _ = parse_date_value("2026-02-30", {"locale": "ISO", "ambiguous": False, "mixed": False})
    assert not ok and code == "INVALID_DATE"


def test_money_integer_cents_exact_math() -> None:
    cases = [
        ("1.250,50 EUR", 125050, "EUR"),
        ("$1,250.50", 125050, "USD"),
        ("1250.5", 125050, "EUR"),
        ("1 250,50 RON", 125050, "RON"),
        ("9500 lei", 950000, "RON"),
        ("(120.50) EUR", -12050, "EUR"),
        ("€ 4.200,00", 420000, "EUR"),
        ("45 000 MDL", 4500000, "MDL"),
        ("0.10 USD", 10, "USD"),
        ("1.250 EUR", 125000, "EUR"),
    ]
    for raw, exp_cents, exp_curr in cases:
        ok, cents, curr, _, _ = parse_money_to_cents(raw, "EUR")
        assert ok, f"Failed to parse {raw!r}"
        assert cents == exp_cents and isinstance(cents, int), f"{raw!r}: {cents} != {exp_cents}"
        assert curr == exp_curr

    ok, _, _, code, _ = parse_money_to_cents("not_a_number", "EUR")
    assert not ok and code == "INVALID_MONEY"


def test_email_and_phone_hygiene() -> None:
    ok, clean, code, _ = normalize_email("  BILLING@MUELLER-GMBH.DE ")
    assert ok and clean == "billing@mueller-gmbh.de" and code == "AUTO_FIXED_EMAIL"

    ok, _, code, _ = normalize_email("irina@@broken-domain.ro")
    assert not ok and code == "MALFORMED_EMAIL"

    ok, phone, code, _ = normalize_phone("+40 (721) 555-123")
    assert ok and phone == "+40721555123" and code == "AUTO_FIXED_PHONE"

    ok, _, code, _ = normalize_phone("12345")
    assert not ok and code == "INVALID_PHONE"


def test_encoding_fallback_utf8_bom_and_cp1251() -> None:
    bom_bytes = "Nume,Почта\nIon,ion@example.ro\n".encode("utf-8-sig")
    parsed_bom = parse_tabular_content(bom_bytes, "leads.csv")
    assert parsed_bom["encoding_used"] == "utf-8-sig"
    assert parsed_bom["headers"][0] == "Nume"

    cp_bytes = "Имя,Почта\nАлексей,alex@example.md\n".encode("cp1251")
    parsed_cp = parse_tabular_content(cp_bytes, "ru.csv")
    assert parsed_cp["encoding_used"] == "cp1251"
    assert parsed_cp["rows"][0]["Имя"] == "Алексей"

    with pytest.raises(UploadValidationError):
        parse_tabular_content(b"\x00\x01binary", "bad.csv")


def test_multilingual_schema_mapping_en_de_ro_ru() -> None:
    ds = DEMO_DATASETS["md_ro_crm_leads"]
    parsed = parse_tabular_content(ds["raw_content"].encode("utf-8"), ds["filename"])
    profiles = profile_columns(parsed["headers"], parsed["rows"])
    schema = resolve_target_schema("crm_contacts")
    mappings = propose_mappings(profiles, schema, get_settings())
    mapped = {m["source_column"]: m["target_field"] for m in mappings}

    assert mapped["Nume Complet"] == "full_name"
    assert mapped["Почта"] == "email"
    assert mapped["Telefon"] == "phone"
    assert mapped["Companie"] == "company"
    assert mapped["Data Înscrierii"] == "signup_date"
    assert mapped["Buget Estimat"] == "estimated_budget"
    assert mapped["Țara"] == "country"


def test_csv_formula_injection_and_exports() -> None:
    assert sanitize_csv_cell('=HYPERLINK("http://x","y")').startswith("'=HYPERLINK")
    assert sanitize_csv_cell("+1+2").startswith("'+")
    assert sanitize_csv_cell("-cmd").startswith("'-")
    assert sanitize_csv_cell("@SUM(A1)").startswith("'@")
    assert sanitize_csv_cell("  =1+1").startswith("'  =1+1")
    assert sanitize_csv_cell("Normal text") == "Normal text"

    schema = resolve_target_schema("invoices")
    records = [
        {
            "id": "r1",
            "record_key": "invoices:inv-1",
            "target_schema": "invoices",
            "normalized_json": {
                "invoice_id": "INV-1",
                "customer_name": "O'Reilly GmbH",
                "customer_email": "ap@oreilly.de",
                "invoice_date": "2026-12-21",
                "amount_cents": 125050,
                "currency": "EUR",
                "iban": "DE89370400440532013000",
                "notes": "=SUM(A1:A2)",
            },
            "rag_text": "Invoice INV-1 for O'Reilly GmbH.",
        }
    ]
    csv_out = export_clean_csv(records, schema)
    assert "'=SUM(A1:A2)" in csv_out

    sql_out = export_upsert_sql(records, schema)
    assert "ON CONFLICT (invoice_id) DO UPDATE SET" in sql_out
    assert "'O''Reilly GmbH'" in sql_out
    assert "125050" in sql_out

    jsonl_out = export_rag_jsonl(records, "batch_test")
    line = json.loads(jsonl_out.strip())
    assert line["record_key"] == "invoices:inv-1"
    assert line["metadata"]["amount_cents"] == 125050


def test_api_end_to_end_hitl_commit_export_and_cleanup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_file = tmp_path / "test_etlgraph.db"
    monkeypatch.setenv("ETLGRAPH_SQLITE_PATH", str(db_file))
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)

    # Reload server module with isolated SQLite DB.
    import importlib

    import etlgraph.server as server_mod

    importlib.reload(server_mod)
    client = TestClient(server_mod.app)
    headers = {"X-Workspace-Id": "pytest-ws"}

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["storage_backend"] == "sqlite_wal"

    # Analyze messy German invoices -> must pause at LangGraph interrupt() gate!
    analyze_resp = client.post(
        "/api/batches/analyze",
        headers=headers,
        json={"dataset_id": "german_invoices", "target_schema": "invoices"},
    )
    assert analyze_resp.status_code == 200
    data = analyze_resp.json()
    batch_id = data["batch_id"]
    assert data["paused_at_hitl"] is True
    assert data["status"] == "awaiting_review"
    assert data["counts"]["quarantined_rows"] >= 2

    # Preview with override for cryptic Col_7 -> notes
    preview_resp = client.post(
        f"/api/batches/{batch_id}/preview",
        headers=headers,
        json={
            "mapping_overrides": {"Col_7": "notes"},
            "date_locale": "auto",
            "policies": {"INVALID_IBAN_MOD97": "quarantine", "DUPLICATE_KEY": "skip_duplicate"},
        },
    )
    assert preview_resp.status_code == 200
    preview = preview_resp.json()
    col7 = next(m for m in preview["mappings"] if m["source_column"] == "Col_7")
    assert col7["target_field"] == "notes"

    # Commit via LangGraph Command(resume=...)
    commit_resp = client.post(
        f"/api/batches/{batch_id}/commit",
        headers=headers,
        json={
            "mapping_overrides": {"Col_7": "notes"},
            "date_locale": "auto",
            "policies": {"INVALID_IBAN_MOD97": "quarantine", "DUPLICATE_KEY": "skip_duplicate"},
            "reviewer_note": "Approved after mapping Col_7 to notes.",
        },
    )
    assert commit_resp.status_code == 200
    committed = commit_resp.json()
    assert committed["batch"]["status"] == "committed"
    assert committed["counts"]["clean_rows"] >= 1
    assert committed["counts"]["quarantined_rows"] >= 1

    # Verify records, quarantine, and all 4 export formats.
    records_resp = client.get(f"/api/records?batch_id={batch_id}", headers=headers)
    assert records_resp.status_code == 200
    assert records_resp.json()["total"] == committed["counts"]["clean_rows"]

    q_resp = client.get(f"/api/quarantine?batch_id={batch_id}", headers=headers)
    assert q_resp.status_code == 200
    assert q_resp.json()["total"] == committed["counts"]["quarantined_rows"]

    for fmt in ("csv", "sql", "jsonl", "quarantine_csv"):
        exp = client.get(f"/api/exports/{batch_id}/{fmt}", headers=headers)
        assert exp.status_code == 200
        assert len(exp.text) > 10
        if fmt == "csv":
            assert "'=HYPERLINK" in exp.text

    # SSE stream check
    stream_resp = client.post(
        "/api/batches/analyze/stream",
        headers=headers,
        json={"dataset_id": "broken_orders", "target_schema": "ecommerce_orders"},
    )
    assert stream_resp.status_code == 200
    assert "event: node_completed" in stream_resp.text
    assert "event: interrupt_required" in stream_resp.text
    assert "event: analysis_complete" in stream_resp.text

    # Clean up smoke-test batch via API
    del_resp = client.delete(f"/api/batches/{batch_id}", headers=headers)
    assert del_resp.status_code == 200
    assert del_resp.json()["deleted"] is True
    assert client.get(f"/api/batches/{batch_id}", headers=headers).status_code == 404
    os.environ.pop("ETLGRAPH_SQLITE_PATH", None)


def test_quarantined_row_does_not_poison_duplicate_detection() -> None:
    """P0 regression: broken row #1 slated for quarantine must not block valid duplicate row #2."""
    from etlgraph.validators import normalize_and_audit_rows

    schema = resolve_target_schema("invoices")
    mappings = [
        {"source_column": "id", "target_field": "invoice_id"},
        {"source_column": "name", "target_field": "customer_name"},
        {"source_column": "email", "target_field": "customer_email"},
        {"source_column": "date", "target_field": "invoice_date"},
        {"source_column": "amount", "target_field": "amount"},
        {"source_column": "iban", "target_field": "iban"},
    ]
    rows = [
        {
            "id": "INV-900",
            "name": "Nordic GmbH",
            "email": "ap@nordic.de",
            "date": "2026-12-20",
            "amount": "100.00 EUR",
            "iban": "DE89 3704 0044 0532 0130 99",  # invalid Mod-97
        },
        {
            "id": "INV-900",
            "name": "Nordic GmbH",
            "email": "ap@nordic.de",
            "date": "2026-12-20",
            "amount": "100.00 EUR",
            "iban": "DE89 3704 0044 0532 0130 00",  # valid Mod-97
        },
    ]
    audit = normalize_and_audit_rows(rows, schema, mappings)
    assert audit["counts"]["quarantined_rows"] == 1
    assert audit["counts"]["clean_rows"] == 1
    assert audit["counts"]["duplicates_skipped"] == 0
    assert audit["clean_records"][0]["normalized_json"]["iban"] == "DE89370400440532013000"


def test_sql_export_handles_invalid_date_when_keep_flagged() -> None:
    """P1 regression: invalid date kept flagged must emit NULL instead of breaking SQL DATE insert."""
    schema = resolve_target_schema("invoices")
    records = [
        {
            "id": "r-bad-date",
            "record_key": "invoices:inv-bad",
            "target_schema": "invoices",
            "normalized_json": {
                "invoice_id": "INV-BAD",
                "customer_name": "Test GmbH",
                "customer_email": "test@example.de",
                "invoice_date": "2026-02-30",
                "amount_cents": 5000,
                "currency": "EUR",
                "iban": "",
                "notes": "",
            },
            "rag_text": "Invoice INV-BAD",
        }
    ]
    sql_out = export_upsert_sql(records, schema)
    assert "'2026-02-30'" not in sql_out
    assert "NULL /* invalid date kept flagged */" in sql_out


def test_supabase_filter_sanitization_and_rate_limit_fallback() -> None:
    """P0/P1 regression: reject malicious PostgREST filter fragments and fallback rate limiter."""
    from unittest.mock import MagicMock, patch

    from etlgraph.storage import SupabaseStorage

    store = SupabaseStorage("https://example.supabase.co", "service-key")
    mock_resp = MagicMock()
    mock_resp.headers = {"content-range": "0-0/0"}
    mock_resp.json.return_value = []
    mock_resp.raise_for_status.return_value = None

    with patch("etlgraph.storage.httpx.Client") as mock_client_cls:
        mock_client = mock_client_cls.return_value.__enter__.return_value
        mock_client.get.return_value = mock_resp
        store.list_clean_records("demo", search='foo),id.neq.0,or=(bar')
        sent_params = mock_client.get.call_args.kwargs["params"]
        assert "(" not in sent_params["or"][1:-1]
        assert ")" not in sent_params["or"][1:-1]
        assert "," in sent_params["or"]  # only the two legitimate ilike clauses

        store.list_quarantine("demo", issue_code='X"}]')
        q_params = mock_client.get.call_args.kwargs["params"]
        assert q_params["issues"] == 'cs.[{"code": "X\\"}]"}]'

    with patch("etlgraph.storage.httpx.Client") as mock_client_cls:
        mock_client = mock_client_cls.return_value.__enter__.return_value
        mock_client.post.side_effect = RuntimeError("network down")
        allowed1, _ = store.consume_rate_limit("ws:preview:abc", limit=2, window_seconds=60)
        allowed2, _ = store.consume_rate_limit("ws:preview:abc", limit=2, window_seconds=60)
        allowed3, remaining3 = store.consume_rate_limit("ws:preview:abc", limit=2, window_seconds=60)
        assert allowed1 is True
        assert allowed2 is True
        assert allowed3 is False and remaining3 == 0


def test_api_guards_invalid_issue_code_duplicate_targets_and_recommit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """P0/P2 regression: reject unknown issue_code, duplicate mapping commit, and re-commit."""
    import importlib

    db_file = tmp_path / "guards.db"
    monkeypatch.setenv("ETLGRAPH_SQLITE_PATH", str(db_file))
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)

    import etlgraph.server as server_mod

    importlib.reload(server_mod)
    client = TestClient(server_mod.app)
    headers = {"X-Workspace-Id": "guard-ws"}

    bad_q = client.get("/api/quarantine?issue_code=INVALID%22%7D]", headers=headers)
    assert bad_q.status_code == 400

    analyze = client.post(
        "/api/batches/analyze",
        headers=headers,
        json={"dataset_id": "german_invoices", "target_schema": "invoices"},
    )
    assert analyze.status_code == 200
    batch_id = analyze.json()["batch_id"]

    # Two columns mapped to customer_email -> 400
    dup_commit = client.post(
        f"/api/batches/{batch_id}/commit",
        headers=headers,
        json={"mapping_overrides": {"Col_7": "customer_email"}},
    )
    assert dup_commit.status_code == 400
    assert "Duplicate target field assignment" in dup_commit.json()["detail"]

    # Valid commit succeeds -> second commit returns 409
    ok_commit = client.post(
        f"/api/batches/{batch_id}/commit",
        headers=headers,
        json={"mapping_overrides": {"Col_7": "notes"}},
    )
    assert ok_commit.status_code == 200

    re_commit = client.post(
        f"/api/batches/{batch_id}/commit",
        headers=headers,
        json={"mapping_overrides": {"Col_7": "notes"}},
    )
    assert re_commit.status_code == 409

    # Cleanup via API
    assert client.delete(f"/api/batches/{batch_id}", headers=headers).status_code == 200
    os.environ.pop("ETLGRAPH_SQLITE_PATH", None)
