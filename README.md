<p align="center">
  <img src="docs/images/logo.png?raw=true" alt="etlgraph Logo" width="130" style="border-radius: 24px;" />
</p>

<h1 align="center">etlgraph</h1>

<p align="center">
  <a href="https://etlgraph.vercel.app"><img src="https://img.shields.io/badge/Demo-Live-0f766e?style=flat-square" alt="Live Demo" /></a>
  <a href="https://github.com/alexandrmotologa/etlgraph/actions"><img src="https://img.shields.io/github/actions/workflow/status/alexandrmotologa/etlgraph/ci.yml?branch=main&style=flat-square&label=CI" alt="CI Status" /></a>
  <a href="https://www.python.org"><img src="https://img.shields.io/badge/Python-3.12-3776ab?style=flat-square&logo=python&logoColor=white" alt="Python 3.12" /></a>
  <a href="https://fastapi.tiangolo.com"><img src="https://img.shields.io/badge/FastAPI-REST_%2B_SSE-009688?style=flat-square&logo=fastapi&logoColor=white" alt="FastAPI" /></a>
  <a href="https://nextjs.org"><img src="https://img.shields.io/badge/Next.js-15-0f172a?style=flat-square&logo=next.js" alt="Next.js 15" /></a>
  <a href="https://www.postgresql.org"><img src="https://img.shields.io/badge/PostgreSQL-RLS_%2B_pgvector_JSONL-336791?style=flat-square&logo=postgresql&logoColor=white" alt="PostgreSQL" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-slate?style=flat-square" alt="MIT License" /></a>
</p>

<p align="center">
  Interactive tabular data-cleaning, multilingual schema-mapping, ISO 7064 Mod-97 IBAN validation, and human-in-the-loop PostgreSQL commit agent built with Python 3.12, FastAPI, LangGraph, and Next.js 15.
</p>

<p align="center">
  <a href="https://etlgraph.vercel.app"><strong>Open Live Studio</strong></a>
</p>

---

<p align="center">
  <img src="docs/images/etlgraph_demo.gif" alt="etlgraph live pipeline walkthrough" width="920" />
</p>

## Problem

Customer CSV, TSV, and JSON imports rarely match production database schemas. Teams repeatedly deal with inconsistent headers across languages (`E-Mail Adresse`, `Почта`, `email`), mixed date and currency notations (`21.12.2026` alongside `12/21/2026`, `"1.250,50 EUR"` alongside `"$1,250.50"`), invalid IBAN checksums, and duplicate rows. Blind auto-imports silently corrupt downstream SQL analytics and RAG indexes.

*Mascot note:* `etlgraph` uses an origami raccoon because raccoons wash and inspect every item before keeping it, reflecting how the pipeline scrubs, validates, and gates rows before committing to PostgreSQL.

## Visual Tour

<p align="center">
  <img src="docs/images/etlgraph_studio.png" alt="LangGraph Pipeline Bar and Multilingual Column Mapping Matrix" width="880" />
  <br />
  <em>LangGraph SSE pipeline paused at the human gate with multilingual confidence scoring (EN/DE/RO/RU) and cryptic header flagging on <code>Col_7</code> (56%).</em>
</p>

<br />

<p align="center">
  <img src="docs/images/etlgraph_hitl_gate.png" alt="Human Mapping Gate and Before/After Row Diff Preview" width="880" />
  <br />
  <em>Human Mapping &amp; Policy Gate with per-category handling rules, slash-date locale override, and inline before/after normalization diffs.</em>
</p>

<br />

<p align="center">
  <img src="docs/images/etlgraph_committed.png" alt="Committed batch export bar" width="880" />
  <br />
  <em>Atomic batch commit confirmation with one-click exports for formula-safe CSV, PostgreSQL <code>INSERT ... ON CONFLICT</code> SQL, RAG JSONL, and quarantine error reports.</em>
</p>

<br />

<p align="center">
  <img src="docs/images/etlgraph_quarantine.png" alt="Quarantined rows diagnostics" width="880" />
  <br />
  <em>Quarantine diagnostics preserving raw source payloads, attempted parses, and exact issue codes (<code>INVALID_IBAN_MOD97</code>, <code>MALFORMED_EMAIL</code>, <code>INVALID_DATE</code>).</em>
</p>

<br />

<p align="center">
  <img src="docs/images/etlgraph_records.png" alt="Committed clean ledger and RAG text" width="880" />
  <br />
  <em>Committed clean ledger backed by PostgreSQL with generated <code>rag_text</code> snippets for <code>pgvector</code> and expandable normalized JSON payloads (integer cents).</em>
</p>

<br />

<p align="center">
  <img src="docs/images/etlgraph_mobile.png" alt="Mobile responsive view at 375x812" width="320" />
  <br />
  <em>Responsive mobile view (375px) showing live PostgreSQL storage status, zero horizontal page overflow, and accessible navigation.</em>
</p>

## Capabilities

- **Multilingual Schema Mapping (`EN` / `DE` / `RO` / `RU`):** scores source columns against allowlisted target schemas (`invoices`, `crm_contacts`, `ecommerce_orders`, or validated custom JSON schemas) using header similarity (`0.45`), value pattern signatures (`0.40`), and uniqueness/nullability fit (`0.15`).
- **Deterministic Normalization and Validators:**
  - ISO `YYYY-MM-DD` date parsing with column-wide `DMY`/`MDY` locale locking and ambiguity flagging.
  - Exact integer-cent money parsing (`amount_cents` + ISO `currency`) via `decimal.Decimal` (never floating-point math).
  - ISO 7064 Mod-97 IBAN checksum validation with ISO 13616 country-length checks.
  - Email and phone hygiene plus exact and near-duplicate detection (quarantined rows do not poison duplicate checks for valid rows).
