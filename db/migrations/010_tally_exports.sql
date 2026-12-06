-- TallyPrime Export: ledger mapping and export records.

-- Company-wide mapping. A single row (id = 1). NULL means "not configured";
-- the exporter then uses an explicitly labelled default, or refuses to export.
CREATE TABLE IF NOT EXISTS tally_settings (
    id SMALLINT PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    company_name TEXT,
    company_gstin TEXT,
    voucher_type TEXT,
    purchase_ledger TEXT,
    cgst_ledger TEXT,
    sgst_ledger TEXT,
    igst_ledger TEXT,
    round_off_ledger TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Per-supplier ledger names, keyed by a normalised supplier name.
CREATE TABLE IF NOT EXISTS tally_supplier_ledgers (
    supplier_key TEXT PRIMARY KEY,
    supplier_name TEXT NOT NULL,
    supplier_ledger TEXT NOT NULL,
    purchase_ledger TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Every generated file is kept, so a download is always the exact file
-- that was validated, and repeat exports are visible.
CREATE TABLE IF NOT EXISTS tally_exports (
    id BIGSERIAL PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES approval_runs(run_id),
    invoice_number TEXT NOT NULL,
    format TEXT NOT NULL CHECK (format IN ('xml', 'json')),
    file_name TEXT NOT NULL,
    mime_type TEXT NOT NULL,
    content TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    sha256 TEXT NOT NULL,
    summary JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_by TEXT NOT NULL DEFAULT 'dashboard_operator',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS tally_exports_run_id_idx ON tally_exports(run_id, created_at DESC);
