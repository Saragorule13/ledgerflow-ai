ALTER TABLE whatsapp_messages
    ADD COLUMN IF NOT EXISTS response_text TEXT;
