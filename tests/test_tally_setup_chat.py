import re

import pytest

from infer import api
from infer.tally import setup_service
from infer.tally.setup_chat import (
    STEP_FIELDS,
    TEXT,
    advance_setup,
    is_setup_request,
    start_setup,
)

EMPTY = {name: None for name in ("company_name", "company_gstin", "voucher_type", "purchase_ledger", "cgst_ledger", "sgst_ledger", "igst_ledger", "round_off_ledger")}


def run(answers, current=None):
    turn = start_setup(current or EMPTY, [])
    replies = [turn.reply]
    for answer in answers:
        turn = advance_setup(turn.session, answer)
        replies.append(turn.reply)
    return turn, replies


@pytest.mark.parametrize(
    "text",
    ["Set up Tally", "setup tallyprime", "Tally details", "change Tally GSTIN", "update TallyPrime ledgers", "tally settings"],
)
def test_setup_requests_are_recognised(text):
    assert is_setup_request(text)


@pytest.mark.parametrize("text", ["Export to TallyPrime", "export to tally json", "add this invoice to tally", "send payment reminder"])
def test_export_and_other_messages_do_not_start_setup(text):
    assert not is_setup_request(text)


def test_full_setup_saves_only_after_confirmation():
    turn, replies = run(
        [
            "Demo Retail Pvt Ltd",
            "27aabcd1234e1z5",
            "skip",
            "Purchase Accounts",
            "Input CGST {rate}%",
            "Input SGST {rate}%",
            "skip",
            "skip",
            "Sharma Traders & Co. = Sharma Traders\nGupta Paper = Gupta Paper Mart",
        ]
    )
    assert turn.save is None
    assert "1. Company: Demo Retail Pvt Ltd" in replies[-1]
    assert "2. GSTIN: 27AABCD1234E1Z5" in replies[-1]
    assert "3. Voucher type: Purchase (default)" in replies[-1]
    assert "Sharma Traders & Co. → Sharma Traders" in replies[-1]

    saved = advance_setup(turn.session, "SAVE")
    assert saved.status == "saved"
    assert saved.session is None
    assert saved.save == {
        "company_name": "Demo Retail Pvt Ltd",
        "company_gstin": "27AABCD1234E1Z5",
        "voucher_type": None,
        "purchase_ledger": "Purchase Accounts",
        "cgst_ledger": "Input CGST {rate}%",
        "sgst_ledger": "Input SGST {rate}%",
        "igst_ledger": None,
        "round_off_ledger": None,
    }
    assert saved.suppliers == [
        {"supplier_name": "Sharma Traders & Co.", "supplier_ledger": "Sharma Traders"},
        {"supplier_name": "Gupta Paper", "supplier_ledger": "Gupta Paper Mart"},
    ]


def test_gstin_is_required_and_validated():
    turn, replies = run(["skip", "skip"])
    assert "GSTIN is required" in replies[-1]
    assert turn.session["step"] == "company_gstin"
    turn = advance_setup(turn.session, "27ABC")
    assert "not a valid GSTIN" in turn.reply
    turn = advance_setup(turn.session, "99AABCD1234E1Z5")
    assert "not a GST state code" in turn.reply
    turn = advance_setup(turn.session, "clear")
    assert "can't be cleared" in turn.reply
    assert turn.session["step"] == "company_gstin"


def test_skip_keeps_existing_values_and_clear_removes_them():
    current = EMPTY | {"company_name": "Old Co", "company_gstin": "27AABCD1234E1Z5", "purchase_ledger": "Purchase A/c"}
    turn, _ = run(["skip", "skip", "skip", "clear", *["skip"] * 5], current)
    assert turn.session["step"] == "review"
    saved = advance_setup(turn.session, "save")
    assert saved.save["company_name"] == "Old Co"
    assert saved.save["company_gstin"] == "27AABCD1234E1Z5"
    assert saved.save["purchase_ledger"] is None


def test_review_number_edits_one_answer_then_returns_to_review():
    turn, _ = run(["Demo Co", "27AABCD1234E1Z5", *["skip"] * 7])
    turn = advance_setup(turn.session, "4")
    assert turn.reply.startswith("4/9 Which ledger should purchases be posted to?")
    turn = advance_setup(turn.session, "Purchase Accounts")
    assert turn.session["step"] == "review"
    assert "4. Purchase ledger: Purchase Accounts" in turn.reply


