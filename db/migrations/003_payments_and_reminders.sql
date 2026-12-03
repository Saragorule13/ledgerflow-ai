CREATE TABLE IF NOT EXISTS payments (
    id BIGSERIAL PRIMARY KEY,
    transaction_date DATE NOT NULL,
    utr TEXT NOT NULL UNIQUE,
    payer_name TEXT NOT NULL,
    amount NUMERIC(14, 2) NOT NULL,
    narration TEXT NOT NULL DEFAULT '',
    match_status TEXT NOT NULL,
    matched_invoice_number TEXT,
    invoice_total NUMERIC(14, 2),
    amount_due NUMERIC(14, 2),
    match_reason TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS reminder_drafts (
    id BIGSERIAL PRIMARY KEY,
    payment_id BIGINT NOT NULL REFERENCES payments(id),
    invoice_number TEXT,
    message TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'needs_approval',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    decided_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS payments_match_status_idx
    ON payments(match_status);

CREATE INDEX IF NOT EXISTS reminder_drafts_status_idx
    ON reminder_drafts(status);
