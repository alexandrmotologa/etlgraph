-- Idempotent PostgreSQL schema for etlgraph (isolated etlgraph_* tables).
-- Enable pgcrypto if gen_random_uuid() is not already available.
CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- Helper: extract and validate the caller's workspace ID from PostgREST request headers.
-- Returns NULL when absent or malformed so RLS denies access by default.
CREATE OR REPLACE FUNCTION public.etlgraph_current_workspace()
RETURNS TEXT
LANGUAGE sql
STABLE
SECURITY INVOKER
SET search_path = public
AS $$
    SELECT CASE
        WHEN raw_ws ~ '^[a-zA-Z0-9_-]{3,64}$' THEN raw_ws
        ELSE NULL
    END
    FROM (
        SELECT btrim(
            COALESCE(
                (COALESCE(NULLIF(current_setting('request.headers', true), ''), '{}')::jsonb)->>'x-workspace-id',
                ''
            )
        ) AS raw_ws
    ) AS header_ctx;
$$;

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

-- 4. Rate limits: fixed-window request counters scoped per workspace bucket key.
CREATE TABLE IF NOT EXISTS public.etlgraph_rate_limits (
    bucket_key TEXT NOT NULL,
    window_start TIMESTAMPTZ NOT NULL,
    request_count INTEGER NOT NULL DEFAULT 1 CHECK (request_count >= 0),
    PRIMARY KEY (bucket_key, window_start)
);

CREATE INDEX IF NOT EXISTS idx_etlgraph_rate_limits_window
    ON public.etlgraph_rate_limits (window_start);

-- Atomic fixed-window rate-limit RPC (SECURITY INVOKER, workspace-header isolated).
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
    v_ws TEXT := public.etlgraph_current_workspace();
    v_window_start TIMESTAMPTZ;
    v_count INTEGER;
BEGIN
    IF v_ws IS NULL OR split_part(p_bucket_key, ':', 1) <> v_ws THEN
        RAISE EXCEPTION 'Workspace header mismatch for rate limit bucket'
            USING ERRCODE = '42501';
    END IF;

    v_window_start := to_timestamp(
        floor(extract(epoch FROM v_now) / GREATEST(p_window_seconds, 1)) * GREATEST(p_window_seconds, 1)
    );

    DELETE FROM public.etlgraph_rate_limits
    WHERE split_part(bucket_key, ':', 1) = v_ws
      AND window_start < v_now - INTERVAL '1 hour';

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

-- Atomic batch commit RPC (single PostgreSQL transaction, SECURITY INVOKER, workspace-header isolated).
CREATE OR REPLACE FUNCTION public.etlgraph_commit_batch(
    p_workspace_id TEXT,
    p_batch_id TEXT,
    p_batch_update JSONB,
    p_clean_records JSONB DEFAULT '[]'::jsonb,
    p_quarantine_rows JSONB DEFAULT '[]'::jsonb
)
RETURNS public.etlgraph_batches
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = public
AS $$
DECLARE
    v_now TIMESTAMPTZ := NOW();
    v_ws TEXT := public.etlgraph_current_workspace();
    v_row public.etlgraph_batches;
BEGIN
    IF v_ws IS NULL OR p_workspace_id <> v_ws THEN
        RAISE EXCEPTION 'Workspace header mismatch for batch commit'
            USING ERRCODE = '42501';
    END IF;

    SELECT * INTO v_row
    FROM public.etlgraph_batches
    WHERE workspace_id = p_workspace_id AND batch_id = p_batch_id
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Batch % not found in workspace %', p_batch_id, p_workspace_id
            USING ERRCODE = 'P0002';
    END IF;

    DELETE FROM public.etlgraph_quarantine
    WHERE workspace_id = p_workspace_id AND batch_id = p_batch_id;

    INSERT INTO public.etlgraph_clean_records (
        batch_id, workspace_id, target_schema, record_key,
        normalized_json, rag_text, created_at, updated_at
    )
    SELECT
        p_batch_id,
        p_workspace_id,
        r.target_schema,
        r.record_key,
        r.normalized_json,
        r.rag_text,
        v_now,
        v_now
    FROM jsonb_to_recordset(COALESCE(p_clean_records, '[]'::jsonb)) AS r(
        target_schema TEXT,
        record_key TEXT,
        normalized_json JSONB,
        rag_text TEXT
    )
    ON CONFLICT (workspace_id, record_key) DO UPDATE SET
        batch_id = EXCLUDED.batch_id,
        target_schema = EXCLUDED.target_schema,
        normalized_json = EXCLUDED.normalized_json,
        rag_text = EXCLUDED.rag_text,
        updated_at = EXCLUDED.updated_at;

    INSERT INTO public.etlgraph_quarantine (
        batch_id, workspace_id, row_index, raw_json,
        attempted_json, issues, created_at
    )
    SELECT
        p_batch_id,
        p_workspace_id,
        q.row_index,
        q.raw_json,
        COALESCE(q.attempted_json, '{}'::jsonb),
        COALESCE(q.issues, '[]'::jsonb),
        v_now
    FROM jsonb_to_recordset(COALESCE(p_quarantine_rows, '[]'::jsonb)) AS q(
        row_index INTEGER,
        raw_json JSONB,
        attempted_json JSONB,
        issues JSONB
    );

    UPDATE public.etlgraph_batches
    SET status = 'committed',
        clean_rows = COALESCE((p_batch_update->>'clean_rows')::integer, 0),
        fixed_rows = COALESCE((p_batch_update->>'fixed_rows')::integer, 0),
        quarantined_rows = COALESCE((p_batch_update->>'quarantined_rows')::integer, 0),
        duplicates_skipped = COALESCE((p_batch_update->>'duplicates_skipped')::integer, 0),
        date_locale = COALESCE(p_batch_update->>'date_locale', 'auto'),
        mapping_json = COALESCE(p_batch_update->'mapping_json', '[]'::jsonb),
        anomalies_json = COALESCE(p_batch_update->'anomalies_json', '[]'::jsonb),
        policy_json = COALESCE(p_batch_update->'policy_json', '{}'::jsonb),
        summary_json = COALESCE(p_batch_update->'summary_json', '{}'::jsonb),
        updated_at = v_now,
        committed_at = v_now
    WHERE workspace_id = p_workspace_id AND batch_id = p_batch_id
    RETURNING * INTO v_row;

    RETURN v_row;
