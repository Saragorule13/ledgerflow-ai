-- Preserve the earliest existing row and mark historical duplicates so the
-- uniqueness constraint can be installed without deleting audit history.
WITH ranked AS (
    SELECT
        id,
        ROW_NUMBER() OVER (
            PARTITION BY
                LOWER(invoice_number),
                LOWER(COALESCE(raw_json->>'supplier_name', raw_json->>'supplier', ''))
            ORDER BY created_at, id
        ) AS duplicate_rank
    FROM invoices
    WHERE invoice_number IS NOT NULL
      AND status IN ('candidate', 'posted')
)
UPDATE invoices AS invoices_to_mark
SET status = 'duplicate'
FROM ranked
WHERE invoices_to_mark.id = ranked.id
  AND ranked.duplicate_rank > 1;

CREATE UNIQUE INDEX IF NOT EXISTS invoices_supplier_number_active_uidx
    ON invoices (
        LOWER(invoice_number),
        LOWER(COALESCE(raw_json->>'supplier_name', raw_json->>'supplier', ''))
    )
    WHERE invoice_number IS NOT NULL
      AND status IN ('candidate', 'posted');