def test_cancel_discards_everything():
    turn, _ = run(["Demo Co", "cancel"])
    assert turn.status == "cancelled"
    assert turn.session is None
    assert turn.save is None
    assert "Nothing was changed" in turn.reply


def test_bad_supplier_line_and_unsafe_names_are_rejected():
    turn, _ = run(["Demo Co", "27AABCD1234E1Z5", *["skip"] * 6])
    assert turn.session["step"] == "suppliers"
    turn = advance_setup(turn.session, "Sharma Traders")
    assert "Supplier name = Ledger name" in turn.reply
    turn = advance_setup(turn.session, "Sharma = <LEDGER>")
    assert "can't contain" in turn.reply
    assert turn.session["step"] == "suppliers"


def test_question_shows_progress_and_current_value():
    turn = start_setup(EMPTY | {"company_gstin": "27AABCD1234E1Z5"}, [{"supplier_key": "x"}])
    assert "1/9" in turn.reply
    turn = advance_setup(turn.session, "skip")
    assert "Current: 27AABCD1234E1Z5" in turn.reply
    assert len(STEP_FIELDS) == 9


class FakeStore:
    def __init__(self, monkeypatch):
        self.sessions = {}
        self.saved = []
        monkeypatch.setattr(setup_service, "get_tally_setup_session", self.sessions.get)
        monkeypatch.setattr(setup_service, "save_tally_setup_session", self.sessions.__setitem__)
        monkeypatch.setattr(setup_service, "delete_tally_setup_session", lambda key: self.sessions.pop(key, None))
        monkeypatch.setattr(setup_service, "get_tally_settings", lambda: dict(EMPTY))
        monkeypatch.setattr(setup_service, "list_tally_supplier_ledgers", list)

        def save(values, suppliers, actor, conversation_id):
            self.saved.append((values, suppliers, actor, conversation_id))
            self.sessions.pop(conversation_id, None)

        monkeypatch.setattr(setup_service, "save_tally_setup", save)


def test_service_persists_session_and_saves_with_supplier_keys(monkeypatch):
    store = FakeStore(monkeypatch)
    assert setup_service.handle_tally_setup_text("c1", "hello", "chat_operator") is None
    first = setup_service.handle_tally_setup_text("c1", "set up tally", "chat_operator")
    assert first["data"] == {"status": "in_progress", "active": True, "step": "company_name"}
    for answer in ["Demo Co", "27AABCD1234E1Z5", *["skip"] * 6, "Sharma Traders & Co. = Sharma Traders"]:
        setup_service.handle_tally_setup_text("c1", answer, "chat_operator")
    done = setup_service.handle_tally_setup_text("c1", "save", "chat_operator")
    assert done["data"]["status"] == "saved"
    assert done["data"]["active"] is False
    values, suppliers, actor, conversation_id = store.saved[0]
    assert values["company_gstin"] == "27AABCD1234E1Z5"
    assert suppliers[0]["supplier_key"] == "sharma traders and co"
    assert (actor, conversation_id) == ("chat_operator", "c1")
    assert store.sessions == {}


def test_simulator_routes_setup_before_other_intents(monkeypatch):
    calls = []
    monkeypatch.setattr(api.settings, "app_env", "local")
    monkeypatch.setattr(
        api,
        "handle_tally_setup_text",
        lambda conversation_id, text, actor, language_hint: calls.append((conversation_id, text, actor, language_hint))
        or {"reply": "1/9 ...", "intent": "tally_setup", "language": "hinglish", "data": {"status": "in_progress", "active": True, "step": "company_name"}},
    )
    result = api.simulate_dashboard_chat({"message": "yes", "language": "hinglish"})
    assert result["intent"] == "tally_setup"
    assert result["language"] == "hinglish"
    assert result["data"]["active"] is True
    assert calls == [("simulator:default", "yes", "chat_operator", "hinglish")]


