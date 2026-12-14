-- Privacy and integrity hardening.

ALTER TABLE approval_runs
    ADD COLUMN IF NOT EXISTS candidate_hmac TEXT;
ALTER TABLE approval_runs
    ADD COLUMN IF NOT EXISTS candidate_key_version TEXT;

ALTER TABLE audit_events
    ADD COLUMN IF NOT EXISTS prev_hash TEXT;
ALTER TABLE audit_events
    ADD COLUMN IF NOT EXISTS event_hash TEXT;
ALTER TABLE audit_events
    ADD COLUMN IF NOT EXISTS event_hmac TEXT;
ALTER TABLE audit_events
    ADD COLUMN IF NOT EXISTS key_version TEXT;
ALTER TABLE audit_events
    ADD COLUMN IF NOT EXISTS chain_version SMALLINT NOT NULL DEFAULT 0;
CREATE INDEX IF NOT EXISTS audit_events_chain_idx
    ON audit_events (chain_version, id);

ALTER TABLE tally_exports
    ADD COLUMN IF NOT EXISTS content_hmac TEXT;
ALTER TABLE tally_exports
    ADD COLUMN IF NOT EXISTS key_version TEXT;
ALTER TABLE tally_batch_exports
    ADD COLUMN IF NOT EXISTS content_hmac TEXT;
ALTER TABLE tally_batch_exports
    ADD COLUMN IF NOT EXISTS key_version TEXT;

ALTER TABLE whatsapp_messages
    ADD COLUMN IF NOT EXISTS raw_text_encrypted BYTEA;
ALTER TABLE whatsapp_messages
    ADD COLUMN IF NOT EXISTS response_text_encrypted BYTEA;
ALTER TABLE whatsapp_messages
    ADD COLUMN IF NOT EXISTS text_key_version TEXT;
ALTER TABLE whatsapp_messages
    ADD COLUMN IF NOT EXISTS redacted_at TIMESTAMPTZ;
ALTER TABLE whatsapp_messages
    ADD COLUMN IF NOT EXISTS expires_at TIMESTAMPTZ;

ALTER TABLE whatsapp_contacts
    ADD COLUMN IF NOT EXISTS email_encrypted BYTEA;
ALTER TABLE whatsapp_contacts
    ADD COLUMN IF NOT EXISTS email_key_version TEXT;

CREATE TABLE IF NOT EXISTS privacy_media (
    id BIGSERIAL PRIMARY KEY,
    path TEXT NOT NULL UNIQUE,
    sha256 TEXT NOT NULL,
    key_version TEXT,
    size_bytes INTEGER NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at TIMESTAMPTZ,
    deleted_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS privacy_media_expiry_idx
    ON privacy_media (expires_at) WHERE deleted_at IS NULL;
