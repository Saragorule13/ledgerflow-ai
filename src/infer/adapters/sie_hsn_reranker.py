from infer.adapters.sie_client import ENRICHMENT_PROVISION_TIMEOUT_S, call_sie, model
from infer.rules.hsn_matching import HSNCandidate

SIE_RERANK_MODEL = model("rerank")


def rerank_hsn_candidates(
    description: str,
    candidates: list[HSNCandidate],
) -> list[HSNCandidate]:
    """Reorder HSN candidates with the SIE reranker. Raises SIEUnavailableError on failure."""
    if not candidates:
        return []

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

    ranked = call_sie(
        "HSN rerank",
        lambda sie: sie.score(
            SIE_RERANK_MODEL,
            {"text": description},
            items,
            instruction="Find the HSN or SAC tariff heading that best describes this invoice line item.",
            provision_timeout_s=ENRICHMENT_PROVISION_TIMEOUT_S,
        ),
    )

    # SIE returns scores sorted by relevance, highest first.
    return [
        HSNCandidate(
            code=candidates[int(result["item_id"])].code,
            description=candidates[int(result["item_id"])].description,
            score=round(float(result["score"]), 3),
            source="sie_rerank",
        )
        for result in ranked["scores"]
    ]
