"""Deterministic vendor reports for the owner.

All money comes from persisted invoice/payment rows. The pure builder accepts
plain dicts so period boundaries, GST split, and ageing can be tested without
a database; the service entry point only loads the four datasets.
"""

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from infer.chat_text import say
from infer.database import (
    get_open_invoices_as_of,
    get_tally_settings,
    list_approval_runs_between,
    list_payments_between,
    list_posted_invoices_between,
)
from infer.tally.mapping import supplier_key

REPORT_TIMEZONE = ZoneInfo("Asia/Kolkata")
REPORT_PERIODS = ("weekly", "monthly", "yearly")
SETTLED_PAYMENT_STATUSES = {"matched", "partial", "overpaid"}
PERIOD_ALIASES = {
    "week": "weekly",
    "weekly": "weekly",
    "month": "monthly",
    "monthly": "monthly",
    "year": "yearly",
    "yearly": "yearly",
    "annual": "yearly",
}


@dataclass(frozen=True)
class ReportWindow:
    key: str
    label: str
    start: date
    end: date
    fy_label: str | None = None

    def as_dict(self) -> dict:
        return {
            "key": self.key,
            "label": self.label,
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
            "fy": self.fy_label,
        }


def report_today() -> date:
    return datetime.now(REPORT_TIMEZONE).date()


def normalize_period(value: str | None) -> str:
    key = (value or "monthly").strip().lower()
    key = PERIOD_ALIASES.get(key, key)
    if key not in REPORT_PERIODS:
        raise ValueError("period must be weekly, monthly, or yearly")
    return key


def period_window(period: str, as_of: date | None = None) -> ReportWindow:
    as_of = as_of or report_today()
    key = normalize_period(period)
    if key == "weekly":
        start = as_of - timedelta(days=as_of.weekday())
        label = "This week"
        fy_label = None
    elif key == "monthly":
        start = as_of.replace(day=1)
        label = "This month"
        fy_label = None
    else:
        start_year = as_of.year if as_of.month >= 4 else as_of.year - 1
        start = date(start_year, 4, 1)
        fy_label = f"FY {start_year}-{str(start_year + 1)[-2:]}"
        label = fy_label
    return ReportWindow(key=key, label=label, start=start, end=as_of, fy_label=fy_label)


def parse_report_period(text: str) -> str | None:
    """Recognize an explicit report request with a week/month/year word.

    A period word alone is not enough: "this month" stays a normal chat
    question, while "monthly report" or "is mahine ka hisaab" is a report.
    """
    normalized = (text or "").casefold()
    report_words = (
        "report",
        "summary",
        "statement",
        "hisab",
        "hisaab",
        "रिपोर्ट",
        "हिसाब",
    )
    if not any(word in normalized for word in report_words):
        return None

    tokens = set(re.findall(r"[a-z0-9]+", normalized))
    if tokens & {"week", "weekly", "hafta", "hafte"} or any(
        word in normalized for word in ("साप्ताहिक", "हफ्ते", "हफ्ता")
    ):
        return "weekly"
    if tokens & {"month", "monthly", "mahina", "mahine"} or any(
        word in normalized for word in ("मासिक", "महीने", "महीना")
    ):
        return "monthly"
    if tokens & {"year", "yearly", "annual", "saal", "varsh"} or any(
        word in normalized for word in ("वार्षिक", "साल", "वर्ष")
    ):
        return "yearly"
    return None


def _decimal(value) -> Decimal:
    if value is None or value == "":
        return Decimal(0)
    try:
        cleaned = str(value).replace(",", "").replace("₹", "").replace("INR", "").strip()
        return Decimal(cleaned or "0")
    except (InvalidOperation, ValueError):
        return Decimal(0)


def _money(value) -> str:
    return f"{_decimal(value).quantize(Decimal('0.01')):.2f}"


def _candidate(row: dict) -> dict:
    return row.get("candidate") or row.get("raw_json") or {}


def _vendor_name(candidate: dict) -> str:
    return str(
        candidate.get("supplier_name")
        or candidate.get("supplier")
        or "Unknown vendor"
    ).strip() or "Unknown vendor"


def _vendor_key(name: str) -> str:
    return supplier_key(name) or name.casefold()


