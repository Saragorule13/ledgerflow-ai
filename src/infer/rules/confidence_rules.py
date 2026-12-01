from typing import Literal

from pydantic import BaseModel

from infer.schemas.invoice import InvoiceCandidate


class ConfidenceResult(BaseModel):
    rule_name: str
    status: Literal["pass", "hold"]
    reason: str


DEFAULT_CONFIDENCE_THRESHOLD = 0.85


def validate_extraction_confidence(
    invoice: InvoiceCandidate,
    threshold: float = DEFAULT_CONFIDENCE_THRESHOLD,
) -> ConfidenceResult:
    if invoice.confidence < threshold:
        return ConfidenceResult(
            rule_name="extraction_confidence",
            status="hold",
            reason=(
                f"Overall extraction confidence "
                f"{invoice.confidence:.2f} is below "
                f"the {threshold:.2f} threshold."
            ),
        )

    low_confidence_items = [
        item
        for item in invoice.line_items
        if item.confidence < threshold
    ]

    if low_confidence_items:
        return ConfidenceResult(
            rule_name="extraction_confidence",
            status="hold",
            reason=(
                f"{len(low_confidence_items)} line item(s) have "
                f"confidence below the {threshold:.2f} threshold."
            ),
        )

    return ConfidenceResult(
        rule_name="extraction_confidence",
        status="pass",
        reason=(
            f"Overall and line-item confidence meet "
            f"the {threshold:.2f} threshold."
        ),
    )