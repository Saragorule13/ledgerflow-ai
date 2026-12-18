from test_onboarding_language import GSTIN, OnboardingStore

from infer import onboarding
from infer.zoho.errors import ZohoEncryptionRequired, ZohoNotConfigured


def bookkeeping_session(store, sender="919999999999", language="english"):
    store.sessions[sender] = {
        "phone_number": sender,
        "state": "awaiting_bookkeeping",
        "party_name": "Demo Co",
        "gstin": GSTIN,
        "language": language,
        "bookkeeping_software": None,
        "metadata": {},
    }
    store.profile = {
        "business_name": "Demo Co",
        "gstin": GSTIN,
        "bookkeeping_software": None,
        "owner_phone": sender,
        "status": "pending",
    }
    return sender


def test_onboarding_tally_prefills_company_and_saves(monkeypatch):
    store = OnboardingStore()
    store.install(monkeypatch)
    sender = bookkeeping_session(store)
    begun = []
    handled = []
    monkeypatch.setattr(
        onboarding,
        "begin_tally_setup",
        lambda conversation_id, actor, language, **kwargs: begun.append(
            (conversation_id, actor, language, kwargs)
        )
        or {
            "reply": "3/9 Which voucher type?",
            "intent": "tally_setup",
            "language": language,
            "data": {"status": "in_progress", "active": True, "step": "voucher_type"},
        },
    )
    monkeypatch.setattr(
        onboarding,
        "handle_tally_setup_text",
        lambda conversation_id, text, actor, language_hint=None: handled.append(
            (conversation_id, text, actor, language_hint)
        )
        or {
            "reply": "TallyPrime details saved.",
            "intent": "tally_setup",
            "language": "english",
            "data": {"status": "saved", "active": False, "step": None},
        },
    )

    first = onboarding.handle_onboarding_message(
        sender, "whatsapp:919999999999", "tally", "english", channel="whatsapp"
    )
    assert first["data"]["stage"] == "bookkeeping_tally"
    assert "already filled in" in first["reply"]
    assert "3/9 Which voucher type?" in first["reply"]
    assert begun[0][0] == "whatsapp:919999999999"
    assert begun[0][1] == "whatsapp:919999999999"
    assert begun[0][3] == {
        "preset": {"company_name": "Demo Co", "company_gstin": GSTIN},
        "start_step": "voucher_type",
    }
    assert store.sessions[sender]["state"] == "bookkeeping_tally"

    second = onboarding.handle_onboarding_message(
        sender, "whatsapp:919999999999", "save", "english", channel="whatsapp"
    )
    assert second["data"]["stage"] == "complete"
    assert second["data"]["bookkeeping_software"] == "tally"
    assert "TallyPrime details saved." in second["reply"]
    assert store.profile["bookkeeping_software"] == "tally"
    assert store.profile["status"] == "complete"
    assert store.contacts[-1][0] == ("919999999999", "Demo Co", GSTIN)
    assert store.parties[-1] == ("Demo Co", GSTIN, "english")
    assert handled[-1][0:3] == (
        "whatsapp:919999999999",
        "save",
        "whatsapp:919999999999",
    )


def test_onboarding_tally_cancel_returns_to_bookkeeping_menu(monkeypatch):
    store = OnboardingStore()
    store.install(monkeypatch)
    sender = bookkeeping_session(store)
    store.sessions[sender]["state"] = "bookkeeping_tally"
    monkeypatch.setattr(
        onboarding,
        "handle_tally_setup_text",
        lambda *args, **kwargs: {
            "reply": "TallyPrime setup cancelled. Nothing was changed.",
            "intent": "tally_setup",
            "language": "english",
            "data": {"status": "cancelled", "active": False, "step": None},
        },
    )
    result = onboarding.handle_onboarding_message(
        sender, "whatsapp:919999999999", "cancel", "english", channel="whatsapp"
    )
    assert result["data"]["stage"] == "awaiting_bookkeeping"
    assert "TallyPrime" in result["reply"]
    assert "Zoho Books" in result["reply"]
    assert store.sessions[sender]["state"] == "awaiting_bookkeeping"
    assert store.profile["status"] == "pending"


