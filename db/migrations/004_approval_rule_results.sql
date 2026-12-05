ALTER TABLE approval_runs
    ADD COLUMN IF NOT EXISTS rule_results JSONB NOT NULL DEFAULT '[]'::jsonb;
