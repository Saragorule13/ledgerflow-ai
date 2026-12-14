from decimal import Decimal

from infer.rules.hsn_matching import (
    HSNCandidate,
    search_hsn,
    validate_hsn_predictions,
)
from infer.schemas.invoice import InvoiceCandidate, LineItem


def _invoice(hsn_code: str = "4802") -> InvoiceCandidate:
    return InvoiceCandidate(
        supplier_name="Sharma Traders & Co.",
        invoice_number="INV-1",
        subtotal=Decimal(100),
        tax_amount=Decimal(18),
        total_amount=Decimal(118),
        line_items=[
            LineItem(
                description="A4 copier paper",
                quantity=Decimal(1),
                unit_price=Decimal(100),
                tax_rate=Decimal(18),
                hsn_code=hsn_code,
                confidence=0.99,
            )
        ],
        confidence=0.99,
        source="sie",
    )


def test_stationery_matches_hsn_4820():
    candidates = search_hsn(
        "Office stationery bundle"
    )

    assert len(candidates) == 3
    assert candidates[0].code == "4820"
    assert candidates[0].score > 0


def test_search_respects_top_k():
    candidates = search_hsn(
        "office furniture",
        top_k=2,
    )

    assert len(candidates) == 2


def test_vector_retrieval_precedes_catalogue():
    result = validate_hsn_predictions(
        _invoice(),
        retrieve=lambda description, top_k=5: [
            HSNCandidate(
                code="4802",
                description="Uncoated writing paper",
                score=0.91,
                source="pgvector",
            )
        ],
    )

    assert result.status == "pass"
    assert result.matches[0].source == "pgvector"
    assert "vector index" in result.reason


def test_empty_vector_index_falls_back_to_catalogue():
    result = validate_hsn_predictions(_invoice(), retrieve=lambda *args: None)

    assert result.status == "pass"
    assert result.matches[0].code == "4802"