def test_onboarding_zoho_unavailable_keeps_bookkeeping_choice(monkeypatch):
    store = OnboardingStore()
    store.install(monkeypatch)
    sender = bookkeeping_session(store)
    monkeypatch.setattr(
        onboarding,
        "start_zoho_oauth",
        lambda **kwargs: (_ for _ in ()).throw(
            ZohoEncryptionRequired("Enable privacy encryption first.")
        ),
    )
    result = onboarding.handle_onboarding_message(
        sender, "whatsapp:919999999999", "zoho", "english", channel="whatsapp"
    )
    assert result["data"]["stage"] == "awaiting_bookkeeping"
    assert "not available" in result["reply"]
    assert store.sessions[sender]["state"] == "awaiting_bookkeeping"


def test_onboarding_zoho_full_chat_setup(monkeypatch):
    store = OnboardingStore()
    store.install(monkeypatch)
    sender = bookkeeping_session(store)
    zoho = {
        "connected": False,
        "organizations": [],
        "organization_id": None,
        "organization_name": None,
        "saved": [],
    }

    def fake_status():
        return {
            "configured": True,
            "encryption_ready": True,
            "connected": zoho["connected"],
            "connection_status": "connected" if zoho["connected"] else "disconnected",
            "organizations": zoho["organizations"],
            "organization_id": zoho["organization_id"],
            "organization_name": zoho["organization_name"],
            "settings": {},
        }

    def fake_start(flow="settings", conversation_id=None):
        zoho["oauth_args"] = (flow, conversation_id)
        return {
            "authorize_url": "https://accounts.zoho.in/oauth/v2/auth?state=xyz",
            "data_center": "in",
            "flow": flow,
        }

    def fake_save(payload, actor="dashboard_operator"):
        zoho["saved"].append(payload)
        zoho["oauth_args"] = zoho.get("oauth_args")
        if "organization_id" in payload:
            org = next(
                (
                    item
                    for item in zoho["organizations"]
                    if item["organization_id"] == payload["organization_id"]
                ),
                None,
            )
            zoho["organization_id"] = payload["organization_id"]
            zoho["organization_name"] = org.get("organization_name") if org else ""
        return {"settings": {}, "status": fake_status()}

    def fake_masters():
        return {
            "accounts": [
                {
                    "account_id": "ACC-P",
                    "account_name": "Purchase Accounts",
                    "account_type": "expense",
                    "is_active": True,
                },
                {
                    "account_id": "ACC-F",
                    "account_name": "Freight Charges",
                    "account_type": "expense",
                    "is_active": True,
                },
                {
                    "account_id": "ACC-O",
                    "account_name": "Other Charges",
                    "account_type": "expense",
                    "is_active": True,
                },
                {
                    "account_id": "ACC-C",
                    "account_name": "Cess",
                    "account_type": "expense",
                    "is_active": True,
                },
                {
                    "account_id": "ACC-R",
                    "account_name": "Rent",
                    "account_type": "expense",
                    "is_active": True,
                },
            ],
            "taxes": [
                {"tax_id": "T5", "tax_name": "GST 5%", "tax_percentage": 5, "tax_type": "tax_group"},
                {"tax_id": "T12", "tax_name": "GST 12%", "tax_percentage": 12, "tax_type": "tax_group"},
                {"tax_id": "T18A", "tax_name": "GST 18%", "tax_percentage": 18, "tax_type": "tax_group"},
                {"tax_id": "T18B", "tax_name": "GST 18% Old", "tax_percentage": 18, "tax_type": "tax_group"},
                {"tax_id": "T28", "tax_name": "GST 28%", "tax_percentage": 28, "tax_type": "tax_group"},
            ],
        }

    monkeypatch.setattr(onboarding, "get_zoho_status", fake_status)
    monkeypatch.setattr(onboarding, "start_zoho_oauth", fake_start)
    monkeypatch.setattr(onboarding, "save_zoho_mapping", fake_save)
    monkeypatch.setattr(onboarding, "get_zoho_masters", fake_masters)

    first = onboarding.handle_onboarding_message(
        sender, "whatsapp:919999999999", "2", "english", channel="whatsapp"
    )
    assert first["data"]["stage"] == "bookkeeping_zoho_oauth"
    assert zoho["oauth_args"] == ("onboarding", "whatsapp:919999999999")
    assert "https://accounts.zoho.in/oauth/v2/auth?state=xyz" in first["reply"]

    waiting = onboarding.handle_onboarding_message(
        sender, "whatsapp:919999999999", "DONE", "english", channel="whatsapp"
    )
    assert waiting["data"]["stage"] == "bookkeeping_zoho_oauth"
    assert "don't see a Zoho Books connection" in waiting["reply"]

    zoho["connected"] = True
    zoho["organizations"] = [
        {"organization_id": "ORG1", "organization_name": "Demo Books"}
    ]
    org = onboarding.handle_onboarding_message(
        sender, "whatsapp:919999999999", "DONE", "english", channel="whatsapp"
    )
    assert org["data"]["stage"] == "bookkeeping_zoho_purchase"
    assert "Purchase Accounts" in org["reply"]
    assert zoho["saved"][-1] == {"organization_id": "ORG1"}

    chosen = onboarding.handle_onboarding_message(
        sender, "whatsapp:919999999999", "skip", "english", channel="whatsapp"
    )
    assert chosen["data"]["stage"] == "bookkeeping_zoho_tax"
    assert "GST 18%" in chosen["reply"]
    assert "GST 18% Old" in chosen["reply"]

    tax = onboarding.handle_onboarding_message(
        sender, "whatsapp:919999999999", "1", "english", channel="whatsapp"
    )
    assert tax["data"]["stage"] == "bookkeeping_zoho_review"
    assert "Demo Books" in tax["reply"]
    assert "Purchase Accounts" in tax["reply"]
    assert "18% → GST 18%" in tax["reply"]
    assert "Freight Charges" in tax["reply"]

    saved = onboarding.handle_onboarding_message(
        sender, "whatsapp:919999999999", "SAVE", "english", channel="whatsapp"
    )
    assert saved["data"]["stage"] == "complete"
    assert saved["data"]["bookkeeping_software"] == "zoho"
    assert "Zoho Books" in saved["reply"]
    assert store.profile["bookkeeping_software"] == "zoho"
    assert store.profile["status"] == "complete"
    final = zoho["saved"][-1]
    assert final["organization_id"] == "ORG1"
    assert final["purchase_account_id"] == "ACC-P"
    assert final["freight_account_id"] == "ACC-F"
    assert final["other_charges_account_id"] == "ACC-O"
    assert final["cess_account_id"] == "ACC-C"
    assert final["company_gstin"] == GSTIN
    assert final["tax_map"]["18"] == {"tax_id": "T18A", "name": "GST 18%"}
    assert final["tax_map"]["5"]["tax_id"] == "T5"
    assert store.contacts[-1][0] == ("919999999999", "Demo Co", GSTIN)
    assert store.parties[-1] == ("Demo Co", GSTIN, "english")
    assert sender not in store.sessions


