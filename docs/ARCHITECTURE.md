# Architecture

`etlgraph` separates its interactive browser UI from its deterministic Python data-cleaning engine.

## Runtime Components

1. **Next.js App Router Studio (`src/`)**
   - `/` runs file upload or sample dataset selection, displays the 5-node pipeline bar over Server-Sent Events (SSE), exposes the interactive source-to-target column mapper, lets reviewers inspect cell-level diffs, and triggers atomic commit and export downloads.
   - `/quarantine` lists rejected rows with issue codes, raw values, attempted parses, and error-report CSV export.
   - `/records` lists committed clean rows, generated `rag_text` snippets for `pgvector`, and batch export links.

2. **FastAPI + LangGraph Engine (`etlgraph/`, `api/index.py`)**
   - `profile_schema`: decoding fallback (`utf-8-sig`, `utf-8`, `cp1251`, `latin-1`), delimiter detection, upload bounds, column stats, and value signatures.
   - `propose_mapping`: deterministic EN/DE/RO/RU header similarity (`0.45`), value pattern signature (`0.40`), and uniqueness/nullability fit (`0.15`), with optional LLM tie-breaking.
   - `normalize_and_audit`: ISO date normalization, integer-cent currency conversion via `Decimal`, ISO 7064 Mod-97 IBAN validation, email/phone hygiene, and exact plus near-duplicate detection.
   - `hitl_gate`: pauses execution via LangGraph `interrupt()` whenever any column confidence is below `0.85`, two source columns map to the same target, or any anomaly requires policy review.
   - `atomic_pg_commit`: applies human mapping overrides and per-category handling policies (`auto_fix`, `quarantine`, `skip_duplicate`, `keep_flagged`), writes clean records and quarantine rows, and persists batch summary statistics.

## Serverless Interrupt Recovery

In local long-running mode, LangGraph keeps checkpoints inside `MemorySaver`. In stateless serverless deployments, a follow-up `/api/batches/{batch_id}/commit` call may land on a fresh instance. To guarantee durable review-and-commit behavior without mocks, `etlgraph_batches` stores the bounded raw payload (`raw_payload_json`, capped at 500 rows and 30 columns) and proposed mapping (`mapping_json`). On resume, if the in-memory checkpoint is absent, the engine replays the deterministic graph up to `interrupt()` and resumes with `Command(resume=decision)`.

## Storage Parity

- **Supabase Postgres (isolated `etlgraph_*` tables):** used when `SUPABASE_URL` and `SUPABASE_ANON_KEY` are configured. Row Level Security is enabled on every table with strict `x-workspace-id` header isolation (`public.etlgraph_current_workspace()`), zero `SECURITY DEFINER` functions, and least-privilege DML/RPC grants scoped to `etlgraph_*` (`etlgraph_consume_rate_limit`, `etlgraph_commit_batch`, both `SECURITY INVOKER`).
- **SQLite WAL fallback:** used automatically for local development and offline testing when Supabase credentials are unset. Uses identical logical keys (`UNIQUE (workspace_id, record_key)`), foreign keys, indexes, and fixed-window rate limiting.
