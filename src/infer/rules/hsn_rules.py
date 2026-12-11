from typing import Literal

from pydantic import BaseModel

from infer.schemas.invoice import InvoiceCandidate


class HSNRuleResult(BaseModel):
    rule_name: str
    status: Literal["pass", "hold"]
    reason: str


HSN_CATALOG = {
    "4820": {
        "description": "Registers, notebooks, stationery and similar articles",
        "allowed_tax_rates": {18},
    },
    "8544": {
        "description": "Insulated electric wire and cable",
        "allowed_tax_rates": {18},
    },
}


def validate_invoice_hsn(
    invoice: InvoiceCandidate,
) -> HSNRuleResult:
    if not invoice.line_items:
        return HSNRuleResult(
            rule_name="hsn_validation",
            status="hold",
            reason="Invoice has no line items to validate.",
        )

    for item in invoice.line_items:
        if not item.hsn_code:
            return HSNRuleResult(
                rule_name="hsn_validation",
                status="hold",
                reason=(
                    f"Missing HSN code for line item "
                    f"'{item.description}'."
                ),
            )

        hsn_record = HSN_CATALOG.get(item.hsn_code)

        if hsn_record is None:
            return HSNRuleResult(
                rule_name="hsn_validation",
                status="hold",
                reason=(
                    f"HSN code {item.hsn_code} is not present "
                    "in the demo catalog."
                ),
            )

        if int(item.tax_rate) not in hsn_record["allowed_tax_rates"]:
            return HSNRuleResult(
                rule_name="hsn_validation",
                status="hold",
                reason=(
                    f"Tax rate {item.tax_rate}% is not allowed "
                    f"for HSN {item.hsn_code}."
                ),
            )

    return HSNRuleResult(
        rule_name="hsn_validation",
        status="pass",
        reason="All line-item HSN codes and tax rates are valid.",
    )
