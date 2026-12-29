"""Multilingual EN/DE/RO/RU deterministic schema mapper with optional LLM tie-breaker."""

from __future__ import annotations

import logging
import re
import unicodedata
from difflib import SequenceMatcher
from typing import Any

import httpx
from pydantic import BaseModel, Field

from etlgraph.config import Settings
from etlgraph.schemas import TargetFieldSpec, TargetSchemaSpec

logger = logging.getLogger("etlgraph.mapper")

# Lightweight Cyrillic -> Latin transliteration to improve fuzzy matching against Latin headers.
CYRILLIC_MAP = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e", "ж": "zh",
    "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o",
    "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "h", "ц": "ts",
    "ч": "ch", "ш": "sh", "щ": "sch", "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu",
    "я": "ya",
}


class _LLMMappingSuggestion(BaseModel):
    source_column: str
    target_field: str | None = None
    confidence: float = Field(ge=0.0, le=1.0)
    reason: str = Field(default="", max_length=200)


class _LLMMappingResponse(BaseModel):
    suggestions: list[_LLMMappingSuggestion] = Field(default_factory=list)


def normalize_header(text: str) -> str:
    """Lowercase, strip diacritics, expand German eszett, and normalize separators."""
    s = text.strip().lower().replace("ß", "ss")
    decomposed = unicodedata.normalize("NFKD", s)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    cleaned = re.sub(r"[^a-z0-9\u0400-\u04ff]+", " ", stripped).strip()
    return cleaned


def _transliterate_cyrillic(text: str) -> str:
    return "".join(CYRILLIC_MAP.get(ch, ch) for ch in text)


def _header_similarity(raw_header: str, field: TargetFieldSpec) -> float:
    norm_h = normalize_header(raw_header)
    if not norm_h:
        return 0.0
    trans_h = _transliterate_cyrillic(norm_h)
    tokens_h = set(norm_h.split())

    candidates = [field.name.replace("_", " "), field.label, *field.synonyms]
    best = 0.0
    for cand in candidates:
        norm_c = normalize_header(cand)
        if not norm_c:
            continue
        if norm_h == norm_c:
            return 1.0
        trans_c = _transliterate_cyrillic(norm_c)
        if trans_h == trans_c:
            best = max(best, 0.98)
            continue

        # Token Jaccard similarity.
        tokens_c = set(norm_c.split())
        if tokens_h and tokens_c:
            inter = len(tokens_h & tokens_c)
            union = len(tokens_h | tokens_c)
            jaccard = inter / union
            if inter > 0 and norm_c in norm_h:
                best = max(best, min(0.95, 0.78 + 0.17 * jaccard))
            elif inter > 0 and norm_h in norm_c:
                best = max(best, min(0.9, 0.7 + 0.2 * jaccard))
            else:
                best = max(best, jaccard * 0.9)

        seq = SequenceMatcher(None, norm_h, norm_c).ratio()
        trans_seq = SequenceMatcher(None, trans_h, trans_c).ratio()
        best = max(best, seq, trans_seq * 0.95)

    return round(min(1.0, best), 4)


def _value_pattern_score(profile: dict[str, Any], field: TargetFieldSpec) -> float:
    signals: dict[str, float] = profile.get("value_signals", {})
    dtype = field.data_type

    if dtype == "email":
        return signals.get("email", 0.0)
    if dtype == "iban":
        return signals.get("iban", 0.0)
    if dtype == "date":
        return signals.get("date", 0.0)
    if dtype == "money":
        return signals.get("money", 0.0)
    if dtype == "phone":
        return signals.get("phone", 0.0)
    if dtype == "country":
        return signals.get("country", 0.0)
    if dtype == "id":
        return max(signals.get("id", 0.0), 0.75 if profile.get("unique_pct", 0.0) >= 90.0 else 0.0)

    # Free-text string field: reward columns that are NOT strongly typed as email/iban/date/money.
    typed_max = max(
        signals.get("email", 0.0),
        signals.get("iban", 0.0),
        signals.get("date", 0.0),
        signals.get("money", 0.0),
    )
    if typed_max >= 0.7:
        return 0.05
    if profile.get("non_empty_count", 0) == 0:
        return 0.1
    return 0.65


