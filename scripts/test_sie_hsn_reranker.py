import json

from infer.adapters.sie_hsn_reranker import (
    rerank_hsn_candidates,
)
from infer.rules.hsn_matching import search_hsn


def main() -> None:
    description = "Office stationery bundle"

    candidates = search_hsn(description)

    reranked = rerank_hsn_candidates(
        description=description,
        candidates=candidates,
    )

    print(
        json.dumps(
            [candidate.model_dump() for candidate in reranked],
            indent=2,
        )
    )


if __name__ == "__main__":
    main()