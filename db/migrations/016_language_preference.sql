-- Per-user language preference chosen during onboarding. Nullable so existing
-- contacts keep the old detection-based behaviour until they choose.
ALTER TABLE whatsapp_contacts
    ADD COLUMN IF NOT EXISTS language TEXT;

ALTER TABLE whatsapp_onboarding_sessions
    ADD COLUMN IF NOT EXISTS language TEXT;
