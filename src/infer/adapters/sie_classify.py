"""Zero-shot classification with GLiClass (SIE "Classify").

Flags invoice line items that may fall under the ITC restrictions of
section 17(5) of the CGST Act. A flag only holds the invoice for review;
it never decides that credit is blocked.
"""

from infer.adapters.sie_client import (
    ENRICHMENT_PROVISION_TIMEOUT_S,
    model,
    optional_sie,
)

BUSINESS_LABEL = "business goods or services"

# Plain-language labels for the main section 17(5) categories.
BLOCKED_ITC_LABELS = [
    "food and beverages",
    "motor vehicle",
    "club, gym or health membership",
    "personal or household use",
    "travel or holiday for employees",
    "life or health insurance",
    "beauty or cosmetic treatment",
    "construction of building",
]

MIN_SCORE = 0.6


def classify_blocked_itc(description: str) -> tuple[str, float] | None:
    """Return (label, score) when a line item looks like a blocked-ITC category."""
    if not description.strip():
        return None

    def request(sie):
        result = sie.extract(
            model("classify"),
            {"text": description},
            labels=[*BLOCKED_ITC_LABELS, BUSINESS_LABEL],
            provision_timeout_s=ENRICHMENT_PROVISION_TIMEOUT_S,
        )
        return result.get("classifications") or []

    classifications = optional_sie("ITC classification", request, [])
    if not classifications:
        return None
    top = max(classifications, key=lambda item: float(item.get("score", 0)))
    label, score = top.get("label"), float(top.get("score", 0))
    if label in BLOCKED_ITC_LABELS and score >= MIN_SCORE:
        return label, round(score, 3)
    return None
