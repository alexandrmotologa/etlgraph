"""Encoding fallback, safe CSV/TSV/JSON parsing, and column profiling."""

from __future__ import annotations

import csv
import io
import json
import re
from typing import Any

from etlgraph.config import MAX_COLUMNS, MAX_ROWS, MAX_UPLOAD_BYTES

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")
IBAN_HINT_RE = re.compile(r"^[A-Za-z]{2}\d{2}[A-Za-z0-9\s-]{8,34}$")
DATE_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}(?:[T\s]\d{2}:\d{2}(?::\d{2})?(?:Z|[+-]\d{2}:?\d{2})?)?$")
DATE_DOT_RE = re.compile(r"^\d{1,2}\.\d{1,2}\.\d{4}$")
DATE_SLASH_RE = re.compile(r"^\d{1,2}/\d{1,2}/\d{4}$")
MONEY_HINT_RE = re.compile(
    r"^\s*\(?[-+]?(?:EUR|USD|GBP|RON|MDL|CHF|PLN|€|\$|£|lei)?\s*[\d\s.,\u00a0\u202f]+\s*(?:EUR|USD|GBP|RON|MDL|CHF|PLN|€|\$|£|lei)?\)?\s*$",
    re.IGNORECASE,
)
CURRENCY_TOKEN_RE = re.compile(r"(EUR|USD|GBP|RON|MDL|CHF|PLN|€|\$|£|\blei\b)", re.IGNORECASE)
PHONE_HINT_RE = re.compile(r"^\+?\d[\d\s().-]{6,20}\d$")
ID_HINT_RE = re.compile(r"^(?:INV|ORD|REC|BILL|RE|CMD|#)?[-_ ]?[A-Z0-9]{2,6}[-_/]?\d{2,10}$", re.IGNORECASE)
COUNTRY_SET = {
    "de", "ro", "md", "fr", "gb", "uk", "es", "it", "nl", "at", "ch", "pl", "us", "be",
    "germany", "deutschland", "romania", "moldova", "france", "spain", "italy", "austria",
    "switzerland", "poland", "united states", "united kingdom", "germania", "германия",
    "румыния", "молдова",
}


class UploadValidationError(ValueError):
    """Raised when uploaded content exceeds hard bounds or fails safe parsing."""


def decode_bytes_safely(raw_bytes: bytes) -> tuple[str, str]:
    """Decode uploaded bytes with UTF-8 BOM, UTF-8, Windows-1251, and Latin-1 fallback."""
    if len(raw_bytes) > MAX_UPLOAD_BYTES:
        raise UploadValidationError(
            f"Upload exceeds maximum size of {MAX_UPLOAD_BYTES // 1024} KB."
        )
    if not raw_bytes or not raw_bytes.strip():
        raise UploadValidationError("Uploaded file is empty.")
    if b"\x00" in raw_bytes:
        raise UploadValidationError("Binary files are not supported. Upload UTF-8/CP1251 CSV, TSV, or JSON.")

    if raw_bytes.startswith(b"\xef\xbb\xbf"):
        return raw_bytes.decode("utf-8-sig"), "utf-8-sig"

    try:
        return raw_bytes.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        pass

    # Heuristic: prefer cp1251 over latin-1 when high bytes decode into Cyrillic letters.
    try:
        cp_text = raw_bytes.decode("cp1251")
        cyrillic_count = sum(1 for ch in cp_text if "\u0400" <= ch <= "\u04ff")
        high_bytes = sum(1 for b in raw_bytes if b >= 0xC0)
        if high_bytes > 0 and cyrillic_count >= max(2, int(high_bytes * 0.5)):
            return cp_text, "cp1251"
    except UnicodeDecodeError:
        pass

    return raw_bytes.decode("latin-1"), "latin-1"


def detect_source_format(filename: str, text: str, requested: str = "auto") -> str:
    if requested in ("csv", "tsv", "json"):
        return requested
    lower = filename.lower()
    if lower.endswith(".json"):
        return "json"
    if lower.endswith(".tsv"):
        return "tsv"
    stripped = text.lstrip()
    if stripped.startswith("[") or stripped.startswith("{"):
        return "json"
    return "csv"


