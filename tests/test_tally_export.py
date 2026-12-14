import json
from decimal import Decimal
from xml.etree import ElementTree

import pytest

from infer.tally.eligibility import check_export_eligibility
from infer.tally.export import (
    VoucherBuildError,
    build_voucher_plan,
    generate_batch_export,
    generate_export,
)
from infer.tally.mapping import resolve_mapping, supplier_key, tax_ledger_name
from infer.tally.masters import generate_masters
from infer.tally.stock_items import resolve_stock_items

COMPANY = {"company_name": "Demo Retail Pvt Ltd", "company_gstin": "27AABCD1234E1Z5"}

STOCK_ITEMS = {
    "office stationery bundle": {
        "stock_item_name": "A4 Paper Rim",
        "unit": "Nos",
        "godown": "Main Location",
        "hsn_code": "4820",
    }
}


def candidate(**overrides):
    data = {
        "supplier_name": "Sharma Traders & Co.",
        "supplier_gstin": "27AAAAA0000A1Z5",
        "invoice_number": "INV-1042",
        "invoice_date": "2026-12-05",
        "currency": "INR",
        "subtotal": "10000.00",
        "tax_amount": "1800.00",
        "total_amount": "11800.00",
        "line_items": [
            {"description": "Office stationery bundle", "quantity": "20", "unit_price": "500.00", "tax_rate": "18", "hsn_code": "4820", "confidence": 0.97}
        ],
        "confidence": 0.97,
        "source": "sie",
    }
    data.update(overrides)
    return data


PASSING_RULES = [
    {"rule_name": "invoice_totals", "status": "pass", "reason": "ok"},
    {"rule_name": "duplicate_invoice", "status": "pass", "reason": "ok"},
    {"status": "matched", "reason": "vendor ok"},
]


def run(status="posted", ledger_status="posted", rules=None, events=None, **candidate_overrides):
    return {
        "run_id": "run-1",
        "status": status,
        "candidate": candidate(**candidate_overrides),
        "rule_results": PASSING_RULES if rules is None else rules,
        "ledger_entry": {"invoice_id": 7, "status": ledger_status} if ledger_status else None,
        "audit_events": events or [],
    }


def mapping(settings=COMPANY, supplier=None, supplier_name="Sharma Traders & Co."):
    return resolve_mapping(settings, supplier, supplier_name)


def eligible_invoice(run_record=None):
    result = check_export_eligibility(run_record or run(), mapping())
    assert result.eligible, result.blockers
    return result.invoice


# --- mapping -------------------------------------------------------------------


def test_defaults_are_labelled_and_configured_values_win():
    resolved = mapping(settings=COMPANY | {"purchase_ledger": "Office Supplies"})
    assert resolved.purchase_ledger.value == "Office Supplies" and resolved.purchase_ledger.source == "company"
    assert resolved.supplier_ledger.value == "Sharma Traders & Co." and resolved.supplier_ledger.is_default
    assert "cgst_ledger" in resolved.defaults_used()
    supplier = mapping(supplier={"supplier_ledger": "Sharma Traders (Pune)", "purchase_ledger": "Stationery"})
    assert supplier.supplier_ledger.source == "supplier" and supplier.purchase_ledger.value == "Stationery"


def test_supplier_key_ignores_punctuation():
    assert supplier_key("Sharma Traders & Co.") == supplier_key("sharma traders and co")


def test_tax_ledger_rate_placeholder():
    assert tax_ledger_name("CGST {rate}%", Decimal("9.0")) == "CGST 9%"
    assert tax_ledger_name("Input IGST", Decimal(18)) == "Input IGST"


# --- voucher -------------------------------------------------------------------------


def test_intra_state_voucher_splits_cgst_sgst_and_balances():
    plan = build_voucher_plan(eligible_invoice(), mapping(), "run-1")
    by_role = {line.role: line for line in plan.lines}
    assert plan.tax_mode == "intra_state"
    assert by_role["supplier"].amount == Decimal("11800.00") and not by_role["supplier"].is_deemed_positive
    assert by_role["purchase"].amount == Decimal("-10000.00") and by_role["purchase"].is_deemed_positive
    assert by_role["cgst"].ledger == "CGST 9%" and by_role["cgst"].amount == Decimal("-900.00")
    assert by_role["sgst"].amount == Decimal("-900.00")
    assert plan.balance() == 0


