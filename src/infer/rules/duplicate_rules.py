from typing import Literal

from pydantic import BaseModel

from infer.schemas.invoice import InvoiceCandidate


class ExistingInvoice(BaseModel):
    supplier_name: str
    invoice_number: str


class DuplicateResult(BaseModel):
    rule_name: str
    status: Literal["pass", "hold"]
    reason: str


def validate_duplicate_invoice(
    invoice: InvoiceCandidate,
    existing_invoices: list[ExistingInvoice],
) -> DuplicateResult:
    supplier = invoice.supplier_name.casefold().strip()
    invoice_number = invoice.invoice_number.casefold().strip()

    duplicate = next(
        (
            existing
            for existing in existing_invoices
            if existing.supplier_name.casefold().strip() == supplier
            and existing.invoice_number.casefold().strip() == invoice_number
        ),
        None,
    )

    if duplicate is not None:
        return DuplicateResult(
            rule_name="duplicate_invoice",
            status="hold",
            reason=(
                f"Invoice {invoice.invoice_number} from "
                f"{invoice.supplier_name} already exists."
            ),
        )

    return DuplicateResult(
        rule_name="duplicate_invoice",
        status="pass",
        reason="No matching supplier and invoice number were found.",
    )