def _as_date(value) -> date | None:
    if isinstance(value, date):
        return value
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _taxable_value(candidate: dict, total: Decimal) -> Decimal:
    subtotal = candidate.get("subtotal")
    if subtotal is None:
        return total - _decimal(candidate.get("tax_amount")) - _decimal(candidate.get("cess_amount"))
    return (
        _decimal(subtotal)
        - _decimal(candidate.get("discount_amount"))
        + _decimal(candidate.get("freight_amount"))
        + _decimal(candidate.get("other_charges_amount"))
    )


def _split_tax(
    tax: Decimal, supplier_gstin: str | None, company_gstin: str | None
) -> tuple[bool | None, Decimal, Decimal, Decimal]:
    """Return (intra_state, cgst, sgst, igst); None means unclassified."""
    supplier_state = (supplier_gstin or "")[:2]
    company_state = (company_gstin or "")[:2]
    if not supplier_state.isdigit() or not company_state.isdigit():
        return None, Decimal(0), Decimal(0), Decimal(0)
    if supplier_state == company_state:
        cgst = (tax / 2).quantize(Decimal("0.01"))
        return True, cgst, tax - cgst, Decimal(0)
    return False, Decimal(0), Decimal(0), tax


def _ensure_vendor(vendors: dict[str, dict], name: str, gstin: str | None = None) -> dict:
    key = _vendor_key(name)
    vendor = vendors.get(key)
    if vendor is None:
        vendor = {
            "key": key,
            "name": name,
            "gstin": gstin,
            "invoice_count": 0,
            "purchase_total": Decimal(0),
            "taxable_value": Decimal(0),
            "tax_amount": Decimal(0),
            "cess_amount": Decimal(0),
            "payments_received": Decimal(0),
            "payment_count": 0,
            "unmatched_payments": 0,
            "outstanding": Decimal(0),
            "due_invoices": 0,
            "oldest_due_days": 0,
            "held": 0,
            "pending": 0,
            "pending_value": Decimal(0),
            "last_activity": None,
        }
        vendors[key] = vendor
    if vendor.get("gstin") is None and gstin:
        vendor["gstin"] = gstin
    return vendor


def _touch(vendor: dict, at: str | None) -> None:
    if not at:
        return
    current = vendor.get("last_activity")
    if current is None or str(at) > str(current):
        vendor["last_activity"] = at


