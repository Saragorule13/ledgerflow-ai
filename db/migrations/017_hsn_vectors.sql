-- pgvector-backed HSN/SAC catalogue. The in-code starter list stays as an
-- offline fallback; this table holds the real master plus embeddings.
CREATE TABLE IF NOT EXISTS hsn_codes (
    code TEXT PRIMARY KEY,
    description TEXT NOT NULL,
    chapter TEXT,
    embedding vector(1024) NOT NULL,
    embedding_model TEXT NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS hsn_codes_embedding_hnsw
    ON hsn_codes USING hnsw (embedding vector_cosine_ops);