def _flatten_json_row(row: dict[str, Any]) -> dict[str, str]:
    flat: dict[str, str] = {}
    for key, val in row.items():
        if isinstance(val, dict):
            for sub_key, sub_val in val.items():
                flat[f"{key}_{sub_key}"] = "" if sub_val is None else str(sub_val)
        elif isinstance(val, list):
            flat[str(key)] = ", ".join(str(x) for x in val)
        else:
            flat[str(key)] = "" if val is None else str(val)
    return flat


def parse_tabular_content(
    raw_bytes: bytes,
    filename: str = "upload.csv",
    source_format: str = "auto",
) -> dict[str, Any]:
    """Parse CSV, TSV, or JSON into normalized header list + row dicts."""
    text, encoding_used = decode_bytes_safely(raw_bytes)
    fmt = detect_source_format(filename, text, source_format)

    if fmt == "json":
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise UploadValidationError(f"Invalid JSON input: {exc.msg}") from exc

        if isinstance(payload, dict):
            for wrapper_key in ("data", "rows", "records", "items"):
                if isinstance(payload.get(wrapper_key), list):
                    payload = payload[wrapper_key]
                    break
            else:
                raise UploadValidationError(
                    "JSON input must be an array of objects or an object containing a data/rows/records array."
                )

        if not isinstance(payload, list) or not payload:
            raise UploadValidationError("JSON input contains no rows.")

        rows: list[dict[str, str]] = []
        headers: list[str] = []
        seen_headers: set[str] = set()
        for idx, item in enumerate(payload):
            if not isinstance(item, dict):
                raise UploadValidationError(f"JSON item at index {idx} is not an object.")
            flat = _flatten_json_row(item)
            for key in flat:
                if key not in seen_headers:
                    seen_headers.add(key)
                    headers.append(key)
            rows.append(flat)

        if len(rows) > MAX_ROWS:
            raise UploadValidationError(f"Batch exceeds maximum of {MAX_ROWS} rows (got {len(rows)}).")
        if len(headers) > MAX_COLUMNS:
            raise UploadValidationError(
                f"Batch exceeds maximum of {MAX_COLUMNS} columns (got {len(headers)})."
            )
        normalized_rows = [{h: r.get(h, "") for h in headers} for r in rows]
        return {
            "source_format": "json",
            "encoding_used": encoding_used,
            "delimiter_used": "json",
            "headers": headers,
            "rows": normalized_rows,
        }

    # Handle Excel sep=<delim> directive on line 1.
    forced_delimiter: str | None = None
    lines = text.splitlines()
    if lines and lines[0].strip().lower().startswith("sep=") and len(lines[0].strip()) == 5:
        candidate = lines[0].strip()[4]
        if candidate in (",", ";", "\t", "|"):
            forced_delimiter = candidate
            text = "\n".join(lines[1:])

    if fmt == "tsv":
        delimiter = "\t"
    elif forced_delimiter:
        delimiter = forced_delimiter
    else:
        sample = text[:8192]
        candidates = [",", ";", "\t", "|"]
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters="".join(candidates))
            delimiter = dialect.delimiter
        except csv.Error:
            first_line = text.splitlines()[0] if text.splitlines() else ""
            delimiter = max(candidates, key=lambda d: first_line.count(d))

    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
    all_rows = [row for row in reader if any(cell.strip() for cell in row)]
    if len(all_rows) < 2:
        raise UploadValidationError("Tabular file must contain a header row and at least one data row.")

    raw_headers = all_rows[0]
    headers = []
    seen_names: dict[str, int] = {}
    for idx, col in enumerate(raw_headers):
        clean = col.strip() or f"Column_{idx + 1}"
        if clean in seen_names:
            seen_names[clean] += 1
            clean = f"{clean}_{seen_names[clean]}"
        else:
            seen_names[clean] = 1
        headers.append(clean)

    if len(headers) > MAX_COLUMNS:
        raise UploadValidationError(
            f"Batch exceeds maximum of {MAX_COLUMNS} columns (got {len(headers)})."
        )

    data_rows = all_rows[1:]
    if len(data_rows) > MAX_ROWS:
        raise UploadValidationError(
            f"Batch exceeds maximum of {MAX_ROWS} rows (got {len(data_rows)})."
        )

    rows = []
    for raw_row in data_rows:
        row_dict: dict[str, str] = {}
        for col_idx, header in enumerate(headers):
            row_dict[header] = raw_row[col_idx] if col_idx < len(raw_row) else ""
        rows.append(row_dict)

    return {
        "source_format": fmt,
        "encoding_used": encoding_used,
        "delimiter_used": delimiter,
        "headers": headers,
        "rows": rows,
    }