def test_onboarding_zoho_multiple_orgs_and_cancel(monkeypatch):
    store = OnboardingStore()
    store.install(monkeypatch)
    sender = bookkeeping_session(store)
    zoho = {
        "connected": True,
        "organizations": [
            {"organization_id": "ORG1", "organization_name": "One Books"},
            {"organization_id": "ORG2", "organization_name": "Two Books"},
        ],
        "organization_id": None,
        "organization_name": None,
        "saved": [],
    }
    monkeypatch.setattr(
        onboarding,
        "get_zoho_status",
        lambda: {
            "configured": True,
            "encryption_ready": True,
            "connected": True,
            "connection_status": "connected",
            "organizations": zoho["organizations"],
            "organization_id": zoho["organization_id"],
            "organization_name": zoho["organization_name"],
            "settings": {},
        },
    )
    monkeypatch.setattr(
        onboarding,
        "save_zoho_mapping",
        lambda payload, actor="dashboard_operator": zoho["saved"].append(payload)
        or {"settings": {}, "status": {}},
    )
    monkeypatch.setattr(
        onboarding,
        "get_zoho_masters",
        lambda: {
            "accounts": [
                {"account_id": "ACC-P", "account_name": "Purchase Accounts", "account_type": "expense", "is_active": True}
            ],
            "taxes": [],
        },
    )
    store.sessions[sender]["state"] = "bookkeeping_zoho_oauth"
    blocked = onboarding.handle_onboarding_message(
        sender, "whatsapp:919999999999", "done", "english", channel="whatsapp"
    )
    assert blocked["data"]["stage"] == "bookkeeping_zoho_org"
    assert "One Books" in blocked["reply"]
    assert "Two Books" in blocked["reply"]

    chosen = onboarding.handle_onboarding_message(
        sender, "whatsapp:919999999999", "2", "english", channel="whatsapp"
    )
    assert chosen["data"]["stage"] == "bookkeeping_zoho_purchase"
    assert zoho["saved"][-1] == {"organization_id": "ORG2"}

    cancelled = onboarding.handle_onboarding_message(
        sender, "whatsapp:919999999999", "cancel", "english", channel="whatsapp"
    )
    assert cancelled["data"]["stage"] == "awaiting_bookkeeping"
    assert "Zoho Books setup cancelled" in cancelled["reply"]