def build_vendor_report(
    window: ReportWindow,
    invoices: list[dict],
    payments: list[dict],
    open_invoices: list[dict],
    approvals: list[dict],
    company_gstin: str | None,
    *,
    as_of: date | None = None,
    generated_at: datetime | None = None,
) -> dict:
    as_of = as_of or window.end
    vendors: dict[str, dict] = {}
    invoice_vendor_by_number: dict[str, str] = {}
    warnings: list[str] = []

    totals = {
        "invoice_count": 0,
        "purchase_total": Decimal(0),
        "taxable_value": Decimal(0),
        "tax_amount": Decimal(0),
        "cess_amount": Decimal(0),
        "payments_received": Decimal(0),
        "payment_count": 0,
        "unmatched_payments": 0,
        "unmatched_amount": Decimal(0),
        "outstanding": Decimal(0),
        "open_invoices": 0,
        "overdue_amount": Decimal(0),
        "overdue_invoices": 0,
        "held": 0,
        "pending": 0,
    }
    gst = {
        "cgst": Decimal(0),
        "sgst": Decimal(0),
        "igst": Decimal(0),
        "unclassified": Decimal(0),
    }
    ageing = {
        "current_0_30": Decimal(0),
        "days_31_60": Decimal(0),
        "days_61_90": Decimal(0),
        "days_90_plus": Decimal(0),
    }

    for row in invoices:
        candidate = _candidate(row)
        name = _vendor_name(candidate)
        vendor = _ensure_vendor(vendors, name, candidate.get("supplier_gstin"))
        total = _decimal(row.get("total_amount") or candidate.get("total_amount"))
        tax = _decimal(candidate.get("tax_amount"))
        cess = _decimal(candidate.get("cess_amount"))
        taxable = _taxable_value(candidate, total)

        vendor["invoice_count"] += 1
        vendor["purchase_total"] += total
        vendor["taxable_value"] += taxable
        vendor["tax_amount"] += tax
        vendor["cess_amount"] += cess
        _touch(vendor, row.get("invoice_date") or row.get("created_at"))

        totals["invoice_count"] += 1
        totals["purchase_total"] += total
        totals["taxable_value"] += taxable
        totals["tax_amount"] += tax
        totals["cess_amount"] += cess

        intra, cgst, sgst, igst = _split_tax(
            tax, candidate.get("supplier_gstin"), company_gstin
        )
        if intra is None:
            gst["unclassified"] += tax
            if not (company_gstin or "")[:2].isdigit():
                message = (
                    "Company GSTIN is not set, so GST is shown as unclassified. "
                    "Set it in Settings → TallyPrime to split CGST/SGST and IGST."
                )
            else:
                message = (
                    "Some invoices have no valid supplier GSTIN, so their GST is "
                    "shown as unclassified."
                )
            if message not in warnings:
                warnings.append(message)
        elif intra:
            gst["cgst"] += cgst
            gst["sgst"] += sgst
        else:
            gst["igst"] += igst

        if row.get("invoice_number"):
            invoice_vendor_by_number[str(row["invoice_number"]).upper()] = vendor["key"]

    for payment in payments:
        amount = _decimal(payment.get("amount"))
        matched_key = invoice_vendor_by_number.get(
            str(payment.get("matched_invoice_number") or "").upper()
        )
        name = str(payment.get("matched_supplier") or payment.get("payer_name") or "Unknown payer")
        key = matched_key or _vendor_key(name)
        vendor = vendors.get(key)
        if vendor is None:
            vendor = _ensure_vendor(vendors, name)
        vendor["payments_received"] += amount
        vendor["payment_count"] += 1
        _touch(vendor, payment.get("transaction_date"))

        totals["payments_received"] += amount
        totals["payment_count"] += 1
        if payment.get("match_status") not in SETTLED_PAYMENT_STATUSES:
            vendor["unmatched_payments"] += 1
            totals["unmatched_payments"] += 1
            totals["unmatched_amount"] += amount

    for row in open_invoices:
        candidate = _candidate(row)
        name = _vendor_name(candidate)
        vendor = _ensure_vendor(vendors, name, candidate.get("supplier_gstin"))
        total = _decimal(row.get("total_amount") or candidate.get("total_amount"))
        paid = _decimal(row.get("amount_paid"))
        balance = max(total - paid, Decimal(0))
        if balance <= 0:
            continue

        invoice_date = _as_date(row.get("invoice_date")) or as_of
        age_days = max((as_of - invoice_date).days, 0)
        vendor["outstanding"] += balance
        vendor["due_invoices"] += 1
        vendor["oldest_due_days"] = max(vendor["oldest_due_days"], age_days)
        totals["outstanding"] += balance
        totals["open_invoices"] += 1

        if age_days <= 30:
            ageing["current_0_30"] += balance
        elif age_days <= 60:
            ageing["days_31_60"] += balance
        elif age_days <= 90:
            ageing["days_61_90"] += balance
        else:
            ageing["days_90_plus"] += balance
        if age_days > 30:
            totals["overdue_amount"] += balance
            totals["overdue_invoices"] += 1

    for run in approvals:
        candidate = _candidate(run)
        name = _vendor_name(candidate)
        vendor = _ensure_vendor(vendors, name, candidate.get("supplier_gstin"))
        status = run.get("status")
        if status == "held":
            vendor["held"] += 1
            totals["held"] += 1
        elif status == "needs_approval":
            vendor["pending"] += 1
            totals["pending"] += 1
        vendor["pending_value"] += _decimal(candidate.get("total_amount"))
        _touch(vendor, run.get("created_at"))

    vendor_rows = sorted(
        vendors.values(),
        key=lambda item: (-item["purchase_total"], -item["outstanding"], item["name"].casefold()),
    )
    for vendor in vendor_rows:
        for field in (
            "purchase_total",
            "taxable_value",
            "tax_amount",
            "cess_amount",
            "payments_received",
            "outstanding",
            "pending_value",
        ):
            vendor[field] = _money(vendor[field])

    totals_out = {
        key: (_money(value) if isinstance(value, Decimal) else value)
        for key, value in totals.items()
    }
    gst_out = {key: _money(value) for key, value in gst.items()}
    ageing_out = {key: _money(value) for key, value in ageing.items()}

    return {
        "period": window.as_dict(),
        "as_of": as_of.isoformat(),
        "generated_at": (generated_at or datetime.now(REPORT_TIMEZONE)).isoformat(
            timespec="seconds"
        ),
        "totals": totals_out,
        "gst": gst_out,
        "ageing": ageing_out,
        "vendors": vendor_rows,
        "warnings": warnings,
    }


