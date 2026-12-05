"""SIE adapters and the rules that use them, with fake SIE clients (no network)."""

from datetime import date
from decimal import Decimal

import pytest
from sie_sdk import RateLimitError, SIEConnectionError

from infer.adapters import (
    sie_classify,
    sie_client,
    sie_entities,
    sie_guard,
    sie_pii,
    sie_responder,
    sie_translate,
)
from infer.adapters.sie_client import SIEUnavailableError, call_sie, optional_sie
from infer.rules.evidence_rules import validate_document_evidence
from infer.rules.gst_rules import validate_blocked_categories
from infer.rules.hsn_matching import validate_hsn_predictions
from infer.rules.party_matching import match_party
from infer.rules.payment_matching import OpenInvoice, match_payment
from infer.rules.payment_reminders import build_payment_reminder
from infer.schemas.invoice import InvoiceCandidate, LineItem
from infer.schemas.payment import PaymentRecord


def make_invoice(description="Office stationery bundle", hsn="4820", number="INV-1042", total="11800.00"):
    return InvoiceCandidate(
        supplier_name="Sharma Traders & Co.",
        supplier_gstin="27AAAAA0000A1Z5",
        invoice_number=number,
        invoice_date=date(2026, 12, 5),
        subtotal=Decimal("10000.00"),
        tax_amount=Decimal("1800.00"),
        total_amount=Decimal(total),
        line_items=[
            LineItem(description=description, quantity=Decimal(20), unit_price=Decimal(500), tax_rate=Decimal(18), hsn_code=hsn, confidence=0.97)
        ],
        confidence=0.97,
        source="fake_fixture",
    )


@pytest.fixture
def sie_on(monkeypatch):
    monkeypatch.setenv("SIE_API_KEY", "test-key")
    monkeypatch.setenv("SIE_ENRICHMENTS", "true")


class FakeClient:
    def __init__(self, **responses):
        self.responses = responses
        self.calls = []

    def _respond(self, name, *args, **kwargs):
        self.calls.append((name, args, kwargs))
        response = self.responses[name]
        if isinstance(response, Exception):
            raise response
        return response(*args, **kwargs) if callable(response) else response

    def extract(self, *args, **kwargs):
        return self._respond("extract", *args, **kwargs)

    def chat_completions(self, *args, **kwargs):
        return self._respond("chat_completions", *args, **kwargs)

    def generate(self, *args, **kwargs):
        return self._respond("generate", *args, **kwargs)


def use_client(monkeypatch, client):
    monkeypatch.setattr(sie_client, "get_sie_client", lambda: client)


# --- shared client -----------------------------------------------------------


def test_sdk_errors_become_runtime_errors():
    def boom(_):
        raise SIEConnectionError("unreachable")

    with pytest.raises(SIEUnavailableError) as error:
        call_sie("extraction", boom, client=object())
    assert isinstance(error.value, RuntimeError)


def test_optional_calls_return_default_without_key():
    assert optional_sie("anything", lambda _: "called", "default") == "default"


def test_optional_calls_swallow_sie_errors(sie_on, monkeypatch):
    use_client(monkeypatch, FakeClient())

    def boom(_):
        raise RateLimitError("slow down")

    assert optional_sie("guard", boom, "default") == "default"


# --- reply generation ----------------------------------------------------------


def _reply(text):
    return {"choices": [{"message": {"content": f'{{"message": "{text}"}}'}}]}


def test_reply_falls_back_when_sie_rate_limits(sie_on, monkeypatch):
    use_client(monkeypatch, FakeClient(chat_completions=RateLimitError("limit")))
    assert sie_responder.generate_invoice_reply({"total_amount": "1180.00"}, "english", "FALLBACK") == "FALLBACK"


def test_reply_rejects_invented_numbers(sie_on, monkeypatch):
    use_client(monkeypatch, FakeClient(chat_completions=_reply("Invoice DEMO-001 total is INR 9,999.00")))
    monkeypatch.setattr(sie_responder, "check_reply_safety", lambda _: sie_guard.GuardResult(safe=True, checked=True))
    facts = {"invoice_number": "DEMO-001", "total_amount": "1180.00"}
    assert sie_responder.generate_invoice_reply(facts, "english", "FALLBACK") == "FALLBACK"


def test_reply_keeps_numbers_from_facts(sie_on, monkeypatch):
    use_client(monkeypatch, FakeClient(chat_completions=_reply("Invoice DEMO-001 for INR 1,180.00 is in review.")))
    monkeypatch.setattr(sie_responder, "check_reply_safety", lambda _: sie_guard.GuardResult(safe=True, checked=True))
    facts = {"invoice_number": "DEMO-001", "total_amount": "1180.00"}
    assert sie_responder.generate_invoice_reply(facts, "english", "FALLBACK").startswith("Invoice DEMO-001")


