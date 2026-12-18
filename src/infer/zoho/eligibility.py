"""Who may be pushed to Zoho Books and which mappings are required."""

from dataclasses import dataclass, field

from infer.export_readiness import check_invoice_readiness
from infer.schemas.invoice import InvoiceCandidate
from infer.tally.gst import state_name
from infer.zoho.mapping import rate_key, tax_for_rate, zoho_place_of_supply


@dataclass
class ZohoEligibility:
    eligible: bool
    blockers: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    invoice: InvoiceCandidate | None = None

    def as_dict(self) -> dict:
        return {
            "eligible": self.eligible,
            "blockers": self.blockers,
            "warnings": self.warnings,
        }


def check_zoho_bill_eligibility(
    run: dict,
    zoho_settings: dict,
    *,
    company_gstin: str | None,
    connected: bool,
    existing_push: dict | None = None,
) -> ZohoEligibility:
    readiness = check_invoice_readiness(
        run,
        gstin_requirement="Zoho Books needs a valid supplier GSTIN for GST.",
        rcm_message=(
            "Reverse-charge (RCM) invoice: LedgerFlow does not auto-post "
            "self-assessed RCM tax. Review the tax treatment and enter this "
            "bill in Zoho Books manually."
        ),
        invoice_date_message=(
            "Invoice date is missing; Zoho Books needs it as the bill date."
        ),
    )
    blockers = list(readiness.blockers)
    warnings = list(readiness.warnings)
    invoice = readiness.invoice

    if not connected:
        blockers.append(
            "Zoho Books is not connected. Connect it in Settings → Zoho Books."
        )
    if existing_push:
        bill_number = (
            existing_push.get("bill_number")
            or existing_push.get("zoho_bill_id")
            or "unknown"
        )
        blockers.append(
            f"This invoice was already pushed to Zoho Books (bill {bill_number})."
        )

    gstin = str(company_gstin or "").strip().upper()
    if not gstin:
        blockers.append(
            "Company GSTIN is not set. Set it in Settings → Zoho Books so GST "
            "state and place of supply can be mapped."
        )
    elif state_name(gstin[:2]) is None:
        blockers.append("Company GSTIN has an invalid state code.")

    if invoice is not None:
        if not str(zoho_settings.get("purchase_account_id") or "").strip():
            blockers.append(
                "No Zoho Books purchase account is mapped. Set it in Settings → Zoho Books."
            )
        if invoice.freight_amount and not str(
            zoho_settings.get("freight_account_id") or ""
        ).strip():
            blockers.append(
                "This invoice has freight charges but no Zoho Books freight account is mapped."
            )
        if invoice.other_charges_amount and not str(
            zoho_settings.get("other_charges_account_id") or ""
        ).strip():
            blockers.append(
                "This invoice has other charges but no Zoho Books other-charges account is mapped."
            )
        if invoice.cess_amount and not str(
            zoho_settings.get("cess_account_id") or ""
        ).strip():
            blockers.append(
                "This invoice has CESS but no Zoho Books CESS account is mapped."
            )
        tax_map = zoho_settings.get("tax_map") or {}
        missing_rates = sorted(
            {
                rate_key(item.tax_rate)
                for item in invoice.line_items
                if item.tax_rate > 0 and not tax_for_rate(tax_map, item.tax_rate)
            },
            key=lambda value: float(value),
        )
        for rate in missing_rates:
            blockers.append(
                f"No Zoho Books tax is mapped for GST rate {rate}%. Set it in Settings → Zoho Books."
            )
        if not zoho_place_of_supply(
            invoice.place_of_supply,
            company_gstin or zoho_settings.get("company_gstin"),
        ):
            blockers.append(
                "Place of supply could not be mapped to a Zoho Books state code."
            )

    return ZohoEligibility(
        eligible=not blockers,
        blockers=blockers,
        warnings=warnings,
        invoice=invoice,
    )