def generate_vendor_report(period: str, as_of: date | None = None) -> dict:
    day = as_of or report_today()
    window = period_window(period, day)
    company_gstin = (get_tally_settings() or {}).get("company_gstin")
    report = build_vendor_report(
        window,
        list_posted_invoices_between(window.start, window.end),
        list_payments_between(window.start, window.end),
        get_open_invoices_as_of(day),
        list_approval_runs_between(window.start, window.end),
        company_gstin,
        as_of=day,
    )
    from infer.payables import generate_payables_report

    report["payables"] = generate_payables_report(as_of=day)
    return report


def _format_inr(value) -> str:
    amount = _decimal(value)
    sign = "-" if amount < 0 else ""
    whole, fraction = f"{abs(amount):.2f}".split(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join(groups + [tail])
    return f"{sign}₹{whole}.{fraction}"


def _date_text(value: str | None) -> str:
    parsed = _as_date(value)
    return parsed.strftime("%d %b %Y") if parsed else "—"


def report_text(report: dict, language: str) -> str:
    period = report["period"]
    totals = report["totals"]
    gst = report["gst"]
    ageing = report["ageing"]
    vendors = report["vendors"]
    period_label = say(
        language,
        f"report_period_{period['key']}",
        fy=period.get("fy") or "",
    )

    if not (
        totals["invoice_count"]
        or totals["payment_count"]
        or totals["open_invoices"]
        or totals["held"]
        or totals["pending"]
    ):
        return say(
            language,
            "report_no_activity",
            period=period_label,
            start=_date_text(period["start"]),
            end=_date_text(period["end"]),
        )

    gst_text = (
        f"CGST {_format_inr(gst['cgst'])} · SGST {_format_inr(gst['sgst'])} · "
        f"IGST {_format_inr(gst['igst'])}"
    )
    if _decimal(gst["unclassified"]):
        gst_text += f" · Unclassified {_format_inr(gst['unclassified'])}"

    lines = [
        say(
            language,
            "report_header",
            period=period_label,
            start=_date_text(period["start"]),
            end=_date_text(period["end"]),
        ),
        say(
            language,
            "report_totals",
            purchases=_format_inr(totals["purchase_total"]),
            invoices=totals["invoice_count"],
            payments=_format_inr(totals["payments_received"]),
            outstanding=_format_inr(totals["outstanding"]),
            overdue=_format_inr(totals["overdue_amount"]),
        ),
        say(language, "report_gst", gst=gst_text),
        say(
            language,
            "report_ageing",
            current=_format_inr(ageing["current_0_30"]),
            days31=_format_inr(ageing["days_31_60"]),
            days61=_format_inr(ageing["days_61_90"]),
            days90=_format_inr(ageing["days_90_plus"]),
        ),
    ]

    top = sorted(
        vendors,
        key=lambda item: (-_decimal(item["purchase_total"]), -_decimal(item["outstanding"])),
    )[:5]
    if top:
        vendor_lines = []
        for rank, vendor in enumerate(top, start=1):
            vendor_lines.append(
                say(
                    language,
                    "report_vendor_line",
                    rank=rank,
                    name=vendor["name"],
                    purchases=_format_inr(vendor["purchase_total"]),
                    bills=vendor["invoice_count"],
                    due=_format_inr(vendor["outstanding"]),
                )
            )
        lines.append(say(language, "report_top_vendors", vendors="\n".join(vendor_lines)))
    lines.append(say(language, "report_footer"))
    return "\n\n".join(lines)
