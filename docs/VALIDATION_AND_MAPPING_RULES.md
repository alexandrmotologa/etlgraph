# Validation and Mapping Rules

## Multilingual Column Mapping (`0..100%`)

Each source column is scored against every field in the selected target schema using three weighted signals:

1. **Header similarity (`0.45`):** Unicode normalization strips diacritics (for example `ă`, `â`, `î`, `ș`, `ț`, `ä`, `ö`, `ü`, `ß`), matches against EN/DE/RO/RU synonym sets, and combines token overlap with sequence similarity.
2. **Value pattern signature (`0.40`):** inspects non-empty cell values for email syntax, IBAN prefixes and checksums, ISO/EU/US date shapes, currency tokens, phone patterns, country codes, and invoice or order identifiers.
3. **Uniqueness and nullability fit (`0.15`):** prefers high-uniqueness, low-null columns for primary keys and required fields.

Any mapping below `0.85` confidence, or any duplicate target field assignment, triggers the mandatory human review gate.

When `ETLGRAPH_LLM_API_KEY` is configured, an optional OpenAI-compatible endpoint can break ties for headers scoring below the threshold. Strict Pydantic validation verifies the returned field names and confidence bounds. If the key is absent, times out, or returns invalid output, the engine falls back cleanly to the deterministic score.

## Exact Normalization Rules

### Dates (`YYYY-MM-DD`)

- ISO (`2026-12-21`) and dot-delimited European dates (`21.12.2026`) parse directly.
- Slash-delimited dates are resolved across the entire column:
  - If any value has a first token greater than `12`, the column locks to `DD/MM/YYYY`.
  - If any value has a second token greater than `12`, the column locks to `MM/DD/YYYY`.
  - If both conditions appear in one column, rows are flagged as `MIXED_DATE_LOCALE`.
  - If every slash value has both tokens `<= 12`, the column is flagged as `AMBIGUOUS_DATE_LOCALE` so the reviewer can explicitly choose `DMY` or `MDY`.
- Calendar validity is strictly verified (invalid dates like `2026-02-30` are rejected).

### Money (`amount_cents` + ISO `currency`)

- Parsed strictly with `decimal.Decimal` and rounded using `ROUND_HALF_UP` into integer cents. Floating-point arithmetic is never used for monetary values.
- Separator heuristics distinguish European (`1.250,50 EUR`), US (`$1,250.50`), space-grouped (`1 250,50 RON`), and plain decimal (`1250.5`) values, plus leading minus signs and accounting parentheses (`(120.00)`).
- Currency symbols map to ISO 4217 codes (`€ -> EUR`, `$ -> USD`, `£ -> GBP`, `lei -> RON`, `MDL`, `CHF`, `PLN`).

### IBAN (ISO 7064 Mod-97)

- Strips spaces and hyphens, uppercases, and checks ISO 13616 country length rules.
- Rotates the first four characters to the end, replaces letters (`A=10` through `Z=35`), and computes chunked integer modulo `97`. A valid IBAN always yields remainder `1`.
- Formatting-only issues (lowercase letters or extra spaces) with a valid checksum are marked `AUTO_FIXED_IBAN`. Invalid length or bad checksum is flagged `INVALID_IBAN_MOD97`.

### Email and Phone

- Emails are trimmed and lowercased. Valid formatting fixes are flagged `AUTO_FIXED_EMAIL`; invalid syntax is flagged `MALFORMED_EMAIL`.
- Phones strip decorative punctuation while keeping an optional leading `+`, checking for 7 to 15 digits.

### Duplicate Detection

- Exact duplicates match on normalized canonical primary key (or canonical email / invoice ID hash).
- Near-duplicates match on normalized customer name + `amount_cents` + normalized date, or high name similarity with the same amount and date.

## Export Safety

- **Clean CSV and Quarantine CSV:** values starting with `=`, `+`, `-`, `@`, `\t`, or `\r` (including after leading whitespace) are prefixed with a single quote (`'`) to prevent spreadsheet formula execution.
- **PostgreSQL Upsert SQL:** only allowlisted target column names matching `^[a-z][a-z0-9_]{0,48}$` are emitted. Values are properly escaped with explicit `INSERT ... ON CONFLICT (...) DO UPDATE SET ...`.
- **RAG-Ready JSONL:** one JSON object per committed clean row containing `id`, `record_key`, `text`, and `metadata` prepared for `pgvector` embedding pipelines.
