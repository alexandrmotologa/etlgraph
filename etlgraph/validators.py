"""Deterministic normalization, ISO 7064 Mod-97 IBAN validation, and duplicate detection."""

from __future__ import annotations

import datetime as dt
import hashlib
import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from difflib import SequenceMatcher
from typing import Any

from etlgraph.schemas import TargetSchemaSpec

# ISO 13616 official IBAN lengths by two-letter country code.
IBAN_LENGTHS: dict[str, int] = {
    "AL": 28, "AD": 24, "AT": 20, "AZ": 28, "BH": 22, "BY": 28, "BE": 16, "BA": 20,
    "BR": 29, "BG": 22, "CR": 22, "HR": 21, "CY": 28, "CZ": 24, "DK": 18, "DO": 28,
    "EE": 20, "FO": 18, "FI": 18, "FR": 27, "GE": 22, "DE": 22, "GI": 23, "GR": 27,
    "GL": 18, "GT": 28, "HU": 28, "IS": 26, "IQ": 23, "IE": 22, "IL": 23, "IT": 27,
    "JO": 30, "KZ": 20, "XK": 20, "KW": 30, "LV": 21, "LB": 28, "LI": 21, "LT": 20,
    "LU": 20, "MK": 19, "MT": 31, "MR": 27, "MU": 30, "MC": 27, "MD": 24, "ME": 22,
    "NL": 18, "NO": 15, "PK": 24, "PS": 29, "PL": 28, "PT": 25, "QA": 29, "RO": 24,
    "LC": 32, "SM": 27, "ST": 25, "SA": 24, "RS": 22, "SC": 31, "SK": 24, "SI": 19,
    "ES": 24, "SE": 24, "CH": 21, "TN": 24, "TR": 26, "UA": 29, "AE": 23, "GB": 22,
    "VA": 22, "VG": 24,
}

ISO_DATE_RE = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})(?:[T\s]\d{2}:\d{2}(?::\d{2})?(?:Z|[+-]\d{2}:?\d{2})?)?$"
)
DOT_DATE_RE = re.compile(r"^(\d{1,2})\.(\d{1,2})\.(\d{4})$")
SLASH_DATE_RE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")
ISO_SLASH_RE = re.compile(r"^(\d{4})/(\d{1,2})/(\d{1,2})$")

EMAIL_STRICT_RE = re.compile(
    r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}$"
)

CURRENCY_MAP: dict[str, str] = {
    "€": "EUR",
    "eur": "EUR",
    "$": "USD",
    "usd": "USD",
    "£": "GBP",
    "gbp": "GBP",
    "ron": "RON",
    "lei": "RON",
    "mdl": "MDL",
    "chf": "CHF",
    "pln": "PLN",
}

CURRENCY_TOKEN_RE = re.compile(r"(EUR|USD|GBP|RON|MDL|CHF|PLN|€|\$|£|\blei\b)", re.IGNORECASE)

COUNTRY_ALIASES: dict[str, str] = {
    "de": "DE", "germany": "DE", "deutschland": "DE", "germania": "DE", "германия": "DE",
    "ro": "RO", "romania": "RO", "românia": "RO", "rumänien": "RO", "румыния": "RO",
    "md": "MD", "moldova": "MD", "republic of moldova": "MD", "молдова": "MD",
    "fr": "FR", "france": "FR", "frankreich": "FR", "франция": "FR",
    "gb": "GB", "uk": "GB", "united kingdom": "GB",
    "us": "US", "usa": "US", "united states": "US",
    "at": "AT", "austria": "AT", "österreich": "AT",
    "ch": "CH", "switzerland": "CH", "schweiz": "CH",
    "pl": "PL", "poland": "PL", "polen": "PL",
    "it": "IT", "italy": "IT", "italien": "IT",
    "es": "ES", "spain": "ES", "spanien": "ES",
    "nl": "NL", "netherlands": "NL",
}

