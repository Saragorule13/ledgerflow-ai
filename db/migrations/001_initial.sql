CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS parties (
    id BIGSERIAL PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    gstin TEXT,
    language TEXT NOT NULL DEFAULT 'english',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS invoices (
    id BIGSERIAL PRIMARY KEY,
    external_ref TEXT UNIQUE,
    party_id BIGINT REFERENCES parties(id),
    invoice_number TEXT,
    invoice_date DATE,
    total_amount NUMERIC(14, 2),
    status TEXT NOT NULL DEFAULT 'candidate',
    raw_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS audit_events (
    id BIGSERIAL PRIMARY KEY,
    run_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS audit_events_run_id_idx ON audit_events(run_id);
