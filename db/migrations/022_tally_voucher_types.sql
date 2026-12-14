-- Payment and Debit Note exports are not approval runs, so run_id must be
-- nullable. The foreign key stays: NULL is allowed, non-NULL still points at
-- a real run.
ALTER TABLE tally_exports
    ALTER COLUMN run_id DROP NOT NULL;
ALTER TABLE tally_exports
    ADD COLUMN IF NOT EXISTS source_type TEXT NOT NULL DEFAULT 'invoice';
ALTER TABLE tally_exports
    ADD COLUMN IF NOT EXISTS source_id TEXT NOT NULL DEFAULT '';

ALTER TABLE tally_settings
    ADD COLUMN IF NOT EXISTS bank_ledger TEXT;
ALTER TABLE tally_settings
    ADD COLUMN IF NOT EXISTS discount_ledger TEXT;
ALTER TABLE tally_settings
    ADD COLUMN IF NOT EXISTS freight_ledger TEXT;
ALTER TABLE tally_settings
    ADD COLUMN IF NOT EXISTS other_charges_ledger TEXT;
ALTER TABLE tally_settings
    ADD COLUMN IF NOT EXISTS cess_ledger TEXT;

-- Restore the run_id foreign key for databases that applied an earlier
-- version of this migration (which had dropped it). NULL run_ids stay valid.
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'tally_exports_run_id_fkey'
    ) THEN
        ALTER TABLE tally_exports
            ADD CONSTRAINT tally_exports_run_id_fkey
            FOREIGN KEY (run_id) REFERENCES approval_runs(run_id);
    END IF;
END $$;
