ALTER TABLE whatsapp_contacts
    ADD COLUMN IF NOT EXISTS gstin TEXT;

CREATE TABLE IF NOT EXISTS whatsapp_onboarding_sessions (
    phone_number TEXT PRIMARY KEY,
    state TEXT NOT NULL,
    party_name TEXT,
    gstin TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