def test_tally_setup_preset_starts_at_voucher_type():
    from infer.tally.setup_chat import start_setup

    turn = start_setup(
        {"company_name": None, "company_gstin": None},
        [],
        "english",
        preset={"company_name": "Demo Co", "company_gstin": GSTIN},
        start_step="voucher_type",
    )
    assert turn.session["step"] == "voucher_type"
    assert turn.session["draft"]["company_name"] == "Demo Co"
    assert turn.session["draft"]["company_gstin"] == GSTIN
    assert "3/9" in turn.reply
    assert "voucher type" in turn.reply.casefold()


def test_onboarding_owner_gate_protects_existing_business(monkeypatch):
    store = OnboardingStore()
    store.install(monkeypatch)
    store.profile = {
        "business_name": "Demo Co",
        "gstin": GSTIN,
        "bookkeeping_software": "tally",
        "owner_phone": "owner-phone",
        "status": "complete",
    }
    monkeypatch.setattr(onboarding, "delete_tally_setup_session", lambda cid: None)
    other = onboarding.handle_onboarding_message(
        "other-phone", "whatsapp:other", "START", "english", channel="whatsapp"
    )
    assert other["data"]["stage"] == "owner_only"
    assert "other-phone" not in store.sessions

    owner = onboarding.handle_onboarding_message(
        "owner-phone", "whatsapp:owner", "START", "english", channel="whatsapp"
    )
    assert owner["data"]["stage"] == "awaiting_language"
    assert store.sessions["owner-phone"]["state"] == "awaiting_language"

    simulator = onboarding.handle_onboarding_message(
        "simulator:default",
        "simulator:default",
        "START",
        "english",
        channel="simulator",
    )
    assert simulator["data"]["stage"] == "awaiting_language"


def test_admin_live_onboarding_replaces_simulator_owner_phone(monkeypatch):
    store = OnboardingStore()
    store.install(monkeypatch)
    store.profile = {
        "business_name": "Demo Co",
        "gstin": GSTIN,
        "bookkeeping_software": "tally",
        "owner_phone": "simulator:mmxp4ce9e0",
        "status": "complete",
    }
    store.sessions["919999999999"] = {
        "phone_number": "919999999999",
        "state": "awaiting_gstin",
        "party_name": "Live Owner Co",
        "language": "english",
        "metadata": {},
    }
    monkeypatch.setattr(onboarding, "_is_admin_number", lambda sender: sender == "919999999999")

    result = onboarding.handle_onboarding_message(
        "919999999999",
        "whatsapp:919999999999",
        GSTIN,
        "english",
        channel="whatsapp",
    )

    assert result["data"]["stage"] == "awaiting_bookkeeping"
    assert store.profile["owner_phone"] == "919999999999"


def test_onboarding_zoho_missing_config(monkeypatch):
    store = OnboardingStore()
    store.install(monkeypatch)
    sender = bookkeeping_session(store)
    monkeypatch.setattr(
        onboarding,
        "start_zoho_oauth",
        lambda **kwargs: (_ for _ in ()).throw(
            ZohoNotConfigured("Zoho Books is not configured.")
        ),
    )
    result = onboarding.handle_onboarding_message(
        sender, "whatsapp:919999999999", "zoho", "english", channel="whatsapp"
    )
    assert result["data"]["stage"] == "awaiting_bookkeeping"
    assert "not available" in result["reply"]
