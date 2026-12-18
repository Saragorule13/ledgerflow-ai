from decimal import Decimal

from infer import api
from infer.config import get_settings
from infer.rules.gst_rules import DEMO_NEW_SUPPLIER_REASON
from infer.rules.invoice_rules import RuleResult
from infer.schemas.invoice import InvoiceCandidate, LineItem


def make_new_supplier_invoice() -> InvoiceCandidate:
    return InvoiceCandidate(
        supplier_name="Kulkarni Tools",
        supplier_gstin="27AAKPK1234K1Z5",
        invoice_number="KT-9001",
        invoice_date="2026-12-15",
        currency="INR",
        subtotal=Decimal(1000),
        tax_amount=Decimal(180),
        total_amount=Decimal(1180),
        line_items=[
            LineItem(
                description="Hand tools",
                quantity=Decimal(2),
                unit_price=Decimal(500),
                tax_rate=Decimal(18),
                hsn_code="8205",
                confidence=0.98,
            )
        ],
        confidence=0.98,
        source="fake_fixture",
    )


def _patch_pipeline(monkeypatch, invoice: InvoiceCandidate):
    saved_runs = []
    registered = []
    audits = []
    graph_calls = []

    class FakeUpload:
        def model_dump(self, mode="json"):
            return {"source_type": "photo", "filename": "invoice.png"}

    class FakeGraph:
        def invoke(self, *args, **kwargs):
            graph_calls.append((args, kwargs))
            return {"status": "needs_approval"}

    def pass_rule(name):
        return RuleResult(rule_name=name, status="pass", reason="ok")

    monkeypatch.setattr(api, "store_upload", lambda **kwargs: FakeUpload())
    monkeypatch.setattr(
        api, "extract_candidate", lambda normalized: (invoice, "OCR invoice text")
    )
    monkeypatch.setattr(api, "enrichments_enabled", lambda: False)
    monkeypatch.setattr(api, "validate_invoice_totals", lambda candidate: pass_rule("invoice_totals"))
    monkeypatch.setattr(
        api, "validate_extraction_confidence", lambda candidate: pass_rule("extraction_confidence")
    )
    monkeypatch.setattr(api, "validate_document_evidence", lambda candidate, text: None)
    monkeypatch.setattr(api, "validate_invoice_hsn", lambda candidate: pass_rule("hsn_validation"))
    monkeypatch.setattr(
        api, "validate_hsn_predictions", lambda candidate, **kwargs: pass_rule("hsn_prediction")
    )
    monkeypatch.setattr(
        api, "validate_blocked_categories", lambda candidate, **kwargs: pass_rule("blocked_category")
    )
    monkeypatch.setattr(
        api, "validate_duplicate_invoice", lambda candidate, existing: pass_rule("duplicate_invoice")
    )
    monkeypatch.setattr(api, "get_existing_invoice_keys", list)
    monkeypatch.setattr(api, "get_party_names", list)
    monkeypatch.setattr(api, "safe_party_vector_search", lambda name, top_k=5: [])
    monkeypatch.setattr(api, "save_approval_run", lambda **kwargs: saved_runs.append(kwargs))
    monkeypatch.setattr(
        api, "register_party_from_chat", lambda *args, **kwargs: registered.append((args, kwargs))
    )
    monkeypatch.setattr(api, "insert_audit_event", lambda *args, **kwargs: audits.append((args, kwargs)))
    monkeypatch.setattr(api.app.state, "invoice_graph", FakeGraph(), raising=False)
    return saved_runs, registered, audits, graph_calls


def test_demo_mode_accepts_and_onboards_new_supplier(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "app_env", "local")
    monkeypatch.setattr(settings, "demo_allow_new_suppliers", True)
    invoice = make_new_supplier_invoice()
    saved_runs, registered, audits, graph_calls = _patch_pipeline(monkeypatch, invoice)

    result = api.process_invoice_upload("invoice.png", "image/png", b"fake")

    assert result["status"] == "needs_approval"
    assert result["demo_supplier_bypass"] is True
    assert result["demo_notice"] == DEMO_NEW_SUPPLIER_REASON
    rules = {
        rule["rule_name"]: rule
        for rule in result["rule_results"]
        if "rule_name" in rule
    }
    assert rules["gstr_2b_presence"]["status"] == "pass"
    assert rules["gstr_2b_presence"]["reason"] == DEMO_NEW_SUPPLIER_REASON
    assert result["party_match"]["status"] == "matched"
    assert "Demo mode" in result["party_match"]["reason"]
    assert result["party_match"]["matched_party"] == "Kulkarni Tools"
    assert saved_runs and saved_runs[0]["status"] == "needs_approval"

    assert registered
    args, kwargs = registered[0]
    assert args == ("Kulkarni Tools", "27AAKPK1234K1Z5", "english", result["run_id"])
    assert kwargs == {"demo_only": True, "source": "invoice_upload"}

    bypass_events = [item for item in audits if item[0][1] == "demo_supplier_bypass"]
    assert len(bypass_events) == 1
    event_args, _ = bypass_events[0]
    assert event_args[0] == result["run_id"]
    payload = event_args[2]
    assert payload["demo_only"] is True
    assert payload["flag"] == "DEMO_ALLOW_NEW_SUPPLIERS"
    assert payload["supplier_name"] == "Kulkarni Tools"
    assert payload["supplier_gstin"] == "27AAKPK1234K1Z5"
    assert payload["supplier_onboarded"] is True
    assert graph_calls

    message = api.build_invoice_update(result, "english")
    assert DEMO_NEW_SUPPLIER_REASON in message


def test_demo_mode_holds_unknown_supplier_when_flag_disabled(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "app_env", "local")
    monkeypatch.setattr(settings, "demo_allow_new_suppliers", False)
    invoice = make_new_supplier_invoice()
    _saved_runs, registered, audits, graph_calls = _patch_pipeline(monkeypatch, invoice)

    result = api.process_invoice_upload("invoice.png", "image/png", b"fake")

    assert result["status"] == "held"
    assert result["demo_supplier_bypass"] is False
    rules = {
        rule["rule_name"]: rule
        for rule in result["rule_results"]
        if "rule_name" in rule
    }
    assert rules["gstr_2b_presence"]["status"] == "hold"
    assert "not present in the mock GSTR-2B" in rules["gstr_2b_presence"]["reason"]
    assert registered == []
    assert [item for item in audits if item[0][1] == "demo_supplier_bypass"] == []
    assert graph_calls == []


def test_demo_mode_does_not_bypass_malformed_gstin(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "app_env", "local")
    monkeypatch.setattr(settings, "demo_allow_new_suppliers", True)
    invoice = make_new_supplier_invoice()
    invoice.supplier_gstin = "NOT-A-GSTIN"
    _saved_runs, registered, audits, _graph_calls = _patch_pipeline(monkeypatch, invoice)

    result = api.process_invoice_upload("invoice.png", "image/png", b"fake")

    assert result["status"] == "held"
    assert result["demo_supplier_bypass"] is False
    rules = {
        rule["rule_name"]: rule
        for rule in result["rule_results"]
        if "rule_name" in rule
    }
    assert rules["gstr_2b_presence"]["status"] == "hold"
    assert "invalid" in rules["gstr_2b_presence"]["reason"].lower()
    assert registered == []
    assert audits == []
