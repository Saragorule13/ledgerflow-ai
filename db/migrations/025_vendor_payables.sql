-- Vendor payables: payments made to suppliers, invoice allocations,
-- vendor credit terms, and invoice-level due dates.

ALTER TABLE invoices
    ADD COLUMN IF NOT EXISTS due_date DATE;

ALTER TABLE tally_settings
    ADD COLUMN IF NOT EXISTS cash_ledger TEXT;

CREATE TABLE IF NOT EXISTS vendor_credit_terms (
    supplier_key TEXT PRIMARY KEY,
    supplier_name TEXT NOT NULL,
    credit_days INTEGER NOT NULL DEFAULT 30 CHECK (credit_days >= 0 AND credit_days <= 365),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS vendor_payments (
    id BIGSERIAL PRIMARY KEY,
    payment_date DATE NOT NULL,
    supplier_key TEXT NOT NULL,
    supplier_name TEXT NOT NULL,
    amount NUMERIC(14, 2) NOT NULL CHECK (amount > 0),
    mode TEXT NOT NULL CHECK (mode IN ('cash', 'bank', 'upi', 'cheque', 'other')),
    reference TEXT,
    narration TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT 'dashboard',
    created_by TEXT NOT NULL DEFAULT 'dashboard_operator',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS vendor_payments_supplier_idx
    ON vendor_payments (supplier_key, payment_date DESC);
CREATE INDEX IF NOT EXISTS vendor_payments_date_idx
    ON vendor_payments (payment_date DESC);

CREATE TABLE IF NOT EXISTS vendor_payment_allocations (
    id BIGSERIAL PRIMARY KEY,
    vendor_payment_id BIGINT NOT NULL REFERENCES vendor_payments(id) ON DELETE CASCADE,
    invoice_id BIGINT NOT NULL REFERENCES invoices(id),
    invoice_number TEXT,
    amount NUMERIC(14, 2) NOT NULL CHECK (amount > 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (vendor_payment_id, invoice_id)
);

CREATE INDEX IF NOT EXISTS vendor_payment_allocations_invoice_idx
    ON vendor_payment_allocations (invoice_id);
