"""Ledger mapping for TallyPrime Export.

Every ledger name in a voucher must already exist in the accountant's
TallyPrime company, so names are never guessed. Each value is either
configured (company settings or a supplier override) or a default that is
labelled as a default and shown to the user before export.

Tax ledger names may contain ``{rate}``, which becomes the component rate,
e.g. "CGST {rate}%" -> "CGST 9%".
"""

import re
from dataclasses import asdict, dataclass

DEFAULTS = {
    "voucher_type": "Purchase",
    "purchase_ledger": "Purchase",
    "cgst_ledger": "CGST {rate}%",
    "sgst_ledger": "SGST {rate}%",
    "igst_ledger": "IGST {rate}%",
    "round_off_ledger": "Round Off",
    "bank_ledger": "Bank Account",
    "cash_ledger": "Cash",
    "discount_ledger": "Discount",
    "freight_ledger": "Freight",
    "other_charges_ledger": "Other Charges",
    "cess_ledger": "Cess",
}

LEDGER_FIELDS = (
    "voucher_type",
    "purchase_ledger",
    "cgst_ledger",
    "sgst_ledger",
    "igst_ledger",
    "round_off_ledger",
    "bank_ledger",
    "cash_ledger",
    "discount_ledger",
    "freight_ledger",
    "other_charges_ledger",
    "cess_ledger",
)


@dataclass(frozen=True)
class MappedValue:
    value: str | None
    source: str  # "supplier", "company", "default", or "missing"

    @property
    def is_default(self) -> bool:
        return self.source == "default"


@dataclass(frozen=True)
class LedgerMapping:
    company_name: MappedValue
    company_gstin: MappedValue
    supplier_ledger: MappedValue
    voucher_type: MappedValue
    purchase_ledger: MappedValue
    cgst_ledger: MappedValue
    sgst_ledger: MappedValue
    igst_ledger: MappedValue
    round_off_ledger: MappedValue
    bank_ledger: MappedValue
    cash_ledger: MappedValue
    discount_ledger: MappedValue
    freight_ledger: MappedValue
    other_charges_ledger: MappedValue
    cess_ledger: MappedValue

    def defaults_used(self) -> list[str]:
        return [name for name, value in self.items() if value.is_default]

    def items(self):
        return [(name, getattr(self, name)) for name in self.__dataclass_fields__]

    def as_dict(self) -> dict:
        return {name: asdict(value) | {"is_default": value.is_default} for name, value in self.items()}


def supplier_key(name: str) -> str:
    """Normalised key so "Sharma Traders & Co." and "sharma traders and co" match."""
    return " ".join(re.sub(r"[^a-z0-9]+", " ", name.lower().replace("&", " and ")).split())


def _clean(value) -> str | None:
    text = str(value).strip() if value is not None else ""
    return text or None


def resolve_mapping(settings: dict | None, supplier: dict | None, supplier_name: str) -> LedgerMapping:
    settings = settings or {}
    supplier = supplier or {}

    def company_or_default(field: str) -> MappedValue:
        configured = _clean(settings.get(field))
        if configured:
            return MappedValue(configured, "company")
        return MappedValue(DEFAULTS[field], "default")

    supplier_ledger = _clean(supplier.get("supplier_ledger"))
    supplier_purchase = _clean(supplier.get("purchase_ledger"))
    company_name = _clean(settings.get("company_name"))
    company_gstin = _clean(settings.get("company_gstin"))

    return LedgerMapping(
        company_name=MappedValue(company_name, "company" if company_name else "missing"),
        company_gstin=MappedValue(company_gstin.upper() if company_gstin else None, "company" if company_gstin else "missing"),
        supplier_ledger=(
            MappedValue(supplier_ledger, "supplier")
            if supplier_ledger
            else MappedValue(supplier_name.strip() or None, "default" if supplier_name.strip() else "missing")
        ),
        voucher_type=company_or_default("voucher_type"),
        purchase_ledger=MappedValue(supplier_purchase, "supplier") if supplier_purchase else company_or_default("purchase_ledger"),
        cgst_ledger=company_or_default("cgst_ledger"),
        sgst_ledger=company_or_default("sgst_ledger"),
        igst_ledger=company_or_default("igst_ledger"),
        round_off_ledger=company_or_default("round_off_ledger"),
        bank_ledger=company_or_default("bank_ledger"),
        cash_ledger=company_or_default("cash_ledger"),
        discount_ledger=company_or_default("discount_ledger"),
        freight_ledger=company_or_default("freight_ledger"),
        other_charges_ledger=company_or_default("other_charges_ledger"),
        cess_ledger=company_or_default("cess_ledger"),
    )


def tax_ledger_name(template: str, rate) -> str:
    rate_text = f"{rate:f}".rstrip("0").rstrip(".") if hasattr(rate, "is_finite") else str(rate)
    return template.replace("{rate}", rate_text)
