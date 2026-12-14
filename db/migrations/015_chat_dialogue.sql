-- Durable dialogue state: a pending question/prompt and the slots it is waiting
-- for. JSONB so partial updates merge instead of clobbering focus fields.
ALTER TABLE chat_sessions
    ADD COLUMN IF NOT EXISTS dialogue JSONB NOT NULL DEFAULT '{}'::jsonb;