def test_inter_state_voucher_uses_igst():
    record = run(supplier_gstin="29AAAAA0000A1Z5")
    plan = build_voucher_plan(eligible_invoice(record), mapping(), "run-1")
    assert plan.tax_mode == "inter_state"
    assert [line.ledger for line in plan.lines if line.role == "igst"] == ["IGST 18%"]
    assert plan.balance() == 0


def test_round_off_up_to_one_rupee():
    # The voucher builder balances a round-off of up to ₹1. (Eligibility
    # still requires the totals rule to pass, which allows only ₹0.01.)
    from infer.schemas.invoice import InvoiceCandidate

    invoice = InvoiceCandidate.model_validate(
        candidate(
            total_amount="1181.00",
            subtotal="1000.50",
            tax_amount="180.09",
            line_items=[{"description": "Ruled registers", "quantity": "1", "unit_price": "1000.50", "tax_rate": "18", "hsn_code": "4820", "confidence": 0.9}],
        )
    )
    plan = build_voucher_plan(invoice, mapping(), "run-1")
    assert [line.amount for line in plan.lines if line.role == "round_off"] == [Decimal("-0.41")]
    assert plan.balance() == 0


def test_large_total_gap_is_refused():
    from infer.schemas.invoice import InvoiceCandidate

    invoice = InvoiceCandidate.model_validate(candidate(total_amount="12000.00"))
    with pytest.raises(VoucherBuildError):
        build_voucher_plan(invoice, mapping(), "run-1")


def test_xml_is_well_formed_and_carries_required_fields():
    generated = generate_export(eligible_invoice(), mapping(), "run-1", "xml")
    assert generated.file_name == "ledgerflow_INV-1042.xml" and generated.mime_type == "application/xml"
    root = ElementTree.fromstring(generated.content.split("?>", 1)[1])
    assert root.findtext("HEADER/TALLYREQUEST") == "Import" and root.findtext("HEADER/ID") == "Vouchers"
    assert root.findtext("BODY/DESC/STATICVARIABLES/SVCURRENTCOMPANY") == "Demo Retail Pvt Ltd"
    voucher = root.find("BODY/DATA/TALLYMESSAGE/VOUCHER")
    assert voucher.get("VCHTYPE") == "Purchase"
    assert voucher.findtext("DATE") == "20261205"
    assert voucher.findtext("REFERENCE") == "INV-1042"
    assert voucher.findtext("PARTYLEDGERNAME") == "Sharma Traders & Co."
    assert voucher.findtext("PARTYGSTIN") == "27AAAAA0000A1Z5"
    assert "run-1" in voucher.findtext("NARRATION") and "HSN 4820" in voucher.findtext("NARRATION")
    amounts = [Decimal(entry.findtext("AMOUNT")) for entry in voucher.findall("LEDGERENTRIES.LIST")]
    assert sum(amounts) == 0
    assert generated.summary["defaults_used"]


def test_routes_block_unapproved_and_serve_stored_files(monkeypatch):
    from fastapi import HTTPException

    from infer import api
    from infer.tally import service

    monkeypatch.setattr(service, "get_approval_run_detail", lambda run_id: run(status="held", ledger_status=None))
    monkeypatch.setattr(service, "get_tally_settings", lambda: COMPANY)
    monkeypatch.setattr(service, "get_tally_supplier_ledger", lambda key: None)
    with pytest.raises(HTTPException) as blocked:
        api.create_tally_export_file("run-1", {"format": "xml"})
    assert blocked.value.status_code == 409
    assert any("held" in blocker for blocker in blocked.value.detail["blockers"])

    stored = {}
    monkeypatch.setattr(service, "get_approval_run_detail", lambda run_id: run())
    monkeypatch.setattr(service, "list_tally_exports", lambda run_id: [])
    monkeypatch.setattr(service, "batch_exports_for_run", lambda run_id: [])
    monkeypatch.setattr(service, "create_tally_export", lambda run_id, export: stored.update(run_id=run_id, export=export) or {"export_id": 5, "file_name": export.file_name})
    created = api.create_tally_export_file("run-1", {"format": "xml"})
    assert created["export_id"] == 5 and stored["export"].format == "xml"

    monkeypatch.setattr(
        api,
        "get_tally_export",
        lambda export_id, include_content=False: {
            "file_name": stored["export"].file_name,
            "mime_type": stored["export"].mime_type,
            "content": stored["export"].content,
            "sha256": stored["export"].sha256,
        },
    )
    response = api.download_tally_export(5)
    assert response.headers["content-disposition"] == 'attachment; filename="ledgerflow_INV-1042.xml"'
    assert response.body.decode("utf-8") == stored["export"].content

    with pytest.raises(HTTPException) as bad_format:
        api.create_tally_export_file("run-1", {"format": "csv"})
    assert bad_format.value.status_code == 400


