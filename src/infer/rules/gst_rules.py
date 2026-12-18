import re
from typing import Literal

from pydantic import BaseModel

from infer.config import get_settings
from infer.schemas.invoice import InvoiceCandidate


class GSTRuleResult(BaseModel):
    rule_name: str
    status: Literal["pass", "hold"]
    reason: str


GSTIN_PATTERN = re.compile(
    r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$"
)

DEMO_NEW_SUPPLIER_REASON = (
    "Demo mode: new supplier accepted; live GSTR-2B verification is not connected."
)
DEMO_SUPPLIER_ENVIRONMENTS = {"local", "development", "demo", "test"}


def demo_new_suppliers_allowed() -> bool:
    settings = get_settings()
    if not settings.demo_allow_new_suppliers:
        return False
    return settings.app_env.casefold() in DEMO_SUPPLIER_ENVIRONMENTS


def demo_new_supplier_bypass(
    invoice: InvoiceCandidate, allow_new_suppliers: bool | None = None
) -> bool:
    allowed = (
        demo_new_suppliers_allowed()
        if allow_new_suppliers is None
        else allow_new_suppliers
    )
    if not allowed:
        return False
    gstin = str(invoice.supplier_gstin or "").strip().upper()
    return bool(
        GSTIN_PATTERN.fullmatch(gstin) and gstin not in MOCK_GSTR_2B_GSTINS
    )

# Demo-only data. This is not a live GSTR-2B lookup.
MOCK_GSTR_2B_GSTINS = {
    "27AAAAA0000A1Z5",
    "27AABCU9603R1ZM",  # Seeded invoice/demo supplier
    "27AAJFP4821K1Z9",  # Patil Paper Mart (demo vendor)
    "27AAXCN6482B1Z7",  # NovaCraft Electricals (demo vendor)
    "27AAVCV7821L1Z8",  # Vertex Cable Systems (demo vendor)
}

# Demo-only keyword checks. These are not a complete legal ITC engine.
BLOCKED_CATEGORY_KEYWORDS = {
    "personal expense",
    "club membership",
    "gym membership",
}


def validate_gstin_format(
    invoice: InvoiceCandidate,
) -> GSTRuleResult:
    gstin = invoice.supplier_gstin

    if not gstin:
        return GSTRuleResult(
            rule_name="gstin_format",
            status="hold",
            reason="Supplier GSTIN is missing.",
        )

    if not GSTIN_PATTERN.fullmatch(gstin.upper()):
        return GSTRuleResult(
            rule_name="gstin_format",
            status="hold",
            reason=f"GSTIN format is invalid: {gstin}.",
        )

    return GSTRuleResult(
        rule_name="gstin_format",
        status="pass",
        reason="Supplier GSTIN matches the expected format.",
    )


def validate_mock_gstr_2b(
    invoice: InvoiceCandidate,
    *,
    demo_allow_new_suppliers: bool | None = None,
) -> GSTRuleResult:
    allowed = (
        demo_new_suppliers_allowed()
        if demo_allow_new_suppliers is None
        else demo_allow_new_suppliers
    )
    raw_gstin = invoice.supplier_gstin
    gstin = str(raw_gstin or "").strip().upper()

    if not gstin or not GSTIN_PATTERN.fullmatch(gstin):
        return GSTRuleResult(
            rule_name="gstr_2b_presence",
            status="hold",
            reason=(
                f"GSTIN format is invalid or missing ({raw_gstin or 'missing'}); "
                "GSTR-2B presence cannot be verified."
            ),
        )

    if gstin in MOCK_GSTR_2B_GSTINS:
        return GSTRuleResult(
            rule_name="gstr_2b_presence",
            status="pass",
            reason="Supplier invoice is present in the mock GSTR-2B dataset.",
        )

    if allowed:
        return GSTRuleResult(
            rule_name="gstr_2b_presence",
            status="pass",
            reason=DEMO_NEW_SUPPLIER_REASON,
        )

    return GSTRuleResult(
        rule_name="gstr_2b_presence",
        status="hold",
        reason=(
            "Supplier invoice is not present in the mock "
            "GSTR-2B dataset."
        ),
    )


def validate_blocked_categories(
    invoice: InvoiceCandidate,
    classifier=None,
) -> GSTRuleResult:
    """Hold invoices whose line items may be blocked ITC.

    Keywords are checked first. ``classifier(description)`` may return
    ``(label, score)`` for a likely section 17(5) category, or None.
    """
    for item in invoice.line_items:
        description = item.description.lower()

        for keyword in BLOCKED_CATEGORY_KEYWORDS:
            if keyword in description:
                return GSTRuleResult(
                    rule_name="blocked_category",
                    status="hold",
                    reason=(
                        f"Line item '{item.description}' matches "
                        f"demo blocked category '{keyword}'."
                    ),
                )

    if classifier is not None:
        for item in invoice.line_items:
            flagged = classifier(item.description)
            if flagged is not None:
                label, score = flagged
                return GSTRuleResult(
                    rule_name="blocked_category",
                    status="hold",
                    reason=(
                        f"Line item '{item.description}' looks like '{label}' "
                        f"({score:.0%} by SIE classification), which may be blocked ITC "
                        "under section 17(5). Review before claiming credit."
                    ),
                )
        return GSTRuleResult(
            rule_name="blocked_category",
            status="pass",
            reason="No blocked-ITC keywords or SIE-classified blocked categories were detected.",
        )

    return GSTRuleResult(
        rule_name="blocked_category",
        status="pass",
        reason="No demo blocked-category keywords were detected.",
    )