@pytest.mark.parametrize(
    ("admins", "sender", "expected"),
    [
        ("", "919876543210", False),
        ("+91 98765 43210", "919876543210", True),
        ("919876543210,918888888888", "whatsapp:+918888888888", True),
        ("919876543210", "917777777777", False),
    ],
)
def test_only_owner_numbers_can_change_tally_over_whatsapp(monkeypatch, admins, sender, expected):
    monkeypatch.setattr(api.settings, "whatsapp_admin_numbers", admins)
    assert api.is_whatsapp_admin(sender) is expected


# --- Hinglish and Hindi -----------------------------------------------------


@pytest.mark.parametrize("text", ["Tally setup karna hai", "tally ki details bharni hai", "टैली सेटअप करें", "सेट करो tally"])
def test_hinglish_and_hindi_setup_requests_are_recognised(text):
    assert is_setup_request(text)


def test_every_string_has_all_three_languages():
    for key, versions in TEXT.items():
        assert len(versions) == 3 and all(versions), key
        # Placeholders must match, or a translation would raise KeyError.
        placeholders = [sorted(set(re.findall(r"\{(\w+)\}", version)) - {"rate"}) for version in versions]
        assert placeholders[0] == placeholders[1] == placeholders[2], key


def test_hindi_setup_runs_end_to_end_with_hindi_commands():
    turn = start_setup(EMPTY, [], "hindi")
    assert "चलिए TallyPrime यहीं चैट में सेट करते हैं" in turn.reply
    assert "1/9 TallyPrime में कंपनी का नाम" in turn.reply
    turn = advance_setup(turn.session, "छोड़ें")
    assert "2/9 आपकी कंपनी का GSTIN क्या है?" in turn.reply
    turn = advance_setup(turn.session, "27ABC")
    assert "सही GSTIN नहीं है" in turn.reply
    turn = advance_setup(turn.session, "27AABCD1234E1Z5")
    for _ in range(7):  # voucher type, 5 ledgers, suppliers
        turn = advance_setup(turn.session, "आगे")
    assert turn.session["step"] == "review"
    assert "2. GSTIN: 27AABCD1234E1Z5" in turn.reply
    assert "3. वाउचर टाइप: Purchase (डिफ़ॉल्ट)" in turn.reply
    saved = advance_setup(turn.session, "हाँ")
    assert saved.status == "saved"
    assert saved.language == "hindi"
    assert saved.reply.startswith("TallyPrime विवरण सेव हो गए।")


def test_hinglish_cancel_and_errors():
    turn = start_setup(EMPTY, [], "hinglish")
    assert "Main 9 chhote sawaal poochunga" in turn.reply
    turn = advance_setup(turn.session, "chhodo")
    turn = advance_setup(turn.session, "skip")
    assert "Invoice export karne ke liye GSTIN zaroori hai." in turn.reply
    turn = advance_setup(turn.session, "radd karo")
    assert turn.status == "cancelled"
    assert turn.reply == "TallyPrime setup cancel ho gaya. Kuch nahi badla."


def test_language_can_be_switched_mid_setup():
    turn = start_setup(EMPTY, [])
    turn = advance_setup(turn.session, "Demo Co")
    turn = advance_setup(turn.session, "hinglish")
    assert turn.reply.startswith("Theek hai, ab Hinglish mein baat karte hain.")
    assert "2/9 Aapki company ka GSTIN kya hai?" in turn.reply
    assert turn.session["draft"]["company_name"] == "Demo Co"
    assert turn.session["step"] == "company_gstin"


@pytest.mark.parametrize(
    ("text", "hint", "expected"),
    [
        ("Set up Tally", None, "english"),
        ("Set up Tally", "hinglish", "hinglish"),
        ("Tally setup karna hai", None, "hinglish"),
        ("टैली सेटअप करें", "english", "hindi"),
        ("Set up Tally", "klingon", "english"),
    ],
)
def test_setup_language_uses_request_then_conversation(text, hint, expected):
    assert setup_service.setup_language(text, hint) == expected


def test_service_reports_session_language(monkeypatch):
    FakeStore(monkeypatch)
    first = setup_service.handle_tally_setup_text("c2", "Set up Tally", "chat_operator", "hindi")
    assert first["language"] == "hindi"
    second = setup_service.handle_tally_setup_text("c2", "Demo Co", "chat_operator")
    assert second["language"] == "hindi"
    assert second["reply"].startswith("2/9 आपकी कंपनी का GSTIN")