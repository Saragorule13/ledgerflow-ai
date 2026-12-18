"""Vendor payables: payments made, invoice allocations, due dates, and ageing.

These are payments the business makes to suppliers (cash, bank, UPI, cheque),
distinct from incoming customer receipts in ``payments``.
"""

import re
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from infer.chat_text import say
from infer.database import (
    VendorPaymentConflict,
    create_vendor_payment_record,
    get_posted_invoice_by_id,
    get_posted_invoice_by_number,
    get_vendor_credit_terms,
    list_vendor_payable_invoices,
)
from infer.dialogue import parse_confirmation
from infer.reminders import invoice_number_from_text
from infer.tally.mapping import supplier_key

REPORT_TZ = ZoneInfo("Asia/Kolkata")
DEFAULT_CREDIT_DAYS = 30
PAYMENT_MODES = {"cash", "bank", "upi", "cheque", "other"}
AGE_KEYS = (
    "not_due",
    "days_1_30",
    "days_31_60",
    "days_61_90",
    "days_90_plus",
)


class VendorPaymentError(ValueError):
    pass


def payables_today() -> date:
    return datetime.now(REPORT_TZ).date()


def _decimal(value) -> Decimal:
    if value is None or value == "":
        return Decimal(0)
    try:
        return Decimal(str(value).replace(",", "").replace("₹", "").strip() or "0")
    except (InvalidOperation, ValueError):
        return Decimal(0)


def _money(value) -> str:
    return f"{_decimal(value).quantize(Decimal('0.01')):.2f}"


