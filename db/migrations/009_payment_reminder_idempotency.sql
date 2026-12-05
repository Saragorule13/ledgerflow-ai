WITH ranked AS (
    SELECT id, ROW_NUMBER() OVER (PARTITION BY payment_id ORDER BY created_at, id) AS duplicate_rank
    FROM reminder_drafts
)
DELETE FROM reminder_drafts AS duplicate
USING ranked
WHERE duplicate.id = ranked.id
  AND ranked.duplicate_rank > 1;

CREATE UNIQUE INDEX IF NOT EXISTS reminder_drafts_payment_uidx
    ON reminder_drafts(payment_id);