DEFAULT_POLICIES: dict[str, str] = {
    "INVALID_IBAN_MOD97": "quarantine",
    "INVALID_DATE": "quarantine",
    "AMBIGUOUS_DATE_LOCALE": "auto_fix",
    "MIXED_DATE_LOCALE": "quarantine",
    "INVALID_MONEY": "quarantine",
    "MALFORMED_EMAIL": "quarantine",
    "INVALID_PHONE": "auto_fix",
    "MISSING_REQUIRED": "quarantine",
    "DUPLICATE_KEY": "skip_duplicate",
    "NEAR_DUPLICATE": "skip_duplicate",
}

ISSUE_LABELS: dict[str, str] = {
    "INVALID_IBAN_MOD97": "Invalid IBAN checksum (Mod-97)",
    "INVALID_DATE": "Invalid calendar date",
    "AMBIGUOUS_DATE_LOCALE": "Ambiguous date locale (DMY vs MDY)",
    "MIXED_DATE_LOCALE": "Mixed DMY and MDY dates in column",
    "INVALID_MONEY": "Unparseable monetary amount",
    "MALFORMED_EMAIL": "Malformed email address",
    "INVALID_PHONE": "Invalid phone number length",
    "MISSING_REQUIRED": "Missing required field",
    "DUPLICATE_KEY": "Exact duplicate primary key",
    "NEAR_DUPLICATE": "Near-duplicate record",
    "AUTO_FIXED_DATE": "Normalized date to ISO YYYY-MM-DD",
    "AUTO_FIXED_MONEY": "Parsed money into integer cents",
    "AUTO_FIXED_EMAIL": "Trimmed and lowercased email",
    "AUTO_FIXED_IBAN": "Normalized IBAN formatting",
    "AUTO_FIXED_PHONE": "Normalized phone format",
    "AUTO_FIXED_COUNTRY": "Normalized country to ISO-2",
}


def validate_iban_mod97(raw: str) -> tuple[bool, str, str | None, str | None]:
    """Validate IBAN using ISO 13616 length table and ISO 7064 Mod-97 checksum.

    Returns (is_valid, normalized_iban, issue_code, message).
    """
    cleaned = re.sub(r"[\s-]+", "", raw.strip()).upper()
    if not cleaned:
        return True, "", None, None

    if not re.match(r"^[A-Z]{2}[0-9]{2}[A-Z0-9]+$", cleaned):
        return False, cleaned, "INVALID_IBAN_MOD97", "IBAN contains invalid characters or prefix."

    country = cleaned[:2]
    expected_len = IBAN_LENGTHS.get(country)
    if expected_len is not None and len(cleaned) != expected_len:
        return (
            False,
            cleaned,
            "INVALID_IBAN_MOD97",
            f"{country} IBAN must be {expected_len} characters (got {len(cleaned)}).",
        )
    if expected_len is None and not (15 <= len(cleaned) <= 34):
        return (
            False,
            cleaned,
            "INVALID_IBAN_MOD97",
            f"IBAN length {len(cleaned)} is outside ISO 13616 range (15-34).",
        )

    rearranged = cleaned[4:] + cleaned[:4]
    remainder = 0
    for ch in rearranged:
        if ch.isdigit():
            remainder = (remainder * 10 + int(ch)) % 97
        else:
            val = ord(ch) - 55  # A=10 .. Z=35
            remainder = (remainder * 100 + val) % 97

    if remainder != 1:
        return (
            False,
            cleaned,
            "INVALID_IBAN_MOD97",
            f"ISO 7064 Mod-97 checksum failed (remainder {remainder}, expected 1).",
        )

    if cleaned != raw.strip():
        return True, cleaned, "AUTO_FIXED_IBAN", "Stripped whitespace/hyphens and uppercased IBAN."
    return True, cleaned, None, None


