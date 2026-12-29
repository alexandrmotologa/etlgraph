# Documentation Index

- [ARCHITECTURE.md](ARCHITECTURE.md): System boundaries, LangGraph pipeline state machine, storage parity, and serverless recovery.
- [VALIDATION_AND_MAPPING_RULES.md](VALIDATION_AND_MAPPING_RULES.md): Multilingual column scoring, date locale locking, integer-cent money parsing, ISO 7064 Mod-97 IBAN checks, duplicate detection, and export safety rules.
- [supabase_schema.sql](supabase_schema.sql): Idempotent PostgreSQL schema for isolated `etlgraph_*` tables, indexes, RLS, and rate-limit RPC.
