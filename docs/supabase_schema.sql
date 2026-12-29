-- Idempotent PostgreSQL schema for etlgraph (isolated etlgraph_* tables).
-- Enable pgcrypto if gen_random_uuid() is not already available.
CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- 1. Batches: tracks uploaded datasets, mapping proposals, interrupt state, and counts.
CREATE TABLE IF NOT EXISTS public.etlgraph_batches (
    batch_id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL DEFAULT 'demo',
    filename TEXT NOT NULL,
    source_format TEXT NOT NULL DEFAULT 'csv',
    target_schema TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'awaiting_review'
        CHECK (status IN ('processing', 'awaiting_review', 'committed', 'failed')),
    total_rows INTEGER NOT NULL DEFAULT 0 CHECK (total_rows >= 0),
    clean_rows INTEGER NOT NULL DEFAULT 0 CHECK (clean_rows >= 0),
    fixed_rows INTEGER NOT NULL DEFAULT 0 CHECK (fixed_rows >= 0),
    quarantined_rows INTEGER NOT NULL DEFAULT 0 CHECK (quarantined_rows >= 0),
    duplicates_skipped INTEGER NOT NULL DEFAULT 0 CHECK (duplicates_skipped >= 0),
    encoding_used TEXT NOT NULL DEFAULT 'utf-8',
    delimiter_used TEXT NOT NULL DEFAULT ',',
    date_locale TEXT NOT NULL DEFAULT 'auto',
    mapping_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    anomalies_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    policy_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    summary_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    custom_schema_json JSONB,
    raw_payload_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    committed_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_etlgraph_batches_workspace_created
    ON public.etlgraph_batches (workspace_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_etlgraph_batches_status
    ON public.etlgraph_batches (workspace_id, status);

-- 2. Clean records: idempotent upsert target ready for SQL queries and pgvector RAG export.
CREATE TABLE IF NOT EXISTS public.etlgraph_clean_records (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    batch_id TEXT NOT NULL REFERENCES public.etlgraph_batches (batch_id) ON DELETE CASCADE,
    workspace_id TEXT NOT NULL DEFAULT 'demo',
    target_schema TEXT NOT NULL,
    record_key TEXT NOT NULL,
    normalized_json JSONB NOT NULL,
    rag_text TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_etlgraph_clean_workspace_key UNIQUE (workspace_id, record_key)
);

CREATE INDEX IF NOT EXISTS idx_etlgraph_clean_workspace_updated
    ON public.etlgraph_clean_records (workspace_id, updated_at DESC);

CREATE INDEX IF NOT EXISTS idx_etlgraph_clean_batch
    ON public.etlgraph_clean_records (batch_id);

CREATE INDEX IF NOT EXISTS idx_etlgraph_clean_schema
    ON public.etlgraph_clean_records (workspace_id, target_schema);

-- 3. Quarantine: rejected rows preserved with raw values and exact issue codes.
CREATE TABLE IF NOT EXISTS public.etlgraph_quarantine (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    batch_id TEXT NOT NULL REFERENCES public.etlgraph_batches (batch_id) ON DELETE CASCADE,
    workspace_id TEXT NOT NULL DEFAULT 'demo',
    row_index INTEGER NOT NULL CHECK (row_index >= 0),
    raw_json JSONB NOT NULL,
    attempted_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    issues JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_etlgraph_quarantine_workspace_created
    ON public.etlgraph_quarantine (workspace_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_etlgraph_quarantine_batch
    ON public.etlgraph_quarantine (batch_id, row_index);

-- 4. Rate limits: fixed-window request counters scoped per bucket key.
CREATE TABLE IF NOT EXISTS public.etlgraph_rate_limits (
    bucket_key TEXT NOT NULL,
    window_start TIMESTAMPTZ NOT NULL,
    request_count INTEGER NOT NULL DEFAULT 1 CHECK (request_count >= 0),
    PRIMARY KEY (bucket_key, window_start)
);

CREATE INDEX IF NOT EXISTS idx_etlgraph_rate_limits_window
    ON public.etlgraph_rate_limits (window_start);

-- Atomic fixed-window rate-limit RPC (server-mediated, callable by service_role only).
CREATE OR REPLACE FUNCTION public.etlgraph_consume_rate_limit(
    p_bucket_key TEXT,
    p_limit INTEGER DEFAULT 60,
    p_window_seconds INTEGER DEFAULT 60
)
RETURNS TABLE (
    allowed BOOLEAN,
    remaining INTEGER,
    reset_at TIMESTAMPTZ
)
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = public
AS $$
DECLARE
    v_now TIMESTAMPTZ := NOW();
    v_window_start TIMESTAMPTZ;
    v_count INTEGER;
BEGIN
    v_window_start := to_timestamp(
        floor(extract(epoch FROM v_now) / GREATEST(p_window_seconds, 1)) * GREATEST(p_window_seconds, 1)
    );

    -- Opportunistic pruning of old windows keeps the table compact.
    DELETE FROM public.etlgraph_rate_limits
    WHERE window_start < v_now - INTERVAL '1 hour';

    INSERT INTO public.etlgraph_rate_limits (bucket_key, window_start, request_count)
    VALUES (p_bucket_key, v_window_start, 1)
    ON CONFLICT (bucket_key, window_start)
    DO UPDATE SET request_count = public.etlgraph_rate_limits.request_count + 1
    RETURNING public.etlgraph_rate_limits.request_count INTO v_count;

    allowed := v_count <= GREATEST(p_limit, 1);
    remaining := GREATEST(GREATEST(p_limit, 1) - v_count, 0);
    reset_at := v_window_start + make_interval(secs => GREATEST(p_window_seconds, 1));
    RETURN NEXT;
END;
$$;

REVOKE EXECUTE ON FUNCTION public.etlgraph_consume_rate_limit(TEXT, INTEGER, INTEGER) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.etlgraph_consume_rate_limit(TEXT, INTEGER, INTEGER) TO service_role;

-- Row Level Security: deny direct anon/authenticated PostgREST access.
-- All traffic flows through the FastAPI backend using workspace-scoped queries.
ALTER TABLE public.etlgraph_batches ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.etlgraph_clean_records ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.etlgraph_quarantine ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.etlgraph_rate_limits ENABLE ROW LEVEL SECURITY;

-- Explicitly revoke direct client-role privileges for defense in depth.
REVOKE ALL ON TABLE public.etlgraph_batches FROM anon, authenticated;
REVOKE ALL ON TABLE public.etlgraph_clean_records FROM anon, authenticated;
REVOKE ALL ON TABLE public.etlgraph_quarantine FROM anon, authenticated;
REVOKE ALL ON TABLE public.etlgraph_rate_limits FROM anon, authenticated;

GRANT ALL ON TABLE public.etlgraph_batches TO service_role;
GRANT ALL ON TABLE public.etlgraph_clean_records TO service_role;
GRANT ALL ON TABLE public.etlgraph_quarantine TO service_role;
GRANT ALL ON TABLE public.etlgraph_rate_limits TO service_role;