- **LangGraph `interrupt()` Human Review Gate:** pauses automatically whenever any column confidence is below `85%`, two source columns collide on one target field, or rows contain anomalies. Reviewers override mappings, choose date locale rules, pick per-category handling policies (`auto_fix`, `quarantine`, `skip_duplicate`, `keep_flagged`), and inspect live before/after cell diffs before committing.
- **Safe Exports and Commit Guards:** downloads formula-injection-safe CSV, parameterized PostgreSQL `INSERT ... ON CONFLICT` SQL (emitting `NULL` with an inline comment for invalid flagged dates), `pgvector`-ready JSONL (`rag_text` + metadata), and quarantine error reports. Rejects duplicate target assignments (`400`) and duplicate re-commits (`409`).
- **Workspace-Scoped PostgreSQL Security:** uses `SUPABASE_ANON_KEY` with strict `x-workspace-id` Row Level Security policies and exclusively `SECURITY INVOKER` RPCs (`etlgraph_consume_rate_limit`, `etlgraph_commit_batch`, `etlgraph_current_workspace`), falling back to local SQLite WAL when database variables are unset.
- **Zero-Key Determinism:** all profiling, mapping, validation, diffing, and commits run locally without an LLM key. Setting `ETLGRAPH_LLM_API_KEY` enables an optional OpenAI-compatible semantic tie-breaker with strict Pydantic validation and automatic fallback.

## Ecosystem Positioning

| Companion Project | Primary Responsibility | Boundary vs `etlgraph` |
| --- | --- | --- |
| [ingestq](https://github.com/alexandrmotologa/ingestq) | Async `SKIP LOCKED` queue for unstructured PDF/Markdown RAG documents and DLQ | Unstructured document queue; no tabular mapping or row-diff review gate |
| [tablerip](https://github.com/alexandrmotologa/tablerip) | Pure Go geometric table extractor from PDFs into Parquet | Extracts tables from PDF layout coordinates; no interactive CSV/JSON cleaning |
| [gridpipe](https://github.com/alexandrmotologa/gridpipe) | Go spreadsheet normalization, cross-tab reconciliation, and OpenXML formula synthesis | Generates Excel formulas and reconciles sheets; no LangGraph HITL commit gate or `pgvector` JSONL export |
| [schemaguard](https://github.com/alexandrmotologa/schemaguard) | Database DDL migration drift auditor and rollback generator | Audits `ALTER TABLE` schema drift; unrelated to client file imports |
| [sqlrag](https://github.com/alexandrmotologa/sqlrag) | Dual-plane read-only SQL and `pgvector` query router | Queries clean tables after ingestion |
| [vectorsync](https://github.com/alexandrmotologa/vectorsync) | Incremental CDC delta synchronization into vector indices | Syncs structured DB tables; no interactive column mapper or IBAN/money validation |
| `etlgraph` | Interactive LangGraph tabular cleaning, multilingual mapping, `interrupt()` diff gate, and atomic Postgres/RAG-ready upsert | Dedicated human-gated tabular ETL studio |

## Local Setup

### Backend (Python 3.12 + FastAPI + LangGraph)

```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# Linux / macOS: source .venv/bin/activate
pip install -r requirements.txt
pip install -e ".[dev]"
uvicorn etlgraph.server:app --reload --port 8000
```

### Frontend (Next.js 15 + React 19)

```bash
npm install
npm run dev
```

Open `http://localhost:3000`. Without Supabase variables configured, the backend automatically persists batches, clean records, quarantine rows, and rate limits in local SQLite WAL mode.

### Environment Variables

Copy `.env.example` to `.env` and fill only the variables you need:

- `SUPABASE_URL` and `SUPABASE_ANON_KEY`: enable Supabase Postgres persistence using `docs/supabase_schema.sql` (strict workspace-scoped RLS and `SECURITY INVOKER` RPCs).
- `ETLGRAPH_SQLITE_PATH`: local SQLite WAL database path when Supabase is unset.
- `ETLGRAPH_LLM_API_KEY`, `ETLGRAPH_LLM_BASE_URL`, `ETLGRAPH_LLM_MODEL`: optional LLM tie-breaker for ambiguous column headers.
- `ETLGRAPH_CORS_ORIGINS`: comma-separated allowed browser origins.
- `ETLGRAPH_RATE_LIMIT_PER_MIN`: request cap per minute on analyze, upload, preview, and commit endpoints.

### Rollback and Data Cleanup

- Delete any test batch and its cascaded clean/quarantine rows through the API: `DELETE /api/batches/{batch_id}` (with matching `X-Workspace-Id` header).
- All SQL DDL in `docs/supabase_schema.sql` is idempotent and isolated to the `etlgraph_*` prefix. To revert a web deployment, promote the previous `READY` deployment in Vercel or revert the commit on `main`.

## Verification

```bash
# Backend lint and tests
ruff check etlgraph api tests
pytest

# Frontend typecheck, lint, and production build
npx tsc --noEmit
npm run lint
npm run build
```

## Documentation

- [docs/INDEX.md](docs/INDEX.md)
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- [docs/VALIDATION_AND_MAPPING_RULES.md](docs/VALIDATION_AND_MAPPING_RULES.md)
- [docs/supabase_schema.sql](docs/supabase_schema.sql)

## License

MIT. See [LICENSE](LICENSE).