def infer_column_date_locale(values: list[str], forced_locale: str = "auto") -> dict[str, Any]:
    """Infer whether slash-delimited dates in a column are DMY, MDY, mixed, or ambiguous."""
    if forced_locale in ("DMY", "MDY"):
        return {"locale": forced_locale, "ambiguous": False, "mixed": False}

    saw_first_gt_12 = False
    saw_second_gt_12 = False
    saw_slash = False

    for raw in values:
        v = raw.strip()
        m = SLASH_DATE_RE.match(v)
        if not m:
            continue
        saw_slash = True
        a, b = int(m.group(1)), int(m.group(2))
        if a > 12:
            saw_first_gt_12 = True
        if b > 12:
            saw_second_gt_12 = True

    if not saw_slash:
        return {"locale": "ISO", "ambiguous": False, "mixed": False}
    if saw_first_gt_12 and saw_second_gt_12:
        return {"locale": "MIXED", "ambiguous": True, "mixed": True}
    if saw_first_gt_12:
        return {"locale": "DMY", "ambiguous": False, "mixed": False}
    if saw_second_gt_12:
        return {"locale": "MDY", "ambiguous": False, "mixed": False}
    return {"locale": "DMY", "ambiguous": True, "mixed": False}


def parse_date_value(
    raw: str,
    column_locale_info: dict[str, Any],
) -> tuple[bool, str, str | None, str | None]:
    """Normalize ISO, EU dot, or slash dates into ISO YYYY-MM-DD."""
    v = raw.strip()
    if not v:
        return True, "", None, None

    m = ISO_DATE_RE.match(v)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            iso = dt.date(y, mo, d).isoformat()
        except ValueError:
            return False, v, "INVALID_DATE", f"Calendar date {v!r} does not exist."
        if iso != v:
            return True, iso, "AUTO_FIXED_DATE", "Stripped timestamp to ISO YYYY-MM-DD."
        return True, iso, None, None

    m = ISO_SLASH_RE.match(v)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            iso = dt.date(y, mo, d).isoformat()
        except ValueError:
            return False, v, "INVALID_DATE", f"Calendar date {v!r} does not exist."
        return True, iso, "AUTO_FIXED_DATE", "Converted YYYY/MM/DD to ISO YYYY-MM-DD."

    m = DOT_DATE_RE.match(v)
    if m:
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            iso = dt.date(y, mo, d).isoformat()
        except ValueError:
            return False, v, "INVALID_DATE", f"Calendar date {v!r} does not exist."
        return True, iso, "AUTO_FIXED_DATE", "Normalized EU DD.MM.YYYY date to ISO."

    m = SLASH_DATE_RE.match(v)
    if m:
        a, b, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        locale = column_locale_info["locale"]
        if locale == "MIXED":
            if a > 12 and b <= 12:
                try:
                    return (
                        True,
                        dt.date(y, b, a).isoformat(),
                        "MIXED_DATE_LOCALE",
                        "Column mixes DMY and MDY; parsed row as DD/MM/YYYY.",
                    )
                except ValueError:
                    return False, v, "INVALID_DATE", f"Calendar date {v!r} does not exist."
            if b > 12 and a <= 12:
                try:
                    return (
                        True,
                        dt.date(y, a, b).isoformat(),
                        "MIXED_DATE_LOCALE",
                        "Column mixes DMY and MDY; parsed row as MM/DD/YYYY.",
                    )
                except ValueError:
                    return False, v, "INVALID_DATE", f"Calendar date {v!r} does not exist."
            return (
                False,
                v,
                "MIXED_DATE_LOCALE",
                "Ambiguous slash date inside mixed DMY/MDY column; choose explicit locale.",
            )

        if locale == "MDY":
            mo, d = a, b
        else:
            d, mo = a, b

        try:
            iso = dt.date(y, mo, d).isoformat()
        except ValueError:
            return False, v, "INVALID_DATE", f"Calendar date {v!r} invalid for {locale} locale."

        if column_locale_info.get("ambiguous"):
            return (
                True,
                iso,
                "AMBIGUOUS_DATE_LOCALE",
                f"Both tokens <= 12; proposed {locale} ({iso}). Confirm locale at review gate.",
            )
        return True, iso, "AUTO_FIXED_DATE", f"Normalized {locale} slash date to ISO."

    return False, v, "INVALID_DATE", f"Unrecognized date format: {v!r}."


