r"""Backfill embeddings for every known party (vendor/payer).

    $env:PYTHONPATH = "src"; .\.venv\Scripts\python.exe scripts\seed_party_vectors.py

New registrations refresh their embedding automatically; this script covers
the parties that already existed before pgvector was enabled.
"""

import argparse
import sys

from infer.adapters.sie_client import model, sie_configured
from infer.adapters.sie_search import embed_texts
from infer.database import (
    count_party_embeddings,
    get_party_names,
    upsert_party_embedding,
)

EXPECTED_DIM = 1024


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed party name embeddings.")
    parser.add_argument("--batch-size", type=int, default=64)
    args = parser.parse_args()

    if not sie_configured():
        print(
            "SIE is not configured; set SIE_API_KEY and warm the embedding model.",
            file=sys.stderr,
        )
        return 1

    names = get_party_names()
    if not names:
        print("No parties to embed.", file=sys.stderr)
        return 1

    embedding_model = model("embedding")
    for start in range(0, len(names), args.batch_size):
        batch = names[start : start + args.batch_size]
        vectors = embed_texts(batch, is_query=False)
        if vectors is None:
            print(
                "SIE embeddings unavailable; start the embedding model and retry.",
                file=sys.stderr,
            )
            return 1
        for name, vector in zip(batch, vectors):
            if len(vector) != EXPECTED_DIM:
                print(
                    f"Embedding dimension {len(vector)} does not match the "
                    f"vector({EXPECTED_DIM}) column; update migration 018.",
                    file=sys.stderr,
                )
                return 1
            upsert_party_embedding(name, vector.tolist(), embedding_model)
        print(f"\rembedded {min(start + args.batch_size, len(names))}/{len(names)}", end="")

    print(
        f"\nSeeded {len(names)} party names with {embedding_model}. "
        f"Table now has {count_party_embeddings()} rows."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
