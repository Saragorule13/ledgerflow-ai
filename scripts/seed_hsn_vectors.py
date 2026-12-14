r"""Seed the pgvector HSN/SAC catalogue with BGE-M3 embeddings.

    $env:PYTHONPATH = "src"; .\.venv\Scripts\python.exe scripts\seed_hsn_vectors.py
    $env:PYTHONPATH = "src"; .\.venv\Scripts\python.exe scripts\seed_hsn_vectors.py --file data/hsn_master.csv

Without ``--file`` it seeds the starter catalogue in ``rules/hsn_matching.py``.
The file may be CSV (code,description[,chapter]) or JSON (list of objects).
Retrieval falls back to the in-code catalogue whenever this table is empty or
SIE is unavailable.
"""

import argparse
import csv
import json
import sys
from pathlib import Path

from infer.adapters.sie_client import model, sie_configured
from infer.adapters.sie_search import embed_texts
from infer.database import count_hsn_codes, upsert_hsn_codes
from infer.rules.hsn_matching import HSN_CATALOG

EXPECTED_DIM = 1024


def _rows_from_file(path: Path) -> list[dict]:
    if path.suffix.lower() == ".json":
        items = json.loads(path.read_text(encoding="utf-8"))
        return [
            {
                "code": str(item["code"]).strip(),
                "description": str(item["description"]).strip(),
                "chapter": str(item.get("chapter") or str(item["code"])[:2]).strip(),
            }
            for item in items
        ]
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return [
            {
                "code": row["code"].strip(),
                "description": row["description"].strip(),
                "chapter": (row.get("chapter") or row["code"][:2]).strip(),
            }
            for row in csv.DictReader(handle)
        ]


def _rows_from_catalog() -> list[dict]:
    return [
        {
            "code": item["code"],
            "description": item["description"],
            "chapter": item["code"][:2],
        }
        for item in HSN_CATALOG
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed HSN codes and embeddings.")
    parser.add_argument("--file", type=Path, help="CSV or JSON with code,description[,chapter]")
    parser.add_argument("--batch-size", type=int, default=64)
    args = parser.parse_args()

    if not sie_configured():
        print(
            "SIE is not configured; set SIE_API_KEY and warm the embedding model.",
            file=sys.stderr,
        )
        return 1

    rows = _rows_from_file(args.file) if args.file else _rows_from_catalog()
    rows = [row for row in rows if row["code"] and row["description"]]
    if not rows:
        print("No HSN rows to seed.", file=sys.stderr)
        return 1

    embedding_model = model("embedding")
    prepared: list[dict] = []
    for start in range(0, len(rows), args.batch_size):
        batch = rows[start : start + args.batch_size]
        vectors = embed_texts([row["description"] for row in batch], is_query=False)
        if vectors is None:
            print(
                "SIE embeddings unavailable; start the embedding model and retry.",
                file=sys.stderr,
            )
            return 1
        for row, vector in zip(batch, vectors):
            if len(vector) != EXPECTED_DIM:
                print(
                    f"Embedding dimension {len(vector)} does not match the "
                    f"vector({EXPECTED_DIM}) column; update migration 017.",
                    file=sys.stderr,
                )
                return 1
            prepared.append(
                {**row, "embedding": vector.tolist(), "embedding_model": embedding_model}
            )
        print(f"\rembedded {min(start + args.batch_size, len(rows))}/{len(rows)}", end="")

    upsert_hsn_codes(prepared)
    print(
        f"\nSeeded {len(prepared)} HSN codes with {embedding_model}. "
        f"Table now has {count_hsn_codes()} rows."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
