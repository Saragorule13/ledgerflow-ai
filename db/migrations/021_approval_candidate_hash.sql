-- Bind a queued approval to the exact candidate it was shown for. An approval
-- is refused if the stored candidate no longer matches this hash.
ALTER TABLE approval_runs
    ADD COLUMN IF NOT EXISTS candidate_hash TEXT;
