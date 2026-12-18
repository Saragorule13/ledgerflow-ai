-- Onboarding: bookkeeping preference, Zoho onboarding metadata, business
-- profile/owner identity, and onboarding-specific Zoho OAuth states.

ALTER TABLE whatsapp_onboarding_sessions
    ADD COLUMN IF NOT EXISTS bookkeeping_software TEXT;
ALTER TABLE whatsapp_onboarding_sessions
    ADD COLUMN IF NOT EXISTS metadata JSONB NOT NULL DEFAULT '{}'::jsonb;

CREATE TABLE IF NOT EXISTS business_profiles (
    id INTEGER PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    business_name TEXT NOT NULL,
    gstin TEXT NOT NULL,
    bookkeeping_software TEXT CHECK (bookkeeping_software IN ('tally', 'zoho', 'none')),
    owner_phone TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'complete')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE zoho_oauth_states
    ADD COLUMN IF NOT EXISTS flow TEXT NOT NULL DEFAULT 'settings';
ALTER TABLE zoho_oauth_states
    ADD COLUMN IF NOT EXISTS conversation_id TEXT;