def parse_money_to_cents(
    raw: str,
    default_currency: str = "EUR",
) -> tuple[bool, int | None, str | None, str | None, str | None]:
    """Parse monetary text strictly with Decimal into integer cents and ISO currency."""
    v = raw.strip()
    if not v:
        return True, None, None, None, None

    negative = False
    currency: str | None = None
    m = CURRENCY_TOKEN_RE.search(v)
    if m:
        currency = CURRENCY_MAP.get(m.group(1).lower(), m.group(1).upper())
        v = (v[: m.start()] + " " + v[m.end() :]).strip()

    if v.startswith("(") and v.endswith(")"):
        negative = True
        v = v[1:-1].strip()

    v = v.replace("\u00a0", "").replace("\u202f", "").replace(" ", "").strip()
    if v.startswith("-"):
        negative = True
        v = v[1:]
    elif v.startswith("+"):
        v = v[1:]

    if not v or not re.match(r"^\d[\d.,]*$", v):
        return False, None, currency, "INVALID_MONEY", f"Cannot parse monetary amount {raw!r}."

    has_dot = "." in v
    has_comma = "," in v

    if has_dot and has_comma:
        last_dot = v.rfind(".")
        last_comma = v.rfind(",")
        if last_comma > last_dot:
            normalized_num = v.replace(".", "").replace(",", ".")
        else:
            normalized_num = v.replace(",", "")
    elif has_comma:
        if v.count(",") > 1:
            normalized_num = v.replace(",", "")
        else:
            left, right = v.split(",", 1)
            if len(right) == 3 and 1 <= len(left) <= 3:
                normalized_num = left + right
            else:
                normalized_num = f"{left}.{right}"
    elif has_dot:
        if v.count(".") > 1:
            normalized_num = v.replace(".", "")
        else:
            left, right = v.split(".", 1)
            if (
                len(right) == 3
                and 1 <= len(left) <= 3
                and (currency or default_currency) in {"EUR", "RON", "MDL", "CHF", "PLN"}
            ):
                normalized_num = left + right
            else:
                normalized_num = v
    else:
        normalized_num = v

    try:
        dec = Decimal(normalized_num)
    except InvalidOperation:
        return False, None, currency, "INVALID_MONEY", f"Invalid decimal amount {raw!r}."

    if negative:
        dec = -dec

    cents = int((dec * Decimal("100")).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    final_currency = currency or default_currency
    formatted = f"{cents / 100:.2f} {final_currency}"
    changed = raw.strip() != formatted
    return (
        True,
        cents,
        final_currency,
        "AUTO_FIXED_MONEY" if changed else None,
        f"Converted to {cents} integer cents ({final_currency})." if changed else None,
    )


def format_cents_display(cents: int | None, currency: str | None) -> str:
    if cents is None:
        return ""
    sign = "-" if cents < 0 else ""
    abs_cents = abs(cents)
    whole, frac = divmod(abs_cents, 100)
    return f"{sign}{whole}.{frac:02d} {currency or 'EUR'}"


def normalize_email(raw: str) -> tuple[bool, str, str | None, str | None]:
    v = raw.strip()
    if not v:
        return True, "", None, None
    lower = v.lower()
    if ".." in lower or not EMAIL_STRICT_RE.match(lower):
        return False, lower, "MALFORMED_EMAIL", f"Email {raw!r} is missing a valid local part or domain."
    if lower != raw:
        return True, lower, "AUTO_FIXED_EMAIL", "Trimmed whitespace and lowercased email."
    return True, lower, None, None


def normalize_phone(raw: str) -> tuple[bool, str, str | None, str | None]:
    v = raw.strip()
    if not v:
        return True, "", None, None
    has_plus = v.startswith("+") or v.startswith("00")
    digits = re.sub(r"\D", "", v)
    if v.startswith("00") and len(digits) > 2:
        digits = digits[2:]
    normalized = f"+{digits}" if has_plus else digits
    if not (7 <= len(digits) <= 15):
        return False, normalized, "INVALID_PHONE", f"Phone has {len(digits)} digits (expected 7-15)."
    if normalized != raw:
        return True, normalized, "AUTO_FIXED_PHONE", "Normalized phone punctuation."
    return True, normalized, None, None


def normalize_country(raw: str) -> tuple[bool, str, str | None, str | None]:
    v = raw.strip()
    if not v:
        return True, "", None, None
    key = v.lower()
    if key in COUNTRY_ALIASES:
        iso = COUNTRY_ALIASES[key]
        if iso != raw:
            return True, iso, "AUTO_FIXED_COUNTRY", f"Normalized country to ISO-2 code {iso}."
        return True, iso, None, None
    if len(v) == 2 and v.isalpha():
        iso = v.upper()
        if iso != raw:
            return True, iso, "AUTO_FIXED_COUNTRY", f"Uppercased country code to {iso}."
        return True, iso, None, None
    return True, v, None, None


def _compute_record_key(schema: TargetSchemaSpec, normalized: dict[str, Any], row_index: int) -> str:
    pk_field = schema.primary_key
    pk_val = normalized.get(pk_field)
    if pk_val is not None and str(pk_val).strip():
        return f"{schema.id}:{str(pk_val).strip().lower()}"
    for fallback in ("email", "customer_email", "invoice_id", "order_id"):
        fb_val = normalized.get(fallback)
        if fb_val is not None and str(fb_val).strip():
            return f"{schema.id}:{str(fb_val).strip().lower()}"
    digest = hashlib.sha256(str(sorted(normalized.items())).encode("utf-8")).hexdigest()[:16]
    return f"{schema.id}:row-{row_index}-{digest}"


def _build_rag_text(schema: TargetSchemaSpec, normalized: dict[str, Any]) -> str:
    ctx: dict[str, Any] = {}
    for k, v in normalized.items():
        ctx[k] = "" if v is None else v
    if "amount_cents" in normalized:
        ctx.setdefault("amount_display", format_cents_display(normalized.get("amount_cents"), normalized.get("currency")))
    if "estimated_budget_cents" in normalized:
        ctx.setdefault(
            "amount_display",
            format_cents_display(normalized.get("estimated_budget_cents"), normalized.get("currency")),
        )
    for field in schema.fields:
        ctx.setdefault(field.name, "")
    ctx.setdefault("currency", "EUR")
    ctx.setdefault("amount_display", "")
    ctx.setdefault("amount_cents", "")
    ctx.setdefault("estimated_budget_cents", "")
    try:
        text = schema.rag_template.format(**ctx)
    except KeyError:
        parts = [f"{k}: {v}" for k, v in normalized.items() if v not in (None, "")]
        text = " | ".join(parts)
    return re.sub(r"\s+", " ", text).strip()


def _detect_default_currency(values: list[str]) -> str:
    counts: dict[str, int] = {}
    for raw in values:
        m = CURRENCY_TOKEN_RE.search(raw)
        if m:
            code = CURRENCY_MAP.get(m.group(1).lower(), m.group(1).upper())
            counts[code] = counts.get(code, 0) + 1
    if not counts:
        return "EUR"
    return max(counts.items(), key=lambda item: item[1])[0]


def normalize_and_audit_rows(
    rows: list[dict[str, str]],
    schema: TargetSchemaSpec,
    mappings: list[dict[str, Any]],
    date_locale: str = "auto",
    policies: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Run deterministic normalization, validation, duplicate detection, and row-diff audit."""
    effective_policies = dict(DEFAULT_POLICIES)
    if policies:
        for code, action in policies.items():
            if code in DEFAULT_POLICIES:
                effective_policies[code] = action

    # Map target field -> source column (first wins if duplicate assignment exists).
    target_to_source: dict[str, str] = {}
    duplicate_targets: list[str] = []
    for entry in mappings:
        target = entry.get("target_field")
        if not target:
            continue
        if target in target_to_source:
            duplicate_targets.append(target)
        else:
            target_to_source[target] = entry["source_column"]

    field_by_name = {f.name: f for f in schema.fields}

    # Pre-scan date locale and default currency per mapped column.
    column_date_locales: dict[str, dict[str, Any]] = {}
    column_default_currency: dict[str, str] = {}
    for target, src in target_to_source.items():
        spec = field_by_name.get(target)
        if not spec:
            continue
        col_values = [str(r.get(src, "") or "") for r in rows]
        if spec.data_type == "date":
            column_date_locales[target] = infer_column_date_locale(col_values, date_locale)
        elif spec.data_type == "money":
            column_default_currency[target] = _detect_default_currency(col_values)

    seen_exact_keys: dict[str, int] = {}
    seen_fingerprints: list[tuple[int, str, int | None, str]] = []
    audited_rows: list[dict[str, Any]] = []
    anomaly_counts: dict[str, int] = {}
    clean_records: list[dict[str, Any]] = []
    quarantine_rows: list[dict[str, Any]] = []

    fixed_rows_count = 0
    duplicates_skipped_count = 0

    for row_index, raw_row in enumerate(rows):
        normalized: dict[str, Any] = {}
        cells: list[dict[str, Any]] = []
        row_issues: list[dict[str, str]] = []
        row_has_fix = False
        row_action = "commit"

        for field in schema.fields:
            src_col = target_to_source.get(field.name)
            raw_val = str(raw_row.get(src_col, "") or "") if src_col else ""
            trimmed = raw_val.strip()

            if not trimmed:
                if field.required:
                    msg = f"Required field '{field.label}' is empty."
                    row_issues.append({"code": "MISSING_REQUIRED", "field": field.name, "message": msg})
                    anomaly_counts["MISSING_REQUIRED"] = anomaly_counts.get("MISSING_REQUIRED", 0) + 1
                    cells.append({
                        "field": field.name,
                        "source_column": src_col,
                        "raw": raw_val,
                        "clean": "",
                        "status": "error",
                        "issue_code": "MISSING_REQUIRED",
                        "message": msg,
                    })
                else:
                    normalized[field.name] = ""
                    cells.append({
                        "field": field.name,
                        "source_column": src_col,
                        "raw": raw_val,
                        "clean": "",
                        "status": "unchanged",
                        "issue_code": None,
                        "message": None,
                    })
                continue

            if field.data_type == "date":
                ok, iso, code, msg = parse_date_value(raw_val, column_date_locales[field.name])
                normalized[field.name] = iso
                if not ok:
                    row_issues.append({"code": code or "INVALID_DATE", "field": field.name, "message": msg or ""})
                    anomaly_counts[code or "INVALID_DATE"] = anomaly_counts.get(code or "INVALID_DATE", 0) + 1
                    status = "error"
                elif code in ("AMBIGUOUS_DATE_LOCALE", "MIXED_DATE_LOCALE"):
                    row_issues.append({"code": code, "field": field.name, "message": msg or ""})
                    anomaly_counts[code] = anomaly_counts.get(code, 0) + 1
                    row_has_fix = True
                    status = "warning"
                elif code == "AUTO_FIXED_DATE":
                    row_has_fix = True
                    status = "fixed"
                else:
                    status = "unchanged"
                cells.append({
                    "field": field.name,
                    "source_column": src_col,
                    "raw": raw_val,
                    "clean": iso,
                    "status": status,
                    "issue_code": code,
                    "message": msg,
                })

            elif field.data_type == "money":
                ok, cents, currency, code, msg = parse_money_to_cents(
                    raw_val,
                    column_default_currency.get(field.name, "EUR"),
                )
                cents_key = f"{field.name}_cents"
                normalized[cents_key] = cents
                normalized["currency"] = currency or column_default_currency.get(field.name, "EUR")
                display = format_cents_display(cents, normalized["currency"]) if ok and cents is not None else raw_val
                if not ok:
                    row_issues.append({"code": code or "INVALID_MONEY", "field": field.name, "message": msg or ""})
                    anomaly_counts[code or "INVALID_MONEY"] = anomaly_counts.get(code or "INVALID_MONEY", 0) + 1
                    status = "error"
                elif code == "AUTO_FIXED_MONEY":
                    row_has_fix = True
                    status = "fixed"
                else:
                    status = "unchanged"
                cells.append({
                    "field": field.name,
                    "source_column": src_col,
                    "raw": raw_val,
                    "clean": display,
                    "status": status,
                    "issue_code": code,
                    "message": msg,
                })

            elif field.data_type == "iban":
                ok, clean_iban, code, msg = validate_iban_mod97(raw_val)
                normalized[field.name] = clean_iban
                if not ok:
                    row_issues.append({"code": code or "INVALID_IBAN_MOD97", "field": field.name, "message": msg or ""})
                    anomaly_counts[code or "INVALID_IBAN_MOD97"] = anomaly_counts.get(code or "INVALID_IBAN_MOD97", 0) + 1
                    status = "error"
                elif code == "AUTO_FIXED_IBAN":
                    row_has_fix = True
                    status = "fixed"
                else:
                    status = "unchanged"
                cells.append({
                    "field": field.name,
                    "source_column": src_col,
                    "raw": raw_val,
                    "clean": clean_iban,
                    "status": status,
                    "issue_code": code,
                    "message": msg,
                })

            elif field.data_type == "email":
                ok, clean_email, code, msg = normalize_email(raw_val)
                normalized[field.name] = clean_email
                if not ok:
                    row_issues.append({"code": code or "MALFORMED_EMAIL", "field": field.name, "message": msg or ""})
                    anomaly_counts[code or "MALFORMED_EMAIL"] = anomaly_counts.get(code or "MALFORMED_EMAIL", 0) + 1
                    status = "error"
                elif code == "AUTO_FIXED_EMAIL":
                    row_has_fix = True
                    status = "fixed"
                else:
                    status = "unchanged"
                cells.append({
                    "field": field.name,
                    "source_column": src_col,
                    "raw": raw_val,
                    "clean": clean_email,
                    "status": status,
                    "issue_code": code,
                    "message": msg,
                })

            elif field.data_type == "phone":
                ok, clean_phone, code, msg = normalize_phone(raw_val)
                normalized[field.name] = clean_phone
                if not ok:
                    row_issues.append({"code": code or "INVALID_PHONE", "field": field.name, "message": msg or ""})
                    anomaly_counts[code or "INVALID_PHONE"] = anomaly_counts.get(code or "INVALID_PHONE", 0) + 1
                    status = "warning"
                elif code == "AUTO_FIXED_PHONE":
                    row_has_fix = True
                    status = "fixed"
                else:
                    status = "unchanged"
                cells.append({
                    "field": field.name,
                    "source_column": src_col,
                    "raw": raw_val,
                    "clean": clean_phone,
                    "status": status,
                    "issue_code": code,
                    "message": msg,
                })

            elif field.data_type == "country":
                _, clean_country, code, msg = normalize_country(raw_val)
                normalized[field.name] = clean_country
                if code == "AUTO_FIXED_COUNTRY":
                    row_has_fix = True
                    status = "fixed"
                else:
                    status = "unchanged"
                cells.append({
                    "field": field.name,
                    "source_column": src_col,
                    "raw": raw_val,
                    "clean": clean_country,
                    "status": status,
                    "issue_code": code,
                    "message": msg,
                })

            else:
                clean_str = re.sub(r"\s+", " ", trimmed)
                changed = clean_str != raw_val
                normalized[field.name] = clean_str
                if changed:
                    row_has_fix = True
                cells.append({
                    "field": field.name,
                    "source_column": src_col,
                    "raw": raw_val,
                    "clean": clean_str,
                    "status": "fixed" if changed else "unchanged",
                    "issue_code": None,
                    "message": "Trimmed excess whitespace." if changed else None,
                })

        record_key = _compute_record_key(schema, normalized, row_index)

        # Do not let rows already slated for quarantine poison duplicate detection for healthy rows.
        pre_quarantine = any(
            effective_policies.get(issue["code"], "quarantine") == "quarantine"
            for issue in row_issues
        )

        # Duplicate detection (exact primary key hash + near-duplicate name/amount/date).
        pk_present = bool(str(normalized.get(schema.primary_key, "")).strip())
        if not pre_quarantine:
            if pk_present and record_key in seen_exact_keys:
                dup_of = seen_exact_keys[record_key]
                msg = f"Exact duplicate of row #{dup_of + 1} (key '{record_key}')."
                row_issues.append({"code": "DUPLICATE_KEY", "field": schema.primary_key, "message": msg})
                anomaly_counts["DUPLICATE_KEY"] = anomaly_counts.get("DUPLICATE_KEY", 0) + 1
            else:
                if pk_present:
                    seen_exact_keys[record_key] = row_index

                # Check near-duplicate on name + amount_cents + date.
                name_val = str(
                    normalized.get("customer_name") or normalized.get("full_name") or ""
                ).lower().strip()
                cents_val = normalized.get("amount_cents")
                if cents_val is None:
                    cents_val = normalized.get("estimated_budget_cents")
                date_val = str(
                    normalized.get("invoice_date")
                    or normalized.get("order_date")
                    or normalized.get("signup_date")
                    or ""
                )
                if name_val and cents_val is not None:
                    is_near_dup = False
                    for prev_idx, prev_name, prev_cents, prev_date in seen_fingerprints:
                        if prev_cents == cents_val and (prev_date == date_val or not date_val or not prev_date):
                            ratio = SequenceMatcher(None, name_val, prev_name).ratio()
                            if ratio >= 0.86:
                                msg = (
                                    f"Near-duplicate of row #{prev_idx + 1} "
                                    f"({int(ratio * 100)}% name match + same amount)."
                                )
                                row_issues.append({"code": "NEAR_DUPLICATE", "field": "customer_name", "message": msg})
                                anomaly_counts["NEAR_DUPLICATE"] = anomaly_counts.get("NEAR_DUPLICATE", 0) + 1
                                is_near_dup = True
                                break
                    if not is_near_dup:
                        seen_fingerprints.append((row_index, name_val, cents_val, date_val))

        # Apply human-selected handling policies to decide row fate.
        should_quarantine = False
        should_skip_dup = False
        for issue in row_issues:
            action = effective_policies.get(issue["code"], "quarantine")
            if action == "quarantine":
                should_quarantine = True
            elif action == "skip_duplicate":
                should_skip_dup = True

        if should_quarantine:
            row_action = "quarantine"
        elif should_skip_dup:
            row_action = "skip_duplicate"
            duplicates_skipped_count += 1
        elif row_has_fix:
            row_action = "fixed"
            fixed_rows_count += 1
        else:
            row_action = "clean"

        rag_text = _build_rag_text(schema, normalized)
        row_record = {
            "row_index": row_index,
            "record_key": record_key,
            "action": row_action,
            "raw": raw_row,
            "normalized": normalized,
            "rag_text": rag_text,
            "cells": cells,
            "issues": row_issues,
        }
        audited_rows.append(row_record)

        if row_action == "quarantine":
            quarantine_rows.append(
                {
                    "row_index": row_index,
                    "raw_json": raw_row,
                    "attempted_json": normalized,
                    "issues": row_issues,
                }
            )
        elif row_action in ("clean", "fixed"):
            clean_records.append(
                {
                    "record_key": record_key,
                    "target_schema": schema.id,
                    "normalized_json": normalized,
                    "rag_text": rag_text,
                }
            )

    anomalies_summary = [
        {
            "code": code,
            "label": ISSUE_LABELS.get(code, code),
            "count": count,
            "policy": effective_policies.get(code, "quarantine"),
        }
        for code, count in sorted(anomaly_counts.items(), key=lambda item: (-item[1], item[0]))
    ]

    return {
        "rows": audited_rows,
        "clean_records": clean_records,
        "quarantine_rows": quarantine_rows,
        "anomalies": anomalies_summary,
        "policies": effective_policies,
        "date_locales": column_date_locales,
        "duplicate_targets": sorted(set(duplicate_targets)),
        "counts": {
            "total_rows": len(rows),
            "clean_rows": len(clean_records),
            "fixed_rows": fixed_rows_count,
            "quarantined_rows": len(quarantine_rows),
            "duplicates_skipped": duplicates_skipped_count,
        },
    }