def _compute_value_signals(values: list[str]) -> dict[str, float]:
    if not values:
        return {
            "email": 0.0,
            "iban": 0.0,
            "date": 0.0,
            "money": 0.0,
            "phone": 0.0,
            "country": 0.0,
            "id": 0.0,
        }

    total = len(values)
    email_hits = 0
    iban_hits = 0
    date_hits = 0
    money_hits = 0
    phone_hits = 0
    country_hits = 0
    id_hits = 0

    for raw in values:
        v = raw.strip()
        if EMAIL_RE.match(v):
            email_hits += 1
        compact = re.sub(r"[\s-]+", "", v).upper()
        if IBAN_HINT_RE.match(v) and 15 <= len(compact) <= 34 and compact[:2].isalpha() and compact[2:4].isdigit():
            iban_hits += 1
        if DATE_ISO_RE.match(v) or DATE_DOT_RE.match(v) or DATE_SLASH_RE.match(v):
            date_hits += 1
        if MONEY_HINT_RE.match(v) and re.search(r"\d", v):
            has_currency = bool(CURRENCY_TOKEN_RE.search(v))
            has_decimal = bool(re.search(r"[.,]\d{1,2}\)?\s*(?:EUR|USD|GBP|RON|MDL|CHF|PLN|€|\$|£|lei)?$", v, re.IGNORECASE))
            if has_currency or has_decimal:
                money_hits += 1
        digits_only = re.sub(r"\D", "", v)
        if PHONE_HINT_RE.match(v) and 7 <= len(digits_only) <= 15 and not DATE_ISO_RE.match(v):
            phone_hits += 1
        if v.lower() in COUNTRY_SET or (len(v) == 2 and v.isalpha() and v.upper() in {
            "DE", "RO", "MD", "FR", "GB", "UK", "ES", "IT", "NL", "AT", "CH", "PL", "US", "BE", "SE", "DK", "NO", "FI"
        }):
            country_hits += 1
        if ID_HINT_RE.match(v) and not DATE_ISO_RE.match(v) and not EMAIL_RE.match(v) and not IBAN_HINT_RE.match(v):
            id_hits += 1

    return {
        "email": round(email_hits / total, 4),
        "iban": round(iban_hits / total, 4),
        "date": round(date_hits / total, 4),
        "money": round(money_hits / total, 4),
        "phone": round(phone_hits / total, 4),
        "country": round(country_hits / total, 4),
        "id": round(id_hits / total, 4),
    }


def _infer_column_type(signals: dict[str, float]) -> str:
    ordered = [
        ("email", signals["email"]),
        ("iban", signals["iban"]),
        ("date", signals["date"]),
        ("money", signals["money"]),
        ("phone", signals["phone"]),
        ("country", signals["country"]),
        ("id", signals["id"]),
    ]
    best_type, best_score = max(ordered, key=lambda pair: pair[1])
    if best_score >= 0.5:
        return best_type
    return "string"


def profile_columns(headers: list[str], rows: list[dict[str, str]]) -> list[dict[str, Any]]:
    """Compute column statistics, sample values, and pattern match ratios."""
    total_rows = len(rows)
    profiles: list[dict[str, Any]] = []
    for header in headers:
        all_vals = [str(row.get(header, "") or "") for row in rows]
        non_empty = [v.strip() for v in all_vals if v.strip()]
        null_count = total_rows - len(non_empty)
        unique_values = {v.lower() for v in non_empty}
        signals = _compute_value_signals(non_empty)
        samples: list[str] = []
        seen_samples: set[str] = set()
        for v in non_empty:
            if v not in seen_samples:
                seen_samples.add(v)
                samples.append(v[:80])
            if len(samples) >= 5:
                break

        profiles.append(
            {
                "column": header,
                "total_rows": total_rows,
                "non_empty_count": len(non_empty),
                "null_count": null_count,
                "null_pct": round((null_count / total_rows) * 100, 1) if total_rows else 0.0,
                "unique_count": len(unique_values),
                "unique_pct": round((len(unique_values) / len(non_empty)) * 100, 1) if non_empty else 0.0,
                "inferred_type": _infer_column_type(signals),
                "value_signals": signals,
                "sample_values": samples,
            }
        )
    return profiles
