import re
from difflib import SequenceMatcher
from typing import Literal
from pydantic import BaseModel
from infer.schemas.invoice import InvoiceCandidate


class HSNCandidate(BaseModel):
    code: str
    description: str
    score: float
    source: str = "catalog"


HSN_CATALOG = [
    {
        "code": "4820",
        "description": "Registers notebooks stationery and similar articles",
    },
    {
        "code": "8471",
        "description": "Computers data processing machines and accessories",
    },
    {
        "code": "9403",
        "description": "Furniture office furniture and fittings",
    },
    {
        "code": "8517",
        "description": "Telephones mobile phones and communication equipment",
    },
]


def _tokens(value: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", value.lower()))


def _score(description: str, catalog_description: str) -> float:
    query_tokens = _tokens(description)
    candidate_tokens = _tokens(catalog_description)

    if not query_tokens or not candidate_tokens:
        return 0.0

    overlap = query_tokens.intersection(candidate_tokens)
    token_score = len(overlap) / len(query_tokens)

    sequence_score = SequenceMatcher(
        None,
        description.lower(),
        catalog_description.lower(),
    ).ratio()

    return round(
        (0.7 * token_score) + (0.3 * sequence_score),
        3,
    )


def search_hsn(
    description: str,
    top_k: int = 3,
) -> list[HSNCandidate]:
    candidates = [
        HSNCandidate(
            code=item["code"],
            description=item["description"],
            score=_score(
                description,
                item["description"],
            ),
        )
        for item in HSN_CATALOG
    ]

    return sorted(
        candidates,
        key=lambda candidate: candidate.score,
        reverse=True,
    )[:top_k]

class HSNMatchResult(BaseModel):
    rule_name: str
    status: Literal["pass", "hold"]
    reason: str
    matches: list[HSNCandidate]


def validate_hsn_predictions(
    invoice: InvoiceCandidate,
    minimum_score: float = 0.25,
    reranker=None,
) -> HSNMatchResult:
    if not invoice.line_items:
        return HSNMatchResult(
            rule_name="hsn_prediction",
            status="hold",
            reason="Invoice has no line items to match.",
            matches=[],
        )

    last_matches = []

    for item in invoice.line_items:
        matches = search_hsn(item.description)

        if reranker is not None:
            matches = reranker(
                item.description,
                matches,
            )

        last_matches = matches

        if not matches:
            return HSNMatchResult(
                rule_name="hsn_prediction",
                status="hold",
                reason=(
                    f"No HSN candidates found for "
                    f"'{item.description}'."
                ),
                matches=[],
            )

        top_match = matches[0]

        if top_match.score < minimum_score:
            return HSNMatchResult(
                rule_name="hsn_prediction",
                status="hold",
                reason=(
                    f"HSN confidence for '{item.description}' "
                    f"is too low: {top_match.score:.3f}."
                ),
                matches=matches,
            )

        if item.hsn_code != top_match.code:
            return HSNMatchResult(
                rule_name="hsn_prediction",
                status="hold",
                reason=(
                    f"Extracted HSN {item.hsn_code} differs from "
                    f"top description match {top_match.code}."
                ),
                matches=matches,
            )

    return HSNMatchResult(
        rule_name="hsn_prediction",
        status="pass",
        reason="Extracted HSN codes agree with SIE-reranked matches.",
        matches=last_matches,
    )