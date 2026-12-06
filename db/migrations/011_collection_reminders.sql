-- Conversational collection reminders.
-- A reminder can now exist without a payment (nothing received yet), and its
-- delivery is tracked. At most one reminder per invoice waits for approval.

ALTER TABLE reminder_drafts ALTER COLUMN payment_id DROP NOT NULL;

ALTER TABLE reminder_drafts ADD COLUMN IF NOT EXISTS reminder_type TEXT NOT NULL DEFAULT 'partial_payment';
ALTER TABLE reminder_drafts ADD COLUMN IF NOT EXISTS run_id TEXT;
ALTER TABLE reminder_drafts ADD COLUMN IF NOT EXISTS payer_name TEXT;
ALTER TABLE reminder_drafts ADD COLUMN IF NOT EXISTS invoice_total NUMERIC(14, 2);
ALTER TABLE reminder_drafts ADD COLUMN IF NOT EXISTS amount_received NUMERIC(14, 2);
ALTER TABLE reminder_drafts ADD COLUMN IF NOT EXISTS amount_due NUMERIC(14, 2);
ALTER TABLE reminder_drafts ADD COLUMN IF NOT EXISTS language TEXT;
ALTER TABLE reminder_drafts ADD COLUMN IF NOT EXISTS recipient TEXT;
ALTER TABLE reminder_drafts ADD COLUMN IF NOT EXISTS delivery_channel TEXT;
ALTER TABLE reminder_drafts ADD COLUMN IF NOT EXISTS delivery_status TEXT;
ALTER TABLE reminder_drafts ADD COLUMN IF NOT EXISTS provider_message_id TEXT;
ALTER TABLE reminder_drafts ADD COLUMN IF NOT EXISTS sent_at TIMESTAMPTZ;

-- Keep only the newest pending reminder per invoice before adding the index.
WITH ranked AS (
    SELECT id, ROW_NUMBER() OVER (
        PARTITION BY UPPER(invoice_number) ORDER BY created_at DESC, id DESC
    ) AS position
    FROM reminder_drafts
    WHERE status = 'needs_approval' AND invoice_number IS NOT NULL
)
UPDATE reminder_drafts AS older
SET status = 'superseded', decided_at = now()
FROM ranked
WHERE older.id = ranked.id AND ranked.position > 1;

CREATE UNIQUE INDEX IF NOT EXISTS reminder_drafts_pending_invoice_uidx
    ON reminder_drafts (UPPER(invoice_number))
    WHERE status = 'needs_approval' AND invoice_number IS NOT NULL;

CREATE INDEX IF NOT EXISTS reminder_drafts_invoice_idx
    ON reminder_drafts (UPPER(invoice_number), created_at DESC);
