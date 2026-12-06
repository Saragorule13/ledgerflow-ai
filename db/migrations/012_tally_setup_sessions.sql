-- TallyPrime setup in chat: one in-progress setup conversation per chat
-- (WhatsApp sender or the simulator). Answers stay here as a draft until the
-- user replies SAVE; only then are tally_settings / tally_supplier_ledgers changed.
CREATE TABLE IF NOT EXISTS tally_setup_sessions (
    conversation_id TEXT PRIMARY KEY,
    state JSONB NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
