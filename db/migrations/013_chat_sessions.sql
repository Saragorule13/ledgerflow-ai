-- Durable conversational context for the dashboard simulator and WhatsApp chats.
CREATE TABLE IF NOT EXISTS chat_sessions (
    conversation_id TEXT PRIMARY KEY,
    active_supplier_name TEXT,
    active_supplier_gstin TEXT,
    active_invoice_number TEXT,
    active_run_id TEXT,
    language TEXT NOT NULL DEFAULT 'english',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
