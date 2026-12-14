-- Vendor/payer name embeddings for fuzzy party matching. party_name is the
-- natural key used by the matching rules; deleting/renaming a party cascades.
CREATE TABLE IF NOT EXISTS party_embeddings (
    party_name TEXT PRIMARY KEY REFERENCES parties(name) ON DELETE CASCADE ON UPDATE CASCADE,
    embedding vector(1024) NOT NULL,
    embedding_model TEXT NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS party_embeddings_hnsw
    ON party_embeddings USING hnsw (embedding vector_cosine_ops);