def test_reply_blocked_by_guardrail(sie_on, monkeypatch):
    use_client(monkeypatch, FakeClient(chat_completions=_reply("Invoice DEMO-001 is in review.")))
    monkeypatch.setattr(sie_responder, "check_reply_safety", lambda _: sie_guard.GuardResult(safe=False, checked=True, verdict="Unsafe"))
    assert sie_responder.generate_invoice_reply({"invoice_number": "DEMO-001"}, "english", "FALLBACK") == "FALLBACK"


# --- guardrails ----------------------------------------------------------------


def test_parses_guard_verdicts():
    assert sie_guard.parse_guard_output("Safety: Safe\nCategories: None").safe
    unsafe = sie_guard.parse_guard_output("Safety: Unsafe\nCategories: PII")
    assert not unsafe.safe and unsafe.categories == ["PII"]
    assert sie_guard.parse_guard_output("Safety: Controversial\nCategories: Politics").safe
    assert not sie_guard.parse_guard_output("no verdict").checked


# --- OCR evidence ----------------------------------------------------------------

DOCLING_TEXT = "Invoice No: INV-1042\nGSTIN: 27AAAAA0000A1Z5\nSubtotal INR 10,000.00\nTotal INR 11,800.00"


def test_evidence_passes_when_values_appear():
    result = validate_document_evidence(make_invoice(), DOCLING_TEXT)
    assert result.status == "pass"


def test_evidence_holds_when_total_is_not_in_document():
    result = validate_document_evidence(make_invoice(total="18000.00"), DOCLING_TEXT)
    assert result.status == "hold"
    assert "total 18000.00" in result.reason


def test_evidence_reads_indian_digit_grouping():
    text = "Invoice No: INV-1042 GSTIN 27AAAAA0000A1Z5 Grand total 1,18,000.00"
    assert validate_document_evidence(make_invoice(total="118000.00"), text).status == "pass"


def test_evidence_not_run_without_text():
    assert validate_document_evidence(make_invoice(), None) is None


# --- HSN search + rerank ------------------------------------------------------------


def test_hsn_uses_semantic_search_when_available():
    def similarity(query, texts):
        return {text: (0.9 if text.startswith("Registers") else 0.1) for text in texts}

    result = validate_hsn_predictions(make_invoice(), similarity=similarity)
    assert result.status == "pass"
    assert result.matches[0].source == "sie_search"
    assert "SIE semantic search" in result.reason


def test_hsn_keeps_retrieval_order_when_reranker_is_down():
    result = validate_hsn_predictions(make_invoice(), reranker=lambda description, candidates: None)
    assert result.status == "pass"
    assert result.matches[0].code == "4820"
    assert "catalogue" in result.reason


# --- blocked ITC classification -------------------------------------------------------


def test_classifier_flags_blocked_itc(sie_on, monkeypatch):
    use_client(monkeypatch, FakeClient(extract={"classifications": [{"label": "club, gym or health membership", "score": 0.95}]}))
    # Not caught by the keyword list, so only the classifier can flag it.
    result = validate_blocked_categories(make_invoice(description="Annual fitness centre subscription"), classifier=sie_classify.classify_blocked_itc)
    assert result.status == "hold"
    assert "section 17(5)" in result.reason


def test_classifier_ignores_low_confidence_and_business_items(sie_on, monkeypatch):
    use_client(monkeypatch, FakeClient(extract={"classifications": [{"label": "business goods or services", "score": 0.7}, {"label": "food and beverages", "score": 0.2}]}))
    assert validate_blocked_categories(make_invoice(), classifier=sie_classify.classify_blocked_itc).status == "pass"


# --- vendor and payer matching -----------------------------------------------------------


def test_semantic_party_match_only_suggests():
    result = match_party("SHRMA TRDRS", ["Sharma Traders & Co.", "Gupta Wholesale"], similarity=lambda q, names: {"Sharma Traders & Co.": 0.82, "Gupta Wholesale": 0.3})
    assert result.status == "needs_clarification"
    assert result.candidates[0].name == "Sharma Traders & Co."


def test_spelling_match_unchanged_with_similarity():
    result = match_party("Sharma Trd", ["Sharma Traders & Co.", "Gupta Wholesale"], similarity=lambda q, names: {})
    assert result.status == "matched"


