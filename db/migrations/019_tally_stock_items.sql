-- Map supplier line descriptions to TallyPrime stock items so exports can be
-- inventory vouchers (stock moves) instead of narration-only accounting ones.
CREATE TABLE IF NOT EXISTS tally_stock_items (
    id BIGSERIAL PRIMARY KEY,
    supplier_key TEXT NOT NULL DEFAULT '',
    item_key TEXT NOT NULL,
    description TEXT,
    stock_item_name TEXT NOT NULL,
    unit TEXT NOT NULL DEFAULT 'Nos',
    godown TEXT NOT NULL DEFAULT 'Main Location',
    hsn_code TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (supplier_key, item_key)
);