def _uniqueness_nullability_score(profile: dict[str, Any], field: TargetFieldSpec) -> float:
    unique_ratio = profile.get("unique_pct", 0.0) / 100.0
    non_null_ratio = max(0.0, 1.0 - profile.get("null_pct", 100.0) / 100.0)

    if field.primary_key:
        return round(0.65 * unique_ratio + 0.35 * non_null_ratio, 4)
    if field.required:
        return round(0.25 * min(1.0, unique_ratio + 0.25) + 0.75 * non_null_ratio, 4)
    return round(0.4 + 0.6 * non_null_ratio, 4)


def _score_pair(profile: dict[str, Any], field: TargetFieldSpec) -> dict[str, float]:
    h_score = _header_similarity(profile["column"], field)
    v_score = _value_pattern_score(profile, field)
    u_score = _uniqueness_nullability_score(profile, field)

    # Weighted 3-signal formula from architecture spec: 0.45 / 0.40 / 0.15.
    total = 0.45 * h_score + 0.40 * v_score + 0.15 * u_score

    # Strong penalty if column values strongly contradict a strict typed field.
    inferred = profile.get("inferred_type", "string")
    if field.data_type in ("email", "iban", "date", "money") and v_score < 0.2 and inferred != "string":
        total *= 0.45
    # Strong bonus when both header and value pattern clearly agree.
    if h_score >= 0.9 and (v_score >= 0.6 or field.data_type == "string"):
        total = max(total, 0.92 if field.data_type != "string" else 0.89)

    return {
        "total": round(min(1.0, max(0.0, total)), 4),
        "header_score": round(h_score, 4),
        "value_score": round(v_score, 4),
        "fit_score": round(u_score, 4),
    }


def _optional_llm_tiebreak(
    low_confidence_cols: list[dict[str, Any]],
    schema: TargetSchemaSpec,
    settings: Settings,
) -> dict[str, _LLMMappingSuggestion]:
    """Optional OpenAI-compatible semantic tie-breaker with strict validation and fallback."""
    if not settings.llm_enabled or not low_confidence_cols:
        return {}

    target_desc = [
        {"name": f.name, "label": f.label, "type": f.data_type, "required": f.required}
        for f in schema.fields
    ]
    source_desc = [
        {
            "column": c["column"],
            "inferred_type": c["inferred_type"],
            "samples": c["sample_values"][:3],
        }
        for c in low_confidence_cols
    ]

    valid_targets = {f.name for f in schema.fields}
    payload = {
        "model": settings.llm_model,
        "temperature": 0,
        "response_format": {"type": "json_object"},
        "messages": [
            {
                "role": "system",
                "content": (
                    "Map messy multilingual spreadsheet columns to the closest target schema field. "
                    "Respond strictly as JSON: {\"suggestions\": [{\"source_column\": \"...\", "
                    "\"target_field\": \"...\" or null, \"confidence\": 0.0-1.0, \"reason\": \"...\"}]}. "
                    "Use only target_field names provided."
                ),
            },
            {
                "role": "user",
                "content": f"Target fields: {target_desc}\nAmbiguous source columns: {source_desc}",
            },
        ],
    }
    headers = {"Authorization": f"Bearer {settings.llm_api_key}", "Content-Type": "application/json"}
    endpoint = f"{settings.llm_base_url}/chat/completions"

    for attempt in range(2):
        try:
            with httpx.Client(timeout=6.0) as client:
                resp = client.post(endpoint, json=payload, headers=headers)
                resp.raise_for_status()
                content = resp.json()["choices"][0]["message"]["content"]
            parsed = _LLMMappingResponse.model_validate_json(content)
            out: dict[str, _LLMMappingSuggestion] = {}
            for item in parsed.suggestions:
                if item.target_field is None or item.target_field in valid_targets:
                    out[item.source_column] = item
            return out
        except Exception as exc:  # noqa: BLE001
            logger.warning("llm_tiebreak_fallback attempt=%d error=%s", attempt + 1, type(exc).__name__)
    return {}