def test_reexport_is_blocked_unless_forced(monkeypatch):
    from fastapi import HTTPException

    from infer import api
    from infer.tally import service

    monkeypatch.setattr(service, "get_approval_run_detail", lambda run_id: run())
    monkeypatch.setattr(service, "get_tally_settings", lambda: COMPANY)
    monkeypatch.setattr(service, "get_tally_supplier_ledger", lambda key: None)
    monkeypatch.setattr(service, "list_tally_exports", lambda run_id: [{"export_id": 1}])
    monkeypatch.setattr(service, "batch_exports_for_run", lambda run_id: [])
    monkeypatch.setattr(
        service,
        "create_tally_export",
        lambda run_id, export: {"export_id": 2, "file_name": export.file_name},
    )

    with pytest.raises(HTTPException) as duplicate:
        api.create_tally_export_file("run-1", {"format": "xml"})
    assert duplicate.value.status_code == 409
    assert duplicate.value.detail["exports"] == [{"export_id": 1}]

    forced = api.create_tally_export_file("run-1", {"format": "xml", "force": True})
    assert forced["export_id"] == 2


def test_individual_export_is_blocked_when_run_is_already_in_a_batch(monkeypatch):
    from fastapi import HTTPException

    from infer import api
    from infer.tally import service

    monkeypatch.setattr(service, "get_approval_run_detail", lambda run_id: run())
    monkeypatch.setattr(service, "get_tally_settings", lambda: COMPANY)
    monkeypatch.setattr(service, "get_tally_supplier_ledger", lambda key: None)
    monkeypatch.setattr(service, "list_tally_exports", lambda run_id: [])
    monkeypatch.setattr(
        service,
        "batch_exports_for_run",
        lambda run_id: [{"batch_export_id": 3, "file_name": "batch.xml"}],
    )

    with pytest.raises(HTTPException) as blocked:
        api.create_tally_export_file("run-1", {"format": "xml"})

    assert blocked.value.status_code == 409
    assert blocked.value.detail["exports"][0]["batch_export_id"] == 3


def test_json_export_is_marked_experimental():
    generated = generate_export(eligible_invoice(), mapping(), "run-1", "json")
    body = json.loads(generated.content)
    assert body["static_variables"][0] == {"name": "svVchImportFormat", "value": "JSONEx"}
    voucher = body["tallymessage"][0]
    assert voucher["metadata"]["vchtype"] == "Purchase"
    assert sum(Decimal(entry["amount"]) for entry in voucher["ledgerentries"]) == 0
    assert generated.summary["experimental"] is True


# --- inventory mode and companion masters ---------------------------------------------


def test_stock_item_mapping_merges_global_and_supplier():
    rows = [
        {"supplier_key": "", "item_key": "a4 paper", "stock_item_name": "A4 Paper", "unit": "Nos"},
        {"supplier_key": "sharma traders and co", "item_key": "a4 paper", "stock_item_name": "Sharma A4", "unit": "Rim"},
        {"supplier_key": "gupta wholesale", "item_key": "a4 paper", "stock_item_name": "Gupta A4", "unit": "Nos"},
    ]

    assert resolve_stock_items(rows, "sharma traders and co")["a4 paper"]["stock_item_name"] == "Sharma A4"
    assert resolve_stock_items(rows, "someone else")["a4 paper"]["stock_item_name"] == "A4 Paper"


def test_inventory_voucher_updates_stock_and_balances():
    plan = build_voucher_plan(eligible_invoice(), mapping(), "run-1", STOCK_ITEMS)

    assert plan.inventory_mode is True
    assert plan.inventory_lines[0].stock_item == "A4 Paper Rim"
    assert plan.inventory_lines[0].amount == Decimal("-10000.00")
    assert plan.balance() == 0
    assert not [line for line in plan.lines if line.role == "purchase"]


def test_partial_stock_mapping_falls_back_to_accounting():
    from infer.schemas.invoice import InvoiceCandidate

    invoice = InvoiceCandidate.model_validate(
        candidate(
            subtotal="11000.00",
            tax_amount="1980.00",
            total_amount="12980.00",
            line_items=[
                {"description": "Office stationery bundle", "quantity": "20", "unit_price": "500.00", "tax_rate": "18", "hsn_code": "4820", "confidence": 0.97},
                {"description": "Printer paper", "quantity": "1", "unit_price": "1000.00", "tax_rate": "18", "hsn_code": "4802", "confidence": 0.97},
            ],
        )
    )
    plan = build_voucher_plan(invoice, mapping(), "run-1", STOCK_ITEMS)

    assert plan.inventory_mode is False
    assert plan.inventory_lines == []
    assert len([line for line in plan.lines if line.role == "purchase"]) == 2
    assert plan.balance() == 0


