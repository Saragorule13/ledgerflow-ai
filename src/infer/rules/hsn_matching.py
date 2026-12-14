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


# Starter catalogue of common 4-digit HSN headings and SAC service codes,
# written in plain words for matching. It is not the full tariff: load the
# complete CBIC HSN/SAC master before relying on this in production.
HSN_CATALOG = [
    {"code": "4820", "description": "Registers notebooks stationery and similar articles"},
    {"code": "8471", "description": "Computers data processing machines and accessories"},
    {"code": "9403", "description": "Furniture office furniture and fittings"},
    {"code": "8517", "description": "Telephones mobile phones and communication equipment"},
    {"code": "0401", "description": "Milk and cream not concentrated"},
    {"code": "0901", "description": "Coffee beans roasted or ground"},
    {"code": "0902", "description": "Tea leaves"},
    {"code": "1006", "description": "Rice"},
    {"code": "1101", "description": "Wheat flour atta maida"},
    {"code": "1701", "description": "Cane or beet sugar"},
    {"code": "1905", "description": "Bread pastry cakes biscuits and bakers wares"},
    {"code": "2201", "description": "Drinking water mineral water packaged water"},
    {"code": "2202", "description": "Soft drinks and flavoured beverages"},
    {"code": "2523", "description": "Portland cement and hydraulic cements"},
    {"code": "2710", "description": "Petroleum oils diesel petrol lubricating oil"},
    {"code": "3004", "description": "Medicines in measured doses for retail sale"},
    {"code": "3208", "description": "Paints and varnishes based on synthetic polymers"},
    {"code": "3305", "description": "Hair care preparations shampoo hair oil"},
    {"code": "3401", "description": "Soap bars and toilet soap"},
    {"code": "3402", "description": "Detergents and washing preparations"},
    {"code": "3923", "description": "Plastic boxes bags containers and closures for packing goods"},
    {"code": "4011", "description": "New pneumatic rubber tyres"},
    {"code": "4202", "description": "Suitcases handbags wallets and similar bags"},
    {"code": "4802", "description": "Uncoated writing and printing paper A4 copier paper"},
    {"code": "4819", "description": "Cartons boxes and cases of paper or paperboard"},
    {"code": "4901", "description": "Printed books brochures and leaflets"},
    {"code": "6109", "description": "T-shirts singlets and vests knitted"},
    {"code": "6203", "description": "Men's suits jackets and trousers"},
    {"code": "6403", "description": "Leather footwear shoes"},
    {"code": "7214", "description": "Iron or steel bars and rods TMT bars"},
    {"code": "7308", "description": "Steel structures and parts of structures"},
    {"code": "7323", "description": "Steel kitchen and household utensils"},
    {"code": "8414", "description": "Air pumps compressors and fans"},
    {"code": "8415", "description": "Air conditioning machines"},
    {"code": "8418", "description": "Refrigerators and freezers"},
    {"code": "8443", "description": "Printers copying machines and printing machinery"},
    {"code": "8450", "description": "Household or laundry washing machines"},
    {"code": "8504", "description": "Electrical transformers UPS inverters and static converters"},
    {"code": "8523", "description": "Solid state storage devices pen drives memory cards"},
    {"code": "8528", "description": "Monitors projectors and television sets"},
    {"code": "8544", "description": "Insulated electric wire and cable"},
    {"code": "8703", "description": "Motor cars and passenger vehicles"},
    {"code": "8711", "description": "Motorcycles and scooters"},
    {"code": "9401", "description": "Seats and chairs"},
    {"code": "9405", "description": "Lamps lighting fittings and LED lights"},
    {"code": "9954", "description": "Construction services"},
    {"code": "9963", "description": "Accommodation food and beverage services restaurants hotels"},
    {"code": "9964", "description": "Passenger transport services"},
    {"code": "9965", "description": "Goods transport services"},
    {"code": "9968", "description": "Postal and courier services"},
    {"code": "9971", "description": "Financial and related services"},
    {"code": "9972", "description": "Real estate services rent of commercial property"},
    {"code": "9973", "description": "Leasing or rental services without operator"},
    {"code": "9982", "description": "Legal and accounting services"},
    {"code": "9983", "description": "Professional technical and business services consulting IT"},
    {"code": "9984", "description": "Telecommunications broadcasting and internet services"},
    {"code": "9985", "description": "Support services security cleaning manpower supply"},
    {"code": "9987", "description": "Maintenance repair and installation services"},
]

CATALOG_BY_DESCRIPTION = {item["description"]: item["code"] for item in HSN_CATALOG}

# Labels used in rule reasons, keyed by HSNCandidate.source.
MATCH_SOURCE_LABELS = {
    "sie_rerank": "SIE-reranked",
    "sie_search": "SIE semantic search",
    "pgvector": "vector index",
    "catalog": "catalogue",
}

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

def semantic_search_hsn(
    description: str,
    similarity,
    top_k: int = 5,
) -> list[HSNCandidate] | None:
    """Rank the catalogue by meaning. ``similarity(query, texts)`` returns {text: score} or None."""
    scores = similarity(description, list(CATALOG_BY_DESCRIPTION))
    if not scores:
        return None
    ranked = sorted(scores.items(), key=lambda pair: pair[1], reverse=True)[:top_k]
    return [
        HSNCandidate(code=CATALOG_BY_DESCRIPTION[text], description=text, score=score, source="sie_search")
        for text, score in ranked
    ]


class HSNMatchResult(BaseModel):
    rule_name: str
    status: Literal["pass", "hold"]
    reason: str
    matches: list[HSNCandidate]


def validate_hsn_predictions(
    invoice: InvoiceCandidate,
    minimum_score: float = 0.25,
    reranker=None,
    similarity=None,
    retrieve=None,
) -> HSNMatchResult:
    """Check each extracted HSN code against the best description match.

    Candidates come from the pgvector index when ``retrieve`` is available,
    otherwise semantic search, otherwise token matching. ``reranker`` then
    reorders them; if it returns None (SIE unavailable) the retrieval order is
    kept.
    """
    if not invoice.line_items:
        return HSNMatchResult(
            rule_name="hsn_prediction",
            status="hold",
            reason="Invoice has no line items to match.",
            matches=[],
        )

    last_matches = []

    for item in invoice.line_items:
        matches = None
        if retrieve is not None:
            matches = retrieve(item.description, 5)
        if matches is None and similarity is not None:
            matches = semantic_search_hsn(item.description, similarity)
        if matches is None:
            matches = search_hsn(item.description)

        if reranker is not None:
            reranked = reranker(
                item.description,
                matches,
            )
            if reranked is not None:
                matches = reranked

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

    source = MATCH_SOURCE_LABELS.get(last_matches[0].source, last_matches[0].source) if last_matches else "catalogue"
    return HSNMatchResult(
        rule_name="hsn_prediction",
        status="pass",
        reason=f"Extracted HSN codes agree with {source} matches.",
        matches=last_matches,
    )