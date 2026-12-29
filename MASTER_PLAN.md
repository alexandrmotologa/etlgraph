# `etlgraph`: Architecture, Engineering and Vercel Deployment Master Plan

> Visual Tabular Data Cleaning, Schema-Mapping, Anomaly Detection, and Human-in-the-Loop PostgreSQL Commit Agent built with Python 3.12, FastAPI, LangGraph, PostgreSQL (`pgvector`-ready export), and Next.js.
> Target Positioning: Applied AI Engineer, Data Automation Architect, Full-Stack Python + Next.js Developer.
> Ecosystem Synergy: Solves the **messy client CSV/JSON/Excel onboarding step** before SQL analytics or RAG indexing, maintaining `0%` overlap with PDF queues, DDL migration tools, or geometric PDF table extractors.

---

## 1. Executive Summary and Strategic Positioning

### 1.1 Real-World Business Problem
Before any SaaS startup or AI team can query customer data in SQL or embed records into `pgvector`, they receive chaotic spreadsheets and exports from clients:
1. **Inconsistent Multilingual Column Headers:** Client A sends `E-Mail Adresse`, Client B sends `Cust_Mail`, Client C sends `contact_email`. Writing manual one-off import scripts for every customer wastes engineering hours.
2. **Mixed Locales, Dates & Currency Formats:** One column mixes `21.12.2026`, `12/21/2026`, and `2026-12-21`, or `"1.250,50 EUR"` alongside `"$1250.50"`, breaking naive SQL inserts and corrupting revenue math.
3. **Silent Duplicates & Invalid Entities:** Duplicate rows, missing primary keys, malformed emails, and invalid IBAN checksums pollute production tables unless caught before commit.
4. **Unsafe Blind Auto-Imports:** Letting an LLM auto-map ambiguous columns (e.g., `Created` vs `Paid_At`) and write straight into Postgres causes silent data corruption without a human review diff gate.

### 1.2 Ecosystem Positioning Across Related Public Repositories (`0% Overlap`)

