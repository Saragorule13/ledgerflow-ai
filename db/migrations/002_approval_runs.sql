CREATE TABLE IF NOT EXISTS approval_runs (
    run_id TEXT PRIMARY KEY,
    status TEXT NOT NULL DEFAULT 'needs_approval',
    candidate JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    approved_at TIMESTAMPTZ
);
