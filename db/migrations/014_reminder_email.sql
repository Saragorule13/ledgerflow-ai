-- Optional email destinations for vendors and customers.
ALTER TABLE whatsapp_contacts
    ADD COLUMN IF NOT EXISTS email TEXT;

CREATE INDEX IF NOT EXISTS whatsapp_contacts_email_idx
    ON whatsapp_contacts(email);