| Companion Project | Primary Responsibility | Clear Boundary vs `etlgraph` |
| --- | --- | --- |
| [ingestq](https://github.com/alexandrmotologa/ingestq) | Durable `SKIP LOCKED` async queue for unstructured PDF/MD RAG documents + DLQ | Unstructured document ingestion queue; does not map messy tabular CSV/JSON schemas or normalize dates/currencies/IBANs |
| [tablerip](https://github.com/alexandrmotologa/tablerip) | Pure Go geometric table extractor from PDFs into Parquet | Extracts tables out of PDF coordinates; does not perform interactive column mapping, entity validation, or LangGraph HITL tabular cleaning |
| [schemaguard](https://github.com/alexandrmotologa/schemaguard) | Database DDL migration drift & lock-safety auditor | Audits SQL `ALTER TABLE` schema migrations; unrelated to messy customer CSV/JSON imports |
| [sqlrag](https://github.com/alexandrmotologa/sqlrag) | Dual-plane read-only SQL + `pgvector` query router | Queries already-clean SQL tables; `etlgraph` cleans and prepares data *before* it reaches SQL/RAG |
| [vectorsync](https://github.com/alexandrmotologa/vectorsync) | Incremental SHA-256 CDC delta re-embedding pipeline | Syncs already-structured DB rows; no interactive schema-mapping or row-diff gate |
| `etlgraph` (this project) | **Interactive LangGraph Tabular Data Cleaning & Schema-Mapping Agent** turning messy multilingual CSV/JSON exports into validated target schemas with confidence-scored column mapping, anomaly/duplicate detection, `interrupt()` Human Mapping + Row-Diff Gate, and atomic PostgreSQL upsert (+ clean RAG-ready text export) | Dedicated human-gated tabular ETL agent |

### 1.3 Portfolio and GitHub Positioning
- **GitHub Metadata Coupling (13 Topics across 4 Dimensions):**
  - *Primary Domain*: `data-cleaning`, `schema-mapping`, `etl-automation`, `langgraph`
  - *Protocols / Formats*: `csv`, `json`, `postgresql`, `iban-validation`
  - *Engineering Patterns*: `human-in-the-loop`, `data-profiling`, `anomaly-detection`, `atomic-upsert`
  - *Stack / Category*: `python`, `fastapi`, `nextjs`
- **90-Second Demo Hook:** Upload or pick a chaotic EU client CSV (`E-Mail Adresse`, `Datum`, `Betrag`, `Kunde`, `IBAN` with mixed `21.12.2026` / `12/21/2026`, `"1.250,50 EUR"`, duplicate customer rows, and a broken IBAN checksum). Watch the **LangGraph ETL Pipeline** illuminate `profile_schema -> propose_mapping -> normalize_preview -> detect_anomalies`, **pause at `Human Mapping Gate`** showing confidence `%` lines between source and target columns + **Before/After Row Diffs**, adjust one ambiguous mapping or fix a row policy (`Quarantine Invalid IBAN`), click **Commit Clean Batch**, and inspect the clean PostgreSQL rows + downloadable clean CSV/SQL/RAG-ready JSONL.

---

## 2. System Architecture

```text
+-----------------------------------------------------------------------+
|     Next.js Clean Spreadsheet & Schema-Mapping Studio (src/app/)      |
|  Dropzone -> Column Mapping Lines -> Before/After Row Diff -> Commit  |
+-----------------------------------------------------------------------+
                                   |
                   REST + Server-Sent Events (/api/*)
                                   v
+-----------------------------------------------------------------------+
|        Python 3.12 FastAPI + LangGraph ETL Engine (etlgraph/)         |
|                                                                       |
|  [START] -> [profile_schema] (types, null %, unique %, sample values) |
|                  |                                                    |
|                  v                                                    |
|           [propose_mapping]  (multilingual EN/DE/RO/RU fuzzy+semantic)|
|                  |            assigns confidence 0..100% per column   |
|                  v                                                    |
|        [normalize_and_audit] (dates, EUR/USD cents, email, IBAN mod97,|
|                  |            exact + fuzzy duplicate detection)      |
|                  v                                                    |
|      [HITL interrupt() Gate] (pause if confidence < 85% OR anomalies) |
|                  | (human confirms mapping + row handling policy)     |
|                  v                                                    |
|         [atomic_pg_commit]   (upsert clean rows, quarantine invalid)  |
+-----------------------------------------------------------------------+
                                   |
                                   v
+-----------------------------------------------------------------------+
|   Supabase Postgres (etlgraph_* clean target & quarantine tables)     |
|   + SQLite WAL local fallback when offline                            |
+-----------------------------------------------------------------------+
```

---

## 3. Algorithmic, Normalization and Data Quality Specifications

### 3.1 Multilingual Target Schema Mapping (`0..100%` Confidence)
Maps messy source headers to canonical target schemas (e.g., `B2B Invoices & Customers`, `CRM Contacts`, `E-Commerce Orders`, or custom target JSON):
- Combines **3 deterministic signals** (plus optional LLM semantic tie-breaker when API key is configured):
  1. **Normalized Multilingual Header Similarity (`0.45`):** handles EN/DE/RO/RU synonyms (`e-mail adresse / email / posta / почта`, `betrag / amount / suma / сумма`, `datum / date / data / дата`).
  2. **Value Pattern Signature (`0.40`):** detects email regex, IBAN prefix, ISO/EU/US dates, currency symbols, UUID/order-ID formats directly from sample column values (catches badly named columns like `Col_4`!).
  3. **Uniqueness & Nullability Fit (`0.15`):** matches primary keys against high-uniqueness non-null columns.
- **Auto-Gate Rule:** Any column mapping with `confidence < 0.85` OR any duplicate target assignment triggers mandatory **`HITL Mapping Review`**.

### 3.2 Deterministic Normalization & Entity Validators (Exact Math!)
1. **Dates -> ISO `YYYY-MM-DD`:** Parses ISO (`2026-12-21`), EU (`21.12.2026`, `21/12/2026`), and US (`12/21/2026`) safely; resolves ambiguous `03/04/2026` using column-wide majority vote (if any row in the column has first token `> 12`, whole column locks to `DD/MM/YYYY`; otherwise flagged `AMBIGUOUS_DATE_LOCALE`).
2. **Money -> Integer Cents (`amount_cents`) + ISO Currency:** Parses `"1.250,50 EUR"`, `"$1,250.50"`, `"1250.5"` using separator position heuristics into exact integer cents (never floating-point money!).
3. **IBAN Validation (Real ISO 7064 Mod-97 Checksum):** Strips spaces, uppercases, checks country length rules, rotates first 4 chars to end, converts letters (`A=10..Z=35`), verifies `int(mod97) == 1`.
4. **Email & Phone Hygiene:** Trims, lowercases emails, flags malformed domains or missing `@`; strips invalid characters from phones while preserving leading `+`.
5. **Duplicate Detection:** Flags exact duplicates by `(canonical_email | invoice_id)` hash AND near-duplicates by normalized name + amount + date match.

### 3.3 Human-in-the-Loop Row Handling Policies
At the `interrupt()` gate, reviewers explicitly pick per anomaly category:
- `auto_fix` (apply deterministic normalization, e.g., trim + lowercase email, normalize date/currency)
- `quarantine` (move invalid rows such as bad IBAN checksums or unparseable dates into `etlgraph_quarantine` with exact error reason while committing healthy rows)
- `skip_duplicate` (keep first clean record, log skipped duplicates).

### 3.4 Storage Schema (`etlgraph_*` & SQLite Fallback)
- `etlgraph_batches` (`batch_id`, `workspace_id`, `filename`, `target_schema`, `status`, `total_rows`, `clean_rows`, `fixed_rows`, `quarantined_rows`, `duplicates_skipped`, `mapping_json jsonb`, `anomalies_json jsonb`, `created_at`)
- `etlgraph_clean_records` (`id`, `batch_id`, `workspace_id`, `record_key`, `normalized_json jsonb`, `rag_text`, `updated_at`, `UNIQUE (workspace_id, record_key)`)
- `etlgraph_quarantine` (`id`, `batch_id`, `workspace_id`, `row_index`, `raw_json jsonb`, `issues jsonb`, `created_at`)
- `etlgraph_rate_limits` + RPC `etlgraph_consume_rate_limit`

### 3.5 Edge Cases & Security Guardrails
1. **Upload Bounds & Safe Parsing:** Accepts `.csv`, `.tsv`, `.json` (max `1 MB`, max `500` rows per batch, max `30` columns). Handles UTF-8 BOM, UTF-8, and `latin-1` / `cp1251` fallback cleanly for European/Cyrillic exports.
2. **CSV Formula Injection Neutralization:** Outbound clean CSV export prefixes values starting with `=`, `+`, `-`, `@`, `\t`, or `\r` with a single quote so Excel never executes injected formulas.
3. **No Arbitrary Code Execution / SQL Injection:** All target table inserts use strictly parameterized JSONB / column mappings from allowlisted target schemas.
4. **XSS Safety:** All raw messy cell values render strictly as plain React text nodes (no `dangerouslySetInnerHTML`).
5. **Deterministic Parity:** Full mapping, validation, Mod-97 checksum, before/after diff, and atomic upsert work 100% deterministically with zero external LLM cost; optional API key adds semantic tie-breaking on cryptic headers.

---

## 4. Core Workflows and UI Routes

1. **`/` (Visual ETL Pipeline & Human Mapping Gate):**
   - Upload messy CSV/JSON or pick 1 of 3 realistic European demo files (`German Invoices (DE/EUR)`, `Moldova/Romania CRM Leads (RO/RU/EN)`, `Broken E-Commerce Orders`).
   - Animated **LangGraph 5-Node Pipeline Bar** (`profile -> map -> audit -> HITL gate -> commit`) streaming over SSE.
   - Interactive **Source -> Target Column Mapper** showing confidence `%` pills (emerald `>= 85%`, amber `< 85%`), dropdown overrides, and live **Before/After Row Diff Preview** highlighting exact cells fixed, quarantined, or deduplicated.
   - One-click **Approve & Commit Clean Batch** -> real upsert to Postgres + downloadable **Clean CSV**, **PostgreSQL `INSERT ... ON CONFLICT` SQL**, and **RAG-ready JSONL**.
2. **`/quarantine` (Quarantined Rows & Anomaly Diagnostics):**
   - Inspect every rejected row with exact violation badges (`INVALID_IBAN_MOD97`, `AMBIGUOUS_DATE_LOCALE`, `MALFORMED_EMAIL`, `DUPLICATE_KEY`), view raw vs attempted parse, and export error report CSV for sending back to the client.
3. **`/records` (Committed Clean Ledger & Target Schemas):**
   - Browse committed clean records stored in Postgres/SQLite, inspect generated `rag_text` snippets ready for `pgvector`, and download full batch exports.

---

## 5. UX, Visual Design Identity and Technical Stack

### 5.1 Distinct Visual Identity (Crisp Scandinavian Data-Grid Light UI)
- **Genre & Palette:** *Modern Clean Spreadsheet Studio* on Alabaster Mist (`#F8FAFC`), Pure Grid White (`#FFFFFF`), Crisp Cell Hairline (`#E2E8F0`), Deep Slate Ink (`#0F172A`), Muted Steel (`#64748B`), Mapping Teal (`#0D9488`), Auto-Fixed Emerald (`#059669`), Review Amber (`#D97706`), Quarantine Coral (`#E11D48`).
- **Typography:** `Inter` for dense clean grids and controls, `Plus Jakarta Sans` for section titles, `JetBrains Mono` (`tabular-nums`) for integer-cent amounts, ISO dates, confidence `%`, and IBAN checksum logs.
- **Anti-Slop Floor:** Zero gradients, zero cluttered badges, `white-space: nowrap; flex-shrink: 0` on all buttons/tabs/pills, clean sticky table headers, WCAG 2.1 AA contrast.
- **Distinct Home (`/`) Layout:** **Interactive Column Mapping Matrix above a Color-Coded Before/After Diff Data Grid**.

### 5.2 Stack & Vercel Deployment
- **Frontend:** Next.js 15+ (App Router), React 19, TypeScript, Tailwind CSS (`src/`).
- **Backend:** Python 3.12 FastAPI + LangGraph + Pydantic v2 + stdlib `csv`/`decimal` + Supabase Postgres + SQLite WAL fallback (`etlgraph/`, `api/index.py`).
- **Vercel Hybrid Routing:** `vercel.json` + `next.config.ts` dev rewrite.

---

## 6. Directory Structure

```text
etlgraph/
├── api/
│   └── index.py                             # Vercel Python FastAPI ASGI entrypoint
├── etlgraph/
│   ├── __init__.py
│   ├── config.py                            # Upload bounds, confidence thresholds, env vars
│   ├── schemas.py                           # Allowlisted target schemas (Invoices, CRM, Orders)
│   ├── profiler.py                          # Encoding fallback, column types, nulls, uniqueness
│   ├── mapper.py                            # Multilingual EN/DE/RO/RU header + value-pattern matcher
│   ├── validators.py                        # Date locale, integer-cent currency, email, IBAN Mod-97, dupes
│   ├── graph.py                             # LangGraph StateGraph + interrupt() mapping gate + commit
│   ├── exporters.py                         # Formula-safe CSV, Postgres upsert SQL, RAG-ready JSONL
│   ├── storage.py                           # Supabase Postgres + SQLite WAL persistence
│   ├── seed.py                              # Messy DE/RO/RU/EN realistic sample datasets
│   └── server.py                            # FastAPI REST + SSE routes
├── src/
│   ├── app/                                 # /, /quarantine, /records + globals.css + layout.tsx
│   ├── components/                          # PipelineBar, ColumnMapper, RowDiffGrid, ExportMenu, NavBar
│   └── lib/                                 # Typed API + SSE client, client download helpers
├── docs/
│   ├── ARCHITECTURE.md
│   ├── VALIDATION_AND_MAPPING_RULES.md
│   ├── supabase_schema.sql
│   └── images/
├── tests/                                   # pytest suite (IBAN Mod-97, dates, currency, CSV injection, graph, API)
├── pyproject.toml
├── requirements.txt
├── package.json
├── next.config.ts
├── vercel.json
├── .env.example
├── LICENSE
├── README.md
└── MASTER_PLAN.md
```

---

## 7. Implementation and Verification Roadmap

1. **Phase 1: Ecosystem Audit, Docs & Public GitHub Repo**
   - Document `0%` overlap, create public GitHub repo (`About` + 12-14 topics), add `LICENSE`, `.env.example`, `docs/`, and initial `README.md`.
2. **Phase 2: Supabase Schema & SQLite WAL Parity**
   - Author `docs/supabase_schema.sql` (`etlgraph_*` tables, RLS, unique upsert keys, rate-limit RPC) + SQLite parity.
3. **Phase 3: Python Cleaning & LangGraph Engine (`etlgraph/`, `api/`, `tests/`)**
   - Implement multilingual profiler, schema mapper, Mod-97/date/currency/email/duplicate validators, formula-safe exporters, LangGraph `interrupt()` commit gate, and full `pytest` + `ruff` suite.
4. **Phase 4: Next.js Data-Grid Studio UI (`src/`)**
   - Build `/`, `/quarantine`, `/records` with interactive mapping overrides, before/after row diff grid, clean commits, and CSV/SQL/JSONL exports.
5. **Phase 5: Automated QA, Vercel Live Deployment & Responsive/A11y Audit**
   - Verify `pytest`, `ruff`, `tsc --noEmit`, `eslint .`, `next build`, deploy to Vercel, test live messy file upload -> HITL gate -> commit -> export flow, and run 6-viewport Playwright + accessibility checks.
6. **Phase 6 (Deferred to Final Stage): Branding, Screenshots & Demo GIF**
   - Logo, live screenshots, and `docs/images/etlgraph_demo.gif` deferred until the final stage.
