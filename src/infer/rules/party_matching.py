import re
from difflib import SequenceMatcher
from typing import Literal

from pydantic import BaseModel


class PartyCandidate(BaseModel):
    name: str
    score: float


class PartyMatchResult(BaseModel):
    status: Literal[
        "matched",
        "needs_clarification",
        "not_found",
    ]
    matched_party: str | None = None
    candidates: list[PartyCandidate]
    reason: str


ABBREVIATIONS = {
    "trd": "traders",
    "trds": "traders",
    "co": "company",
    "&": "and",
}


def _tokens(value: str) -> list[str]:
    normalized = value.lower()

    for short, full in ABBREVIATIONS.items():
        normalized = re.sub(
            rf"\b{re.escape(short)}\b",
            full,
            normalized,
        )

    return re.findall(r"[a-z0-9]+", normalized)


def _score(query: str, candidate: str) -> float:
    query_tokens = set(_tokens(query))
    candidate_tokens = set(_tokens(candidate))

    if not query_tokens or not candidate_tokens:
        return 0.0

    overlap = query_tokens.intersection(candidate_tokens)
    token_coverage = len(overlap) / len(query_tokens)

    sequence_score = SequenceMatcher(
        None,
        " ".join(_tokens(query)),
        " ".join(_tokens(candidate)),
    ).ratio()

    return round(
        (0.7 * token_coverage) + (0.3 * sequence_score),
        3,
    )


SEMANTIC_SUGGESTION_THRESHOLD = 0.75


def match_party(
    party_name: str,
    known_parties: list[str],
    match_threshold: float = 0.70,
    ambiguity_margin: float = 0.08,
    similarity=None,
) -> PartyMatchResult:
    """Match a supplier name to a known party.

    When spelling-based matching finds nothing, ``similarity(name, parties)``
    (embedding scores) may suggest a party. A semantic suggestion only ever
    produces ``needs_clarification``; it never auto-matches.
    """
    result = _match_by_spelling(party_name, known_parties, match_threshold, ambiguity_margin)
    if result.status != "not_found" or similarity is None or not known_parties:
        return result

    scores = similarity(party_name, known_parties)
    if not scores:
        return result
    ranked = sorted(
        (PartyCandidate(name=name, score=score) for name, score in scores.items()),
        key=lambda item: item.score,
        reverse=True,
    )
    if ranked[0].score < SEMANTIC_SUGGESTION_THRESHOLD:
        return result
    return PartyMatchResult(
        status="needs_clarification",
        candidates=ranked[:3],
        reason=(
            f"'{party_name}' looks like '{ranked[0].name}' by meaning "
            f"(similarity {ranked[0].score:.2f}). Confirm the vendor before posting."
        ),
    )


def _match_by_spelling(
    party_name: str,
    known_parties: list[str],
    match_threshold: float,
    ambiguity_margin: float,
) -> PartyMatchResult:
    candidates = sorted(
        (
            PartyCandidate(
                name=name,
                score=_score(party_name, name),
            )
            for name in known_parties
        ),
        key=lambda item: item.score,
        reverse=True,
    )

    if not candidates or candidates[0].score < match_threshold:
        return PartyMatchResult(
            status="not_found",
            candidates=candidates[:3],
            reason=f"No confident party match found for '{party_name}'.",
        )

    if (
        len(candidates) > 1
        and candidates[0].score - candidates[1].score
        < ambiguity_margin
    ):
        return PartyMatchResult(
            status="needs_clarification",
            candidates=candidates[:3],
            reason=(
                f"Multiple parties are similarly likely for "
                f"'{party_name}'."
            ),
        )

    return PartyMatchResult(
        status="matched",
        matched_party=candidates[0].name,
        candidates=candidates[:3],
        reason=(
            f"Matched '{party_name}' to "
            f"'{candidates[0].name}'."
        ),
    )