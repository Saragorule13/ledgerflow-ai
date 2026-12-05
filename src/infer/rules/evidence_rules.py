"""Check extracted values against OCR text of the document.

The vision model's self-reported confidence has been 0.95-1.0 on every run,
so it cannot tell good extractions from bad ones. This rule asks a simpler
question: do the invoice number and total actually appear in the document?
"""

import re
from decimal import Decimal, InvalidOperation

from pydantic import BaseModel

from infer.schemas.invoice import InvoiceCandidate

_AMOUNT = re.compile(r"(?<![\d.])\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|(?<![\d.])\d+(?:\.\d+)?")


class EvidenceResult(BaseModel):
    rule_name: str = "ocr_evidence"
    status: str
    reason: str


def _amounts(text: str) -> set[Decimal]:
    values = set()
    for match in _AMOUNT.findall(text):
        try:
            values.add(Decimal(match.replace(",", "")))
        except InvalidOperation:
            continue
    return values


def _compact(value: str) -> str:
    return re.sub(r"[\s\-/]", "", value).upper()


def validate_document_evidence(invoice: InvoiceCandidate, document_text: str | None) -> EvidenceResult | None:
    """Return None when no OCR text is available (the rule did not run)."""
    if not document_text:
        return None

    missing = []
    compact_text = _compact(document_text)
    if _compact(invoice.invoice_number) not in compact_text:
        missing.append(f"invoice number {invoice.invoice_number}")
    if invoice.total_amount not in _amounts(document_text):
        missing.append(f"total {invoice.total_amount}")
    if invoice.supplier_gstin and invoice.supplier_gstin.upper() not in document_text.upper():
        missing.append(f"GSTIN {invoice.supplier_gstin}")

    if missing:
        return EvidenceResult(
            status="hold",
            reason=f"Not found in the document text (SIE OCR): {', '.join(missing)}. Check the extraction against the original.",
        )
    return EvidenceResult(
        status="pass",
        reason="Invoice number, total, and GSTIN were all found in the document text (SIE OCR).",
    )