OPEN = [OpenInvoice(invoice_number="INV-1042", supplier_name="Sharma Traders & Co.", total_amount=Decimal(11800))]


def _payment(narration, payer="Sharma Traders & Co.", amount="5000"):
    return PaymentRecord(transaction_date=date(2026, 12, 5), utr="UTR-1", payer_name=payer, amount=Decimal(amount), narration=narration)


def test_entity_reference_with_exact_number_matches():
    match = match_payment(_payment("part payment", payer="S Traders"), OPEN, extra_references={"INV-1042"})
    assert match.status == "partial"
    assert match.amount_due == Decimal(6800)


def test_entity_reference_with_digits_only_needs_clarification():
    match = match_payment(_payment("against bill 1042", payer="S Traders"), OPEN, extra_references={"1042"})
    assert match.status == "needs_clarification"
    assert "INV-1042" in match.reason


def test_similar_payer_needs_clarification():
    match = match_payment(_payment("upi", payer="SHARMA TRD CO"), OPEN, payer_similarity=lambda q, names: {"Sharma Traders & Co.": 0.86})
    assert match.status == "needs_clarification"


def test_entities_adapter_normalises_references(sie_on, monkeypatch):
    use_client(monkeypatch, FakeClient(extract={"entities": [
        {"label": "bill number", "text": "bill 7781", "score": 0.76},
        {"label": "invoice number", "text": "INV-1042", "score": 0.99},
        {"label": "bill number", "text": "no digits", "score": 0.9},
        {"label": "invoice number", "text": "999", "score": 0.3},
    ]}))
    assert sie_entities.invoice_references("x") == {"7781", "INV-1042"}


# --- PII redaction ----------------------------------------------------------------------------


def test_pii_redaction_merges_overlapping_spans(sie_on, monkeypatch):
    text = "Call 9876543210, account 123456789012"
    use_client(monkeypatch, FakeClient(extract={"entities": [
        {"label": "phone number", "start": 5, "end": 15, "score": 0.97},
        {"label": "account number", "start": 17, "end": 37, "score": 0.98},
        {"label": "account number", "start": 25, "end": 37, "score": 0.95},
    ]}))
    redacted = sie_pii.redact_text(text)
    assert "9876543210" not in redacted and "123456789012" not in redacted
    assert redacted.count("ACCOUNT NUMBER REDACTED") == 1


def test_pii_falls_back_to_local_regex_without_sie():
    redacted = sie_pii.redact_text("Call 9876543210, a/c 123456789012, invoice INV-1042 for 11800")
    assert "[PHONE REDACTED]" in redacted
    assert "[ACCOUNT NUMBER REDACTED]" in redacted
    assert "INV-1042 for 11800" in redacted


# --- translation and reminders -----------------------------------------------------------------

PARTIAL = None


def _partial():
    from infer.rules.payment_matching import PaymentMatch

    return PaymentMatch(utr="U", status="partial", invoice_number="INV-1042", invoice_total=Decimal(11800), amount_received=Decimal("5000.00"), amount_due=Decimal("6800.00"), reason="r")


def test_translation_rejected_when_numbers_change(sie_on, monkeypatch):
    use_client(monkeypatch, FakeClient(generate={"text": "INV-1042 के लिए 5000 मिले, बाकी 6000"}))
    assert sie_translate.translate("Received INR 5000.00 for INV-1042, balance INR 6800.00.", "marathi") is None


def test_translation_accepted_when_numbers_match(sie_on, monkeypatch):
    use_client(monkeypatch, FakeClient(generate={"text": "INV-1042 साठी 5000 मिळाले, बाकी 6800"}))
    assert sie_translate.translate("Received INR 5000.00 for INV-1042, balance INR 6800.00.", "marathi")


def test_translation_check_reads_devanagari_digits():
    assert sie_translate.numbers_preserved("Balance INR 6800.00 on INV-1042", "INV-1042 वर ६८०० बाकी")
    assert not sie_translate.numbers_preserved("Balance INR 6800.00", "बाकी ६०००")


def test_reminders_follow_party_language():
    assert "Baaki balance INR 6800.00" in build_payment_reminder("Sharma", _partial(), language="hinglish")
    assert "शेष राशि" in build_payment_reminder("Gupta", _partial(), language="hindi")
    translated = build_payment_reminder("Patil", _partial(), language="marathi", translator=lambda text, language: "MARATHI " + text)
    assert translated.startswith("MARATHI")
    english = build_payment_reminder("Patil", _partial(), language="marathi", translator=lambda text, language: None)
    assert english.startswith("Hello Patil")
