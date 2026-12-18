-- Zoho Books integration: OAuth tokens, org/account/tax mapping,
-- vendor contact links, and idempotent bill pushes.

CREATE TABLE IF NOT EXISTS zoho_connections (
    id INTEGER PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    data_center TEXT NOT NULL DEFAULT 'in',
    organization_id TEXT,
    organization_name TEXT,
    organizations JSONB NOT NULL DEFAULT '[]'::jsonb,
    access_token_enc BYTEA,
    refresh_token_enc BYTEA,
    token_expires_at TIMESTAMPTZ,
    scope TEXT,
    status TEXT NOT NULL DEFAULT 'disconnected'
        CHECK (status IN ('connected', 'needs_reauth', 'disconnected')),
    connected_at TIMESTAMPTZ,
    connected_by TEXT,
    last_error TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS zoho_oauth_states (
    state TEXT PRIMARY KEY,
    data_center TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at TIMESTAMPTZ NOT NULL,
    used_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS zoho_settings (
    id INTEGER PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    purchase_account_id TEXT,
    purchase_account_name TEXT,
    freight_account_id TEXT,
    other_charges_account_id TEXT,
    cess_account_id TEXT,
    tax_map JSONB NOT NULL DEFAULT '{}'::jsonb,
    company_gstin TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS zoho_contact_links (
    supplier_key TEXT PRIMARY KEY,
    supplier_name TEXT NOT NULL,
    zoho_contact_id TEXT NOT NULL,
    zoho_contact_name TEXT,
    gst_no TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS zoho_bill_pushes (
    id BIGSERIAL PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES approval_runs(run_id),
    organization_id TEXT NOT NULL,
    zoho_bill_id TEXT,
    bill_number TEXT,
    status TEXT NOT NULL CHECK (status IN ('created', 'failed')),
    error TEXT,
    request_summary JSONB NOT NULL DEFAULT '{}'::jsonb,
    response_summary JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_by TEXT NOT NULL DEFAULT 'dashboard_operator',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX IF NOT EXISTS zoho_bill_pushes_one_created_idx
    ON zoho_bill_pushes (run_id, organization_id)
    WHERE status = 'created';
CREATE INDEX IF NOT EXISTS zoho_bill_pushes_run_idx
    ON zoho_bill_pushes (run_id, created_at DESC);