def test_inventory_xml_contains_stock_allocations():
    generated = generate_export(eligible_invoice(), mapping(), "run-1", "xml", STOCK_ITEMS)
    root = ElementTree.fromstring(generated.content.split("?>", 1)[1])
    inventory = root.find("BODY/DATA/TALLYMESSAGE/VOUCHER/ALLINVENTORYENTRIES.LIST")

    assert inventory is not None
    assert inventory.findtext("STOCKITEMNAME") == "A4 Paper Rim"
    assert inventory.findtext("RATE") == "500.00/Nos"
    assert inventory.findtext("ACTUALQTY") == "20 Nos"
    assert inventory.findtext("ACCOUNTINGALLOCATIONS.LIST/LEDGERNAME") == "Purchase"
    assert generated.summary["inventory_mode"] is True
    assert generated.summary["unmapped_items"] == []


def test_inventory_json_contains_stock_entries():
    generated = generate_export(eligible_invoice(), mapping(), "run-1", "json", STOCK_ITEMS)
    voucher = json.loads(generated.content)["tallymessage"][0]

    assert voucher["inventoryentries"][0]["stockitemname"] == "A4 Paper Rim"
    assert voucher["inventoryentries"][0]["accountingallocations"][0]["ledgername"] == "Purchase"


def test_masters_file_creates_ledgers_and_stock_items():
    plan = build_voucher_plan(eligible_invoice(), mapping(), "run-1", STOCK_ITEMS)
    document = generate_masters(plan, eligible_invoice())
    root = ElementTree.fromstring(document.content.split("?>", 1)[1])
    ledgers = {
        ledger.findtext("NAME"): ledger.findtext("PARENT")
        for ledger in root.findall("BODY/IMPORTDATA/REQUESTDATA/TALLYMESSAGE/LEDGER")
    }
    stock = root.find("BODY/IMPORTDATA/REQUESTDATA/TALLYMESSAGE/STOCKITEM")

    assert ledgers["Sharma Traders & Co."] == "Sundry Creditors"
    assert ledgers["Purchase"] == "Purchase Accounts"
    assert ledgers["CGST 9%"] == "Duties & Taxes"
    assert stock is not None
    assert stock.findtext("NAME") == "A4 Paper Rim"
    assert stock.findtext("BASEUNITS") == "Nos"


# --- batch export ---------------------------------------------------------------------


def test_batch_xml_contains_multiple_vouchers():
    first = eligible_invoice()
    second = eligible_invoice(run(invoice_number="INV-1043"))
    batch = generate_batch_export(
        [
            (build_voucher_plan(first, mapping(), "run-1"), first),
            (build_voucher_plan(second, mapping(), "run-2"), second),
        ],
        "xml",
        ["run-1", "run-2"],
    )
    root = ElementTree.fromstring(batch.content.split("?>", 1)[1])
    vouchers = root.findall("BODY/DATA/TALLYMESSAGE/VOUCHER")

    assert len(vouchers) == 2
    for voucher in vouchers:
        amounts = [
            Decimal(entry.findtext("AMOUNT"))
            for entry in voucher.findall("LEDGERENTRIES.LIST")
        ]
        assert sum(amounts) == 0
    assert batch.summary["vouchers"] == 2
    assert batch.summary["total_amount"] == "23600.00"


def test_batch_json_contains_multiple_vouchers():
    first = eligible_invoice()
    second = eligible_invoice(run(invoice_number="INV-1043"))
    batch = generate_batch_export(
        [
            (build_voucher_plan(first, mapping(), "run-1"), first),
            (build_voucher_plan(second, mapping(), "run-2"), second),
        ],
        "json",
        ["run-1", "run-2"],
    )
    body = json.loads(batch.content)

    assert len(body["tallymessage"]) == 2
    assert body["_ledgerflow"]["vouchers"] == 2


