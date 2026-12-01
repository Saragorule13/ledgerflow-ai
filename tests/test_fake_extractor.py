from datetime import datetime, timezone

from infer.adapters.fake_extractor import extract_invoice
from infer.schemas.invoice import NormalizedInput


def test_extracts_fake_invoice_candidate():
    normalized_input = NormalizedInput(
        source_type="pdf",
        filename="fake_invoice_demo.pdf",
        mime_type="application/pdf",
        storage_path="data/media/fake_invoice_demo.pdf",
        received_at=datetime.now(timezone.utc),
    )

    candidate = extract_invoice(normalized_input)

    assert candidate.supplier_name == "Sharma Traders & Co."
    assert candidate.invoice_number == "DEMO-001"
    assert candidate.supplier_gstin == "27AAAAA0000A1Z5"
    assert candidate.currency == "INR"
    assert candidate.subtotal == 1000
    assert candidate.tax_amount == 180
    assert candidate.total_amount == 1180
    assert candidate.line_items[0].hsn_code == "4820"
    assert candidate.confidence == 0.98
    assert candidate.source == "fake_fixture"