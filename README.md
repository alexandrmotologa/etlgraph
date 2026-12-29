# etlgraph

Interactive tabular data-cleaning, multilingual schema-mapping, and human-in-the-loop PostgreSQL commit agent built with Python 3.12, FastAPI, LangGraph, and Next.js.

## Problem

Customer CSV, TSV, and JSON imports rarely match production database schemas. Teams repeatedly deal with inconsistent headers across languages (`E-Mail Adresse`, `Почта`, `email`), mixed date and currency notations (`21.12.2026` alongside `12/21/2026`, `"1.250,50 EUR"` alongside `"$1,250.50"`), invalid IBAN checksums, and duplicate rows. Blind auto-imports silently corrupt downstream SQL analytics and RAG indexes.

## Capabilities

- **Multilingual Schema Mapping (`EN` / `DE` / `RO` / `RU`):** scores source columns against allowlisted target schemas (`invoices`, `crm_contacts`, `ecommerce_orders`, or validated custom JSON schemas) using header similarity (`0.45`), value pattern signatures (`0.40`), and uniqueness/nullability fit (`0.15`).
- **Deterministic Normalization and Validators:**
  - ISO `YYYY-MM-DD` date parsing with column-wide `DMY`/`MDY` locale locking and ambiguity flagging.
  - Exact integer-cent money parsing (`amount_cents` + ISO `currency`) via `decimal.Decimal`.
  - ISO 7064 Mod-97 IBAN checksum validation with country-length checks.
  - Email and phone hygiene plus exact and near-duplicate detection.
- **LangGraph `interrupt()` Human Review Gate:** pauses automatically whenever any column confidence is below `85%`, two source columns collide on one target field, or rows contain anomalies. Reviewers override mappings, choose date locale rules, pick per-category handling policies (`auto_fix`, `quarantine`, `skip_duplicate`, `keep_flagged`), and inspect live before/after cell diffs before committing.
- **Safe Exports:** downloads formula-injection-safe CSV, parameterized PostgreSQL `INSERT ... ON CONFLICT` SQL, `pgvector`-ready JSONL (`rag_text` + metadata), and quarantine error reports.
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
- `ETLGRAPH_RATE_LIMIT_PER_MIN`: request cap per minute on upload and commit endpoints.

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