def test_batch_export_skips_ineligible_and_already_exported(monkeypatch):
    from infer.tally import service

    monkeypatch.setattr(
        service,
        "list_approval_runs",
        lambda status=None, limit=200: [
            {"run_id": "r-ok"},
            {"run_id": "r-held"},
            {"run_id": "r-done"},
        ],
    )

    def detail(run_id):
        record = run(status="held", ledger_status=None) if run_id == "r-held" else run()
        return {**record, "run_id": run_id}

    monkeypatch.setattr(service, "get_approval_run_detail", detail)
    monkeypatch.setattr(service, "get_tally_settings", lambda: COMPANY)
    monkeypatch.setattr(service, "get_tally_supplier_ledger", lambda key: None)
    monkeypatch.setattr(service, "list_tally_stock_items", list)
    monkeypatch.setattr(
        service,
        "list_tally_exports",
        lambda run_id: [{"export_id": 9}] if run_id == "r-done" else [],
    )
    monkeypatch.setattr(service, "batch_exports_for_run", lambda run_id: [])
    stored = {}
    monkeypatch.setattr(
        service,
        "create_tally_batch_export",
        lambda generated, skipped: stored.update(generated=generated, skipped=skipped)
        or {"batch_export_id": 1, "file_name": generated.file_name},
    )

    result = service.create_batch_export()
    reasons = {item["run_id"]: item["reason"] for item in result["skipped"]}

    assert [item["run_id"] for item in result["exported"]] == ["r-ok"]
    assert "held" in reasons["r-held"].lower()
    assert "Already exported" in reasons["r-done"]
    assert stored["generated"].summary["vouchers"] == 1
    assert result["warnings"]


# --- the product rule: no voucher unless approved and valid -----------------------------------


@pytest.mark.parametrize(
    ("record", "expected"),
    [
        (run(status="needs_approval", ledger_status=None), "not been approved"),
        (run(status="rejected", ledger_status=None), "rejected"),
        (run(status="held", ledger_status=None), "held"),
        (run(ledger_status="duplicate"), "duplicate"),
        (run(ledger_status=None), "no ledger entry"),
        (run(rules=[{"rule_name": "duplicate_invoice", "status": "hold", "reason": "exists"}]), "Duplicates are never exported"),
        (run(rules=[{"rule_name": "gstr_2b_presence", "status": "hold", "reason": "missing"}]), "never overridden"),
        (run(supplier_name=""), "Supplier name is missing"),
        (run(invoice_number=""), "Invoice number is missing"),
        (run(total_amount=None), "Invoice total is missing"),
        (run(total_amount="9999.00"), "do not reconcile"),
        (run(supplier_gstin="BADGSTIN"), "GSTIN format is invalid"),
        (run(currency="USD"), "only INR"),
    ],
)
def test_export_is_blocked(record, expected):
    result = check_export_eligibility(record, mapping())
    assert not result.eligible
    assert result.invoice is None
    assert any(expected in blocker for blocker in result.blockers), result.blockers


def test_missing_company_gstin_blocks():
    result = check_export_eligibility(run(), mapping(settings={}))
    assert not result.eligible
    assert any("Company GSTIN" in blocker for blocker in result.blockers)


def test_override_with_recorded_reason_allows_export_with_warning():
    record = run(
        rules=[*PASSING_RULES, {"rule_name": "gstr_2b_presence", "status": "hold", "reason": "missing"}],
        events=[{"event_type": "invoice_hold_overridden", "payload": {"reason": "Supplier filed late"}}],
    )
    result = check_export_eligibility(record, mapping())
    assert result.eligible, result.blockers
    assert any("overrode" in warning for warning in result.warnings)


def test_multiple_rates_require_a_rate_placeholder():
    record = run(
        subtotal="2000.00",
        tax_amount="300.00",
        total_amount="2300.00",
        line_items=[
            {"description": "Office stationery bundle", "quantity": "1", "unit_price": "1000.00", "tax_rate": "18", "hsn_code": "4820", "confidence": 0.97},
            {"description": "Ruled registers", "quantity": "1", "unit_price": "1000.00", "tax_rate": "12", "hsn_code": "4820", "confidence": 0.97},
        ],
    )
    settings = COMPANY | {"cgst_ledger": "Input CGST", "sgst_ledger": "Input SGST"}

    blocked = check_export_eligibility(record, mapping(settings=settings))
    assert not blocked.eligible
    assert any("placeholder" in blocker for blocker in blocked.blockers)

    fixed = check_export_eligibility(
        record,
        mapping(settings=COMPANY | {"cgst_ledger": "Input CGST {rate}%", "sgst_ledger": "Input SGST {rate}%"}),
    )
    assert fixed.eligible, fixed.blockers