END;
$$;

-- Row Level Security: strict workspace-header isolation for anon.
ALTER TABLE public.etlgraph_batches ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.etlgraph_clean_records ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.etlgraph_quarantine ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.etlgraph_rate_limits ENABLE ROW LEVEL SECURITY;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE schemaname = 'public' AND tablename = 'etlgraph_batches' AND policyname = 'etlgraph_batches_workspace_isolation'
    ) THEN
        CREATE POLICY etlgraph_batches_workspace_isolation
            ON public.etlgraph_batches
            FOR ALL
            TO anon
            USING (workspace_id = public.etlgraph_current_workspace())
            WITH CHECK (workspace_id = public.etlgraph_current_workspace());
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE schemaname = 'public' AND tablename = 'etlgraph_clean_records' AND policyname = 'etlgraph_clean_records_workspace_isolation'
    ) THEN
        CREATE POLICY etlgraph_clean_records_workspace_isolation
            ON public.etlgraph_clean_records
            FOR ALL
            TO anon
            USING (workspace_id = public.etlgraph_current_workspace())
            WITH CHECK (workspace_id = public.etlgraph_current_workspace());
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE schemaname = 'public' AND tablename = 'etlgraph_quarantine' AND policyname = 'etlgraph_quarantine_workspace_isolation'
    ) THEN
        CREATE POLICY etlgraph_quarantine_workspace_isolation
            ON public.etlgraph_quarantine
            FOR ALL
            TO anon
            USING (workspace_id = public.etlgraph_current_workspace())
            WITH CHECK (workspace_id = public.etlgraph_current_workspace());
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE schemaname = 'public' AND tablename = 'etlgraph_rate_limits' AND policyname = 'etlgraph_rate_limits_workspace_isolation'
    ) THEN
        CREATE POLICY etlgraph_rate_limits_workspace_isolation
            ON public.etlgraph_rate_limits
            FOR ALL
            TO anon
            USING (split_part(bucket_key, ':', 1) = public.etlgraph_current_workspace())
            WITH CHECK (split_part(bucket_key, ':', 1) = public.etlgraph_current_workspace());
    END IF;
END
$$;

-- Least-privilege grants strictly scoped to etlgraph_* objects.
REVOKE ALL ON TABLE public.etlgraph_batches FROM PUBLIC, authenticated;
REVOKE ALL ON TABLE public.etlgraph_clean_records FROM PUBLIC, authenticated;
REVOKE ALL ON TABLE public.etlgraph_quarantine FROM PUBLIC, authenticated;
REVOKE ALL ON TABLE public.etlgraph_rate_limits FROM PUBLIC, authenticated;

GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.etlgraph_batches TO anon;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.etlgraph_clean_records TO anon;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.etlgraph_quarantine TO anon;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.etlgraph_rate_limits TO anon;

GRANT ALL ON TABLE public.etlgraph_batches TO service_role;
GRANT ALL ON TABLE public.etlgraph_clean_records TO service_role;
GRANT ALL ON TABLE public.etlgraph_quarantine TO service_role;
GRANT ALL ON TABLE public.etlgraph_rate_limits TO service_role;

REVOKE EXECUTE ON FUNCTION public.etlgraph_current_workspace() FROM PUBLIC, authenticated;
REVOKE EXECUTE ON FUNCTION public.etlgraph_consume_rate_limit(TEXT, INTEGER, INTEGER) FROM PUBLIC, authenticated;
REVOKE EXECUTE ON FUNCTION public.etlgraph_commit_batch(TEXT, TEXT, JSONB, JSONB, JSONB) FROM PUBLIC, authenticated;

GRANT EXECUTE ON FUNCTION public.etlgraph_current_workspace() TO anon, service_role;
GRANT EXECUTE ON FUNCTION public.etlgraph_consume_rate_limit(TEXT, INTEGER, INTEGER) TO anon, service_role;
GRANT EXECUTE ON FUNCTION public.etlgraph_commit_batch(TEXT, TEXT, JSONB, JSONB, JSONB) TO anon, service_role;
