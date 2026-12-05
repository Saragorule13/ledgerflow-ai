ALTER TABLE approval_runs
    ADD COLUMN IF NOT EXISTS sender_id TEXT;

CREATE TABLE IF NOT EXISTS whatsapp_contacts (
    phone_number TEXT PRIMARY KEY,
    party_name TEXT,
    status TEXT NOT NULL DEFAULT 'active',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS whatsapp_messages (
    message_id TEXT PRIMARY KEY,
    sender_id TEXT NOT NULL,
    message_type TEXT NOT NULL,
    media_id TEXT,
    filename TEXT,
    message_text TEXT,
    route TEXT NOT NULL,
    processing_status TEXT NOT NULL DEFAULT 'queued',
    processing_error TEXT,
    run_id TEXT,
    received_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS whatsapp_messages_sender_idx
    ON whatsapp_messages(sender_id, received_at DESC);