def propose_mappings(
    profiles: list[dict[str, Any]],
    schema: TargetSchemaSpec,
    settings: Settings,
    overrides: dict[str, str | None] | None = None,
) -> list[dict[str, Any]]:
    """Propose confidence-scored source-to-target mappings with duplicate/low-confidence flags."""
    valid_targets = {f.name for f in schema.fields}
    threshold = settings.confidence_threshold

    scored_matrix: list[tuple[float, str, str, dict[str, float]]] = []
    best_by_col: dict[str, tuple[str, dict[str, float]]] = {}
    profile_by_col = {p["column"]: p for p in profiles}

    for profile in profiles:
        col = profile["column"]
        col_scores: list[tuple[str, dict[str, float]]] = []
        for field in schema.fields:
            scores = _score_pair(profile, field)
            scored_matrix.append((scores["total"], col, field.name, scores))
            col_scores.append((field.name, scores))
        col_scores.sort(key=lambda item: item[1]["total"], reverse=True)
        if col_scores:
            best_by_col[col] = col_scores[0]

    # Greedy one-to-one assignment prioritizing highest scoring pairs first.
    assigned_col_to_target: dict[str, tuple[str | None, dict[str, float]]] = {}
    used_targets: set[str] = set()
    scored_matrix.sort(key=lambda item: item[0], reverse=True)

    for total, col, target, scores in scored_matrix:
        if col in assigned_col_to_target or target in used_targets:
            continue
        if total >= 0.42:
            assigned_col_to_target[col] = (target, scores)
            used_targets.add(target)

    # For any unassigned source column, keep its best candidate only if score >= 0.35.
    for profile in profiles:
        col = profile["column"]
        if col not in assigned_col_to_target:
            best = best_by_col.get(col)
            if best and best[1]["total"] >= 0.35:
                assigned_col_to_target[col] = (None, best[1])
            else:
                assigned_col_to_target[col] = (
                    None,
                    {"total": 0.0, "header_score": 0.0, "value_score": 0.0, "fit_score": 0.0},
                )

    # Optional LLM tie-breaker for low-confidence columns only.
    low_cols = [
        p
        for p in profiles
        if assigned_col_to_target[p["column"]][1]["total"] < threshold
    ]
    llm_suggestions = _optional_llm_tiebreak(low_cols, schema, settings)

    # Track target assignment collisions after overrides/LLM.
    results: list[dict[str, Any]] = []
    for profile in profiles:
        col = profile["column"]
        target, scores = assigned_col_to_target[col]
        source_method = "deterministic"
        reason = None

        if col in llm_suggestions:
            llm_s = llm_suggestions[col]
            if llm_s.target_field and llm_s.confidence > scores["total"]:
                target = llm_s.target_field
                scores = dict(scores)
                scores["total"] = round(min(0.95, llm_s.confidence), 4)
                source_method = "llm_tiebreak"
                reason = llm_s.reason

        is_override = False
        if overrides and col in overrides:
            ov_target = overrides[col]
            if ov_target is None or ov_target == "" or ov_target == "__ignore__":
                target = None
                is_override = True
                source_method = "human_override"
            elif ov_target in valid_targets:
                target = ov_target
                is_override = True
                source_method = "human_override"

        confidence = scores["total"]
        confidence_pct = round(confidence * 100)
        needs_review = (not is_override) and (target is None or confidence < threshold)

        results.append(
            {
                "source_column": col,
                "target_field": target,
                "confidence": confidence,
                "confidence_pct": confidence_pct,
                "signals": {
                    "header_similarity": scores["header_score"],
                    "value_pattern": scores["value_score"],
                    "uniqueness_fit": scores["fit_score"],
                },
                "inferred_type": profile.get("inferred_type", "string"),
                "null_pct": profile.get("null_pct", 0.0),
                "unique_pct": profile.get("unique_pct", 0.0),
                "sample_values": profile_by_col[col]["sample_values"][:3],
                "method": source_method,
                "needs_review": needs_review,
                "duplicate_target": False,
                "reason": reason,
            }
        )

    # Mark target collisions so the HITL gate pauses reliably.
    target_counts: dict[str, int] = {}
    for entry in results:
        t = entry["target_field"]
        if t:
            target_counts[t] = target_counts.get(t, 0) + 1
    for entry in results:
        t = entry["target_field"]
        if t and target_counts[t] > 1:
            entry["duplicate_target"] = True
            entry["needs_review"] = True

    return results
