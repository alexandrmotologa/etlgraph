# Documentation Index

- [ARCHITECTURE.md](ARCHITECTURE.md): System boundaries, LangGraph pipeline state machine, serverless interrupt recovery, and PostgreSQL/SQLite storage parity.
- [VALIDATION_AND_MAPPING_RULES.md](VALIDATION_AND_MAPPING_RULES.md): Multilingual column scoring, date locale locking, integer-cent money parsing, ISO 7064 Mod-97 IBAN checks, duplicate detection, and export safety rules.
- [supabase_schema.sql](supabase_schema.sql): Idempotent PostgreSQL schema for isolated `etlgraph_*` tables, indexes, workspace-scoped RLS policies, and `SECURITY INVOKER` RPCs (`etlgraph_current_workspace`, `etlgraph_consume_rate_limit`, `etlgraph_commit_batch`).
- `images/`: Brand logo (`logo.svg`, `logo.png`), live UI screenshots, and animated walkthrough (`etlgraph_demo.gif`).
