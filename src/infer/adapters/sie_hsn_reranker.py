import os

from dotenv import load_dotenv
from sie_sdk import SIEClient

from infer.rules.hsn_matching import HSNCandidate


load_dotenv()

SIE_RERANK_MODEL = "Qwen/Qwen3-Reranker-0.6B"


def rerank_hsn_candidates(
    description: str,
    candidates: list[HSNCandidate],
) -> list[HSNCandidate]:
    if not candidates:
        return []

    api_key = os.environ.get("SIE_API_KEY")
    if not api_key:
        raise RuntimeError("SIE_API_KEY is not configured.")

    client = SIEClient(
        api_key=api_key,
        base_url="https://api.superlinked.com",
    )

    items = [
        {
            "id": str(index),
            "text": (
                f"HSN code {candidate.code}: "
                f"{candidate.description}"
            ),
        }
        for index, candidate in enumerate(candidates)
    ]

    ranked = client.score(
        SIE_RERANK_MODEL,
        {"text": description},
        items,
    )

    reranked_candidates: list[HSNCandidate] = []

    for result in ranked["scores"]:
        item_index = int(result["item_id"])
        original = candidates[item_index]

        reranked_candidates.append(
            HSNCandidate(
                code=original.code,
                description=original.description,
                score=round(float(result["score"]), 3),
                source="sie_rerank",
            )
        )

    return reranked_candidates