def _format_inr(value) -> str:
    amount = _decimal(value)
    whole, fraction = f"{abs(amount):.2f}".split(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join([*groups, tail])
    return f"{'−' if amount < 0 else ''}₹{whole}.{fraction}"


def _candidate(row: dict) -> dict:
    return row.get("candidate") or row.get("raw_json") or {}


def _vendor_name(candidate: dict) -> str:
    return str(
        candidate.get("supplier_name")
        or candidate.get("supplier")
        or "Unknown vendor"
    ).strip() or "Unknown vendor"


def _as_date(value) -> date | None:
    if isinstance(value, date):
        return value
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _credit_days(terms: dict[str, dict], key: str) -> int:
    item = terms.get(key)
    return int(item["credit_days"]) if item else DEFAULT_CREDIT_DAYS


def invoice_due_date(row: dict, terms: dict[str, dict]) -> date:
    explicit = _as_date(row.get("due_date"))
    if explicit:
        return explicit
    invoice_date = _as_date(row.get("invoice_date")) or payables_today()
    key = supplier_key(_vendor_name(_candidate(row)))
    return invoice_date + timedelta(days=_credit_days(terms, key))


def build_payables_report(
    invoices: list[dict],
    terms: list[dict] | dict[str, dict],
    as_of: date | None = None,
    *,
    generated_at: datetime | None = None,
) -> dict:
    as_of = as_of or payables_today()
    term_map = terms if isinstance(terms, dict) else {
        item["supplier_key"]: item for item in terms
    }
    vendors: dict[str, dict] = {}
    bills: list[dict] = []
    totals = {
        "invoice_count": 0,
        "billed": Decimal(0),
        "paid": Decimal(0),
        "outstanding": Decimal(0),
        "overdue_amount": Decimal(0),
        "overdue_invoices": 0,
        "open_invoices": 0,
        "not_due": Decimal(0),
    }
    ageing = {key: Decimal(0) for key in AGE_KEYS}

    for row in invoices:
        candidate = _candidate(row)
        name = _vendor_name(candidate)
        key = supplier_key(name) or name.casefold()
        total = _decimal(row.get("total_amount") or candidate.get("total_amount"))
        paid = _decimal(row.get("amount_paid"))
        balance = max(total - paid, Decimal(0))
        due = invoice_due_date(row, term_map)
        invoice_date = _as_date(row.get("invoice_date")) or due
        days_overdue = max((as_of - due).days, 0)
        status = "paid" if balance <= 0 else ("partial" if paid > 0 else "unpaid")

        vendor = vendors.get(key)
        if vendor is None:
            vendor = {
                "key": key,
                "name": name,
                "gstin": candidate.get("supplier_gstin"),
                "invoice_count": 0,
                "billed": Decimal(0),
                "paid": Decimal(0),
                "outstanding": Decimal(0),
                "overdue_amount": Decimal(0),
                "open_invoices": 0,
                "oldest_due_days": 0,
                "next_due_date": None,
            }
            vendors[key] = vendor
        vendor["invoice_count"] += 1
        vendor["billed"] += total
        vendor["paid"] += paid
        vendor["outstanding"] += balance
        if candidate.get("supplier_gstin") and not vendor.get("gstin"):
            vendor["gstin"] = candidate.get("supplier_gstin")

        totals["invoice_count"] += 1
        totals["billed"] += total
        totals["paid"] += paid
        totals["outstanding"] += balance

        if balance <= 0:
            continue

        totals["open_invoices"] += 1
        vendor["open_invoices"] += 1
        if days_overdue > 0:
            totals["overdue_amount"] += balance
            totals["overdue_invoices"] += 1
            vendor["overdue_amount"] += balance
            vendor["oldest_due_days"] = max(vendor["oldest_due_days"], days_overdue)
            if days_overdue <= 30:
                bucket = "days_1_30"
            elif days_overdue <= 60:
                bucket = "days_31_60"
            elif days_overdue <= 90:
                bucket = "days_61_90"
            else:
                bucket = "days_90_plus"
        else:
            bucket = "not_due"
            totals["not_due"] += balance
        ageing[bucket] += balance
        if due >= as_of:
            next_due = vendor["next_due_date"]
            if next_due is None or due < next_due:
                vendor["next_due_date"] = due

        bills.append(
            {
                "invoice_id": row.get("invoice_id"),
                "invoice_number": row.get("invoice_number"),
                "supplier_key": key,
                "supplier_name": name,
                "supplier_gstin": candidate.get("supplier_gstin"),
                "invoice_date": invoice_date.isoformat(),
                "due_date": due.isoformat(),
                "credit_days": _credit_days(term_map, key),
                "total_amount": _money(total),
                "amount_paid": _money(paid),
                "balance": _money(balance),
                "status": status,
                "days_overdue": days_overdue,
                "overdue": days_overdue > 0,
            }
        )

    vendor_rows = []
    for vendor in sorted(
        vendors.values(),
        key=lambda item: (-item["outstanding"], item["name"].casefold()),
    ):
        vendor["billed"] = _money(vendor["billed"])
        vendor["paid"] = _money(vendor["paid"])
        vendor["outstanding"] = _money(vendor["outstanding"])
        vendor["overdue_amount"] = _money(vendor["overdue_amount"])
        vendor["next_due_date"] = (
            vendor["next_due_date"].isoformat() if vendor["next_due_date"] else None
        )
        vendor_rows.append(vendor)

    bills.sort(key=lambda item: (-int(item["overdue"]), item["due_date"], item["invoice_number"] or ""))
    return {
        "as_of": as_of.isoformat(),
        "generated_at": (generated_at or datetime.now(REPORT_TZ)).isoformat(
            timespec="seconds"
        ),
        "totals": {
            key: (_money(value) if isinstance(value, Decimal) else value)
            for key, value in totals.items()
        },
        "ageing": {key: _money(value) for key, value in ageing.items()},
        "vendors": vendor_rows,
        "bills": bills,
        "credit_terms": list(term_map.values()),
    }


def generate_payables_report(as_of: date | None = None) -> dict:
    day = as_of or payables_today()
    return build_payables_report(
        list_vendor_payable_invoices(day),
        get_vendor_credit_terms(),
        day,
    )


def _normalise_mode(value: str | None) -> str:
    mode = (value or "bank").strip().lower()
    if mode in {"gpay", "phonepe", "paytm"}:
        return "upi"
    if mode in {"check", "cheque"}:
        return "cheque"
    if mode in {"neft", "imps", "transfer", "rtgs"}:
        return "bank"
    if mode not in PAYMENT_MODES:
        raise VendorPaymentError("mode must be cash, bank, upi, cheque, or other")
    return mode


def _invoice_balance(row: dict) -> tuple[Decimal, Decimal, Decimal]:
    total = _decimal(row.get("total_amount"))
    paid = _decimal(row.get("amount_paid"))
    return total, paid, max(total - paid, Decimal(0))


def record_vendor_payment(
    *,
    supplier_name: str | None = None,
    amount,
    payment_date: str | date | None = None,
    mode: str = "bank",
    reference: str | None = None,
    narration: str = "",
    invoice_id: int | None = None,
    invoice_number: str | None = None,
    allocations: list[dict] | None = None,
    source: str = "dashboard",
    created_by: str = "dashboard_operator",
) -> dict:
    """Validate and store a payment made to a supplier."""
    amount_value = _decimal(amount)
    if amount_value <= 0:
        raise VendorPaymentError("Payment amount must be greater than zero.")
    mode_value = _normalise_mode(mode)
    day = _as_date(payment_date) or payables_today()
    if day > payables_today():
        raise VendorPaymentError("Payment date cannot be in the future.")

    resolved_allocations: list[dict] = []
    seen_invoices: set[int] = set()

    def add_allocation(row: dict | None, requested: Decimal | None) -> None:
        if row is None:
            raise VendorPaymentError("The selected invoice does not exist.")
        invoice_pk = int(row["invoice_id"])
        if invoice_pk in seen_invoices:
            raise VendorPaymentError("The same invoice was allocated twice.")
        seen_invoices.add(invoice_pk)
        derived_name = _vendor_name(_candidate(row))
        row_supplier_key = supplier_key(derived_name) or str(derived_name).casefold()
        if supplier_name and (
            (supplier_key(supplier_name) or supplier_name.casefold())
            != row_supplier_key
        ):
            raise VendorPaymentError(
                "The payment supplier does not match the selected invoice's supplier."
            )
        _, _, balance = _invoice_balance(row)
        if balance <= 0:
            raise VendorPaymentError(
                f"Invoice {row['invoice_number']} is already paid in full."
            )
        allocation_amount = min(requested, balance) if requested is not None else min(amount_value, balance)
        if allocation_amount <= 0:
            raise VendorPaymentError("Allocation amount must be greater than zero.")
        resolved_allocations.append(
            {
                "invoice_id": invoice_pk,
                "invoice_number": row.get("invoice_number"),
                "amount": allocation_amount,
                "_supplier_key": row_supplier_key,
                "_supplier_name": derived_name,
            }
        )

    if allocations:
        for requested in allocations:
            row = (
                get_posted_invoice_by_id(int(requested["invoice_id"]))
                if requested.get("invoice_id") is not None
                else get_posted_invoice_by_number(str(requested.get("invoice_number") or ""))
            )
            add_allocation(row, _decimal(requested.get("amount")) if requested.get("amount") is not None else None)
    elif invoice_id is not None or invoice_number:
        row = (
            get_posted_invoice_by_id(invoice_id)
            if invoice_id is not None
            else get_posted_invoice_by_number(str(invoice_number))
        )
        add_allocation(row, None)

    if resolved_allocations:
        supplier_keys = {item["_supplier_key"] for item in resolved_allocations}
        if len(supplier_keys) > 1:
            raise VendorPaymentError(
                "All allocated invoices must belong to the same supplier."
            )
        supplier_name = resolved_allocations[0]["_supplier_name"]
    if not supplier_name:
        raise VendorPaymentError("Supplier name is required.")

    total_allocated = sum((item["amount"] for item in resolved_allocations), Decimal(0))
    if total_allocated > amount_value:
        raise VendorPaymentError(
            "Allocated amount cannot exceed the payment amount."
        )

    key = supplier_key(supplier_name) or supplier_name.casefold()
    clean_allocations = [
        {
            "invoice_id": item["invoice_id"],
            "invoice_number": item["invoice_number"],
            "amount": item["amount"],
        }
        for item in resolved_allocations
    ]
    try:
        payment = create_vendor_payment_record(
            payment_date=day,
            supplier_key=key,
            supplier_name=supplier_name.strip(),
            amount=amount_value,
            mode=mode_value,
            reference=(reference or "").strip() or None,
            narration=(narration or "").strip(),
            allocations=clean_allocations,
            source=source,
            created_by=created_by,
        )
    except VendorPaymentConflict as error:
        raise VendorPaymentError(str(error)) from error
    return payment


def parse_payment_command(text: str) -> dict:
    """Parse a WhatsApp-style 'mark paid' message."""
    raw = (text or "").strip()
    invoice_number = invoice_number_from_text(raw)
    cleaned = raw.upper().replace(invoice_number, " ") if invoice_number else raw.upper()
    amount_match = re.search(
        r"(?:₹|RS\.?|INR)?\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)", cleaned
    )
    amount = _decimal(amount_match.group(1)) if amount_match else None
    lowered = raw.casefold()
    if any(word in lowered for word in ("cash", "नकद")):
        mode = "cash"
    elif any(word in lowered for word in ("cheque", "check")):
        mode = "cheque"
    elif any(word in lowered for word in ("upi", "gpay", "phonepe", "paytm")):
        mode = "upi"
    else:
        mode = "bank"
    reference_match = re.search(
        r"\b(?:(?:UTR|RRN|TXN)[A-Z0-9-]{1,}|REF[A-Z0-9-]{2,})\b",
        raw,
        re.IGNORECASE,
    )
    keyword_match = re.search(
        r"\b(?:ref|utr|txn|transaction)\s*[:#-]?\s*([A-Za-z0-9-]{4,})\b",
        raw,
        re.IGNORECASE,
    )
    reference = (
        reference_match.group(0)
        if reference_match
        else keyword_match.group(1)
        if keyword_match
        else None
    )
    return {
        "invoice_number": invoice_number,
        "amount": amount,
        "mode": mode,
        "reference": reference,
    }


GUIDED_PAYMENT_TRIGGERS = (
    "record payment",
    "record a payment",
    "record vendor payment",
    "log payment",
    "add payment",
    "pay vendor",
    "pay supplier",
    "vendor payment",
    "payment record",
    "vendor ko payment",
    "payment karni hai",
    "payment karna hai",
)
_FULL_AMOUNT = re.compile(r"\b(?:full|pura|poora|puri|balance)\b")
_ACCOUNT_WORDS = {"account", "on account", "onaccount", "on-account", "advance", "advance payment"}


def is_guided_payment_request(text: str) -> bool:
    normalized = (text or "").casefold()
    if invoice_number_from_text(text):
        return False
    return any(phrase in normalized for phrase in GUIDED_PAYMENT_TRIGGERS)


def _flow_cancelled(text: str) -> bool:
    cleaned = re.sub(r"[^0-9A-Za-z\u0900-\u097F\s'-]", " ", (text or "").casefold())
    cleaned = " ".join(cleaned.split())
    return cleaned in {"cancel", "stop", "quit", "exit", "ruko"} or parse_confirmation(text) is False


def _display_date(value) -> str:
    day = _as_date(value)
    return day.strftime("%d %b %Y") if day else str(value or "")


def list_open_vendor_choices() -> list[dict]:
    report = generate_payables_report()
    return [
        vendor
        for vendor in report.get("vendors") or []
        if int(vendor.get("open_invoices") or 0) > 0
        and _decimal(vendor.get("outstanding")) > 0
    ]


def vendor_open_bills(supplier_key_value: str) -> list[dict]:
    report = generate_payables_report()
    return [
        bill
        for bill in report.get("bills") or []
        if bill.get("supplier_key") == supplier_key_value
        and _decimal(bill.get("balance")) > 0
    ]


def _vendor_prompt(vendors: list[dict], language: str) -> str:
    if not vendors:
        return say(language, "vendor_payment_no_vendors")
    lines = "\n".join(
        say(
            language,
            "vendor_payment_vendor_line",
            rank=index,
            name=vendor["name"],
            amount=_format_inr(vendor["outstanding"]),
        )
        for index, vendor in enumerate(vendors, start=1)
    )
    return say(language, "vendor_payment_ask_vendor") + "\n" + lines


def _bill_prompt(supplier: str, bills: list[dict], language: str) -> str:
    lines = "\n".join(
        say(
            language,
            "vendor_payment_bill_line",
            rank=index,
            invoice=bill["invoice_number"],
            amount=_format_inr(bill["balance"]),
            due_date=_display_date(bill["due_date"]),
        )
        for index, bill in enumerate(bills, start=1)
    )
    return (
        say(language, "vendor_payment_ask_bill", supplier=supplier)
        + ("\n" + lines if lines else "")
        + "\n"
        + say(language, "vendor_payment_account_hint")
    )


def _resolve_vendor_choice(text: str, vendors: list[dict]) -> tuple[dict | None, list[dict]]:
    cleaned = re.sub(r"[#.]", " ", (text or "").strip()).strip().casefold()
    if cleaned.isdigit():
        position = int(cleaned)
        if 1 <= position <= len(vendors):
            return vendors[position - 1], []
        return None, []
    key = supplier_key(text) or cleaned
    exact = [
        vendor
        for vendor in vendors
        if vendor["key"] == key or vendor["name"].casefold() == cleaned
    ]
    if len(exact) == 1:
        return exact[0], []
    if len(exact) > 1:
        return None, exact
    if len(cleaned) >= 2:
        matches = [
            vendor
            for vendor in vendors
            if cleaned in vendor["name"].casefold() or cleaned in vendor["key"]
        ]
        if len(matches) == 1:
            return matches[0], []
        if len(matches) > 1:
            return None, matches
    return None, []


def _resolve_bill_choice(
    text: str, bills: list[dict]
) -> tuple[dict | str | None, list[dict]]:
    cleaned = re.sub(r"[#.]", " ", (text or "").strip()).strip().casefold()
    if cleaned in _ACCOUNT_WORDS or "on account" in cleaned or cleaned == "advance":
        return "account", []
    if cleaned in {"oldest", "old", "first", "pehla", "pehle"}:
        return min(
            bills,
            key=lambda bill: (bill.get("due_date") or "", bill.get("invoice_number") or ""),
        ), []
    if cleaned.isdigit():
        position = int(cleaned)
        if 1 <= position <= len(bills):
            return bills[position - 1], []
        return None, []
    exact = [
        bill
        for bill in bills
        if str(bill.get("invoice_number") or "").casefold() == cleaned
    ]
    if len(exact) == 1:
        return exact[0], []
    if len(exact) > 1:
        return None, exact
    if len(cleaned) >= 2:
        matches = [
            bill
            for bill in bills
            if cleaned in str(bill.get("invoice_number") or "").casefold()
        ]
        if len(matches) == 1:
            return matches[0], []
        if len(matches) > 1:
            return None, matches
    return None, []


def _current_open_bill(supplier_key_value: str, invoice_id) -> dict | None:
    return next(
        (
            bill
            for bill in vendor_open_bills(supplier_key_value)
            if int(bill["invoice_id"]) == int(invoice_id)
        ),
        None,
    )


def start_vendor_payment_flow(text: str, language: str = "english") -> dict:
    vendors = list_open_vendor_choices()
    if not vendors:
        return {
            "status": "no_vendors",
            "reply": say(language, "vendor_payment_no_vendors"),
        }
    parsed = parse_payment_command(text)
    slots = {
        "step": "vendor",
        "amount": _money(parsed["amount"]) if parsed["amount"] is not None else None,
        "mode": parsed["mode"],
        "reference": parsed["reference"],
    }
    return {
        "status": "pick_vendor",
        "slots": slots,
        "reply": _vendor_prompt(vendors, language),
    }


def _details_prompt(supplier: str, bill: dict | None, language: str) -> dict:
    if bill is not None:
        focus = say(
            language,
            "vendor_payment_bill_focus",
            invoice=bill["invoice_number"],
            balance=_format_inr(bill["balance"]),
        )
    else:
        focus = say(language, "vendor_payment_account_focus")
    return {
        "status": "enter_details",
        "reply": say(
            language,
            "vendor_payment_ask_details",
            supplier=supplier,
            focus=focus,
        ),
    }


def _build_flow_confirmation(
    state: dict,
    amount: Decimal,
    mode: str,
    reference: str | None,
    language: str,
) -> dict:
    supplier = str(state.get("supplier_name") or "the vendor")
    key = str(state.get("supplier_key") or supplier_key(supplier))
    invoice_id = state.get("invoice_id")
    if invoice_id is not None:
        bill = _current_open_bill(key, invoice_id)
        if bill is None:
            bills = vendor_open_bills(key)
            reset = {
                **state,
                "step": "bill",
                "invoice_id": None,
                "invoice_number": None,
            }
            invoice = state.get("invoice_number") or "the invoice"
            if bills:
                return {
                    "status": "pick_bill",
                    "slots": reset,
                    "reply": say(language, "vendor_payment_bill_paid", invoice=invoice)
                    + "\n"
                    + _bill_prompt(supplier, bills, language),
                }
            refreshed = {**reset, "step": "vendor", "supplier_key": None, "supplier_name": None}
            return {
                "status": "pick_vendor",
                "slots": refreshed,
                "reply": say(language, "vendor_payment_no_bills", supplier=supplier)
                + "\n"
                + _vendor_prompt(list_open_vendor_choices(), language),
            }
        invoice_number = str(bill["invoice_number"])
        bill_balance = _decimal(bill["balance"])
        allocation = min(amount, bill_balance)
        allocations = [
            {
                "invoice_id": bill["invoice_id"],
                "invoice_number": invoice_number,
                "amount": _money(allocation),
            }
        ]
        bill_text = invoice_number
        if amount > bill_balance:
            allocation_text = say(
                language,
                "vendor_payment_allocation_split",
                amount=_format_inr(allocation),
                invoice=invoice_number,
                excess=_format_inr(amount - bill_balance),
            )
        else:
            allocation_text = say(
                language,
                "vendor_payment_allocation_bill",
                amount=_format_inr(allocation),
                invoice=invoice_number,
            )
        narration = f"Payment for {invoice_number}"
    else:
        allocations = []
        bill_text = say(language, "vendor_payment_on_account_label")
        allocation_text = say(
            language,
            "vendor_payment_allocation_account",
            amount=_format_inr(amount),
        )
        narration = f"On-account payment to {supplier}"

    pending = {
        "invoice_id": invoice_id,
        "invoice_number": state.get("invoice_number"),
        "supplier_name": supplier,
        "amount": _money(amount),
        "payment_date": payables_today().isoformat(),
        "mode": mode,
        "reference": reference,
        "narration": narration,
        "allocations": allocations,
    }
    reference_text = f", ref {reference}" if reference else ""
    return {
        "status": "confirm",
        "pending": pending,
        "reply": say(
            language,
            "vendor_payment_confirm",
            supplier=supplier,
            bill=bill_text,
            amount=_format_inr(amount),
            mode=mode.upper(),
            reference=reference_text,
            allocation=allocation_text,
        ),
    }


def advance_vendor_payment_flow(
    slots: dict | None, text: str, language: str = "english"
) -> dict:
    state = dict(slots or {})
    step = str(state.get("step") or "vendor")
    if _flow_cancelled(text):
        return {"status": "cancelled", "reply": say(language, "mark_paid_cancelled")}

    if step == "vendor":
        vendors = list_open_vendor_choices()
        if not vendors:
            return {"status": "no_vendors", "reply": say(language, "vendor_payment_no_vendors")}
        vendor, matches = _resolve_vendor_choice(text, vendors)
        if vendor is None:
            if matches:
                reply = say(
                    language,
                    "vendor_payment_vendor_ambiguous",
                    query=text.strip(),
                ) + "\n" + _vendor_prompt(matches, language)
            else:
                reply = say(
                    language,
                    "vendor_payment_vendor_not_found",
                    query=text.strip(),
                ) + "\n" + _vendor_prompt(vendors, language)
            return {"status": "pick_vendor", "slots": {**state, "step": "vendor"}, "reply": reply}
        key = vendor["key"]
        bills = vendor_open_bills(key)
        state.update(
            step="bill",
            supplier_key=key,
            supplier_name=vendor["name"],
            invoice_id=None,
            invoice_number=None,
        )
        if not bills:
            state.update(step="vendor", supplier_key=None, supplier_name=None)
            return {
                "status": "pick_vendor",
                "slots": state,
                "reply": say(language, "vendor_payment_no_bills", supplier=vendor["name"])
                + "\n"
                + _vendor_prompt(list_open_vendor_choices(), language),
            }
        return {
            "status": "pick_bill",
            "slots": state,
            "reply": _bill_prompt(vendor["name"], bills, language),
        }

    if step == "bill":
        key = str(state.get("supplier_key") or "")
        supplier = str(state.get("supplier_name") or "the vendor")
        bills = vendor_open_bills(key)
        if not bills:
            refreshed = {**state, "step": "vendor", "supplier_key": None, "supplier_name": None}
            return {
                "status": "pick_vendor",
                "slots": refreshed,
                "reply": say(language, "vendor_payment_no_bills", supplier=supplier)
                + "\n"
                + _vendor_prompt(list_open_vendor_choices(), language),
            }
        choice, matches = _resolve_bill_choice(text, bills)
        if choice is None:
            if matches:
                reply = say(
                    language,
                    "vendor_payment_bill_ambiguous",
                    query=text.strip(),
                ) + "\n" + _bill_prompt(supplier, matches, language)
            else:
                reply = say(language, "vendor_payment_bill_not_found", supplier=supplier) + "\n" + _bill_prompt(supplier, bills, language)
            return {
                "status": "pick_bill",
                "slots": {**state, "step": "bill"},
                "reply": reply,
            }
        if choice == "account":
            state.update(step="details", invoice_id=None, invoice_number=None)
            if state.get("amount"):
                return _build_flow_confirmation(
                    state,
                    _decimal(state["amount"]),
                    str(state.get("mode") or "bank"),
                    state.get("reference"),
                    language,
                )
            prompt = _details_prompt(supplier, None, language)
            return {**prompt, "slots": state}
        bill = choice
        if _decimal(bill.get("balance")) <= 0:
            return {
                "status": "pick_bill",
                "slots": {**state, "step": "bill"},
                "reply": say(
                    language,
                    "vendor_payment_bill_paid",
                    invoice=bill.get("invoice_number") or "the invoice",
                )
                + "\n"
                + _bill_prompt(supplier, bills, language),
            }
        state.update(
            step="details",
            invoice_id=bill["invoice_id"],
            invoice_number=bill["invoice_number"],
        )
        if state.get("amount"):
            return _build_flow_confirmation(
                state,
                _decimal(state["amount"]),
                str(state.get("mode") or "bank"),
                state.get("reference"),
                language,
            )
        prompt = _details_prompt(supplier, bill, language)
        return {**prompt, "slots": state}

    if step == "details":
        supplier = str(state.get("supplier_name") or "the vendor")
        parsed = parse_payment_command(text)
        amount = parsed["amount"]
        mode = parsed["mode"]
        reference = parsed["reference"] or state.get("reference")
        lowered = (text or "").casefold()
        wants_full = bool(_FULL_AMOUNT.search(lowered)) or "पूरा" in lowered
        if amount is None and wants_full and state.get("invoice_id") is not None:
            bill = _current_open_bill(
                str(state.get("supplier_key") or supplier_key(supplier)),
                state["invoice_id"],
            )
            if bill is None:
                return _build_flow_confirmation(
                    state,
                    Decimal(0),
                    mode,
                    reference,
                    language,
                )
            amount = _decimal(bill["balance"])
        if amount is None or amount <= 0:
            return {
                "status": "enter_details",
                "slots": {**state, "step": "details"},
                "reply": say(language, "vendor_payment_invalid_amount"),
            }
        return _build_flow_confirmation(state, amount, mode, reference, language)

    return start_vendor_payment_flow(text, language)


def prepare_mark_paid(text: str, language: str = "english", fallback_invoice: str | None = None) -> dict:
    parsed = parse_payment_command(text)
    invoice_number = parsed["invoice_number"] or fallback_invoice
    if not invoice_number:
        return {
            "status": "no_invoice",
            "reply": say(language, "mark_paid_no_invoice"),
            "pending": {"text": text},
        }

    row = get_posted_invoice_by_number(invoice_number)
    if row is None:
        return {
            "status": "not_found",
            "invoice_number": invoice_number,
            "reply": say(language, "mark_paid_invoice_not_found", invoice=invoice_number),
        }
    _, _, balance = _invoice_balance(row)
    if balance <= 0:
        return {
            "status": "already_paid",
            "invoice_number": invoice_number,
            "reply": say(language, "mark_paid_already_paid", invoice=invoice_number),
        }

    amount = parsed["amount"] or balance
    allocation = min(amount, balance)
    supplier = _vendor_name(_candidate(row))
    pending = {
        "invoice_id": row["invoice_id"],
        "invoice_number": invoice_number,
        "supplier_name": supplier,
        "amount": _money(amount),
        "payment_date": payables_today().isoformat(),
        "mode": parsed["mode"],
        "reference": parsed["reference"],
        "narration": f"Payment for {invoice_number}",
        "allocations": [
            {
                "invoice_id": row["invoice_id"],
                "invoice_number": invoice_number,
                "amount": _money(allocation),
            }
        ],
    }
    return {
        "status": "confirm",
        "pending": pending,
        "reply": say(
            language,
            "mark_paid_confirm",
            amount=_format_inr(amount),
            supplier=supplier,
            invoice=invoice_number,
            mode=parsed["mode"].upper(),
        ),
    }


def confirm_mark_paid(pending: dict) -> dict:
    return record_vendor_payment(
        supplier_name=pending.get("supplier_name"),
        amount=pending.get("amount"),
        payment_date=pending.get("payment_date"),
        mode=pending.get("mode", "bank"),
        reference=pending.get("reference"),
        narration=pending.get("narration", ""),
        allocations=pending.get("allocations") or [],
        source="whatsapp",
        created_by="chat_operator",
    )
