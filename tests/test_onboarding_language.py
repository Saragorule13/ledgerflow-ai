from infer import api, onboarding
from infer.schemas.inbound import InboundMessage

GSTIN = "27AABCU9603R1ZM"


class OnboardingStore:
    def __init__(self):
        self.sessions = {}
        self.profile = None
        self.chat_sessions = []
        self.parties = []
        self.contacts = []

    def install(self, monkeypatch, *, application_module=None):
        def get_session(sender):
            session = self.sessions.get(sender)
            return dict(session) if session else None

        def save_session(
            sender,
            state,
            party_name=None,
            gstin=None,
            language=None,
            bookkeeping_software=None,
            metadata=None,
        ):
            previous = self.sessions.get(sender) or {}
            self.sessions[sender] = {
                "phone_number": sender,
                "state": state,
                "party_name": party_name or previous.get("party_name"),
                "gstin": gstin or previous.get("gstin"),
                "language": language or previous.get("language"),
                "bookkeeping_software": bookkeeping_software
                or previous.get("bookkeeping_software"),
                "metadata": metadata
                if metadata is not None
                else previous.get("metadata", {}),
            }

        def delete_session(sender):
            self.sessions.pop(sender, None)

        def get_profile():
            return dict(self.profile) if self.profile else None

        def save_profile(
            *,
            business_name,
            gstin,
            owner_phone,
            bookkeeping_software=None,
            status="pending",
        ):
            previous = self.profile or {}
            self.profile = {
                "business_name": business_name,
                "gstin": gstin,
                "bookkeeping_software": bookkeeping_software
                or previous.get("bookkeeping_software"),
                "owner_phone": owner_phone or previous.get("owner_phone"),
                "status": status,
            }
            return dict(self.profile)

        def complete_profile(bookkeeping_software):
            self.profile = (self.profile or {}) | {
                "bookkeeping_software": bookkeeping_software,
                "status": "complete",
            }
            return dict(self.profile)

        monkeypatch.setattr(onboarding, "get_whatsapp_onboarding", get_session)
        monkeypatch.setattr(onboarding, "save_whatsapp_onboarding", save_session)
        monkeypatch.setattr(onboarding, "delete_whatsapp_onboarding", delete_session)
        monkeypatch.setattr(onboarding, "get_business_profile", get_profile)
        monkeypatch.setattr(onboarding, "save_business_profile", save_profile)
        monkeypatch.setattr(onboarding, "complete_business_profile", complete_profile)
        monkeypatch.setattr(
            onboarding,
            "save_chat_session",
            lambda conversation_id, context: self.chat_sessions.append(context),
        )
        monkeypatch.setattr(
            onboarding,
            "register_party_from_chat",
            lambda *args: self.parties.append(args),
        )
        monkeypatch.setattr(
            onboarding,
            "save_whatsapp_contact",
            lambda *args, **kwargs: self.contacts.append((args, kwargs)),
        )
        monkeypatch.setattr(
            onboarding, "delete_tally_setup_session", lambda conversation_id: None
        )
        if application_module is not None:
            monkeypatch.setattr(application_module, "get_whatsapp_onboarding", get_session)


def test_simulator_onboarding_collects_language_and_bookkeeping(monkeypatch):
    monkeypatch.setattr(api.settings, "app_env", "local")
    store = OnboardingStore()
    store.install(monkeypatch, application_module=api)
    monkeypatch.setattr(api, "get_chat_session", lambda conversation_id: None)
    monkeypatch.setattr(api, "get_pending_approval_runs", list)

    first = api.simulate_dashboard_chat({"message": "start"})
    assert first["data"]["stage"] == "awaiting_language"
    assert "2. हिंदी" in first["reply"]

    second = api.simulate_dashboard_chat({"message": "2"})
    assert second["language"] == "hindi"
    assert second["data"]["stage"] == "awaiting_business_name"
    assert store.sessions["simulator:default"]["language"] == "hindi"

    third = api.simulate_dashboard_chat({"message": "Demo Co"})
    assert third["data"]["stage"] == "awaiting_gstin"
    assert "GSTIN" in third["reply"]

    fourth = api.simulate_dashboard_chat({"message": GSTIN})
    assert fourth["data"]["stage"] == "awaiting_bookkeeping"
    assert "TallyPrime" in fourth["reply"]
    assert "Zoho Books" in fourth["reply"]
    assert "None" in fourth["reply"]
    assert store.profile["business_name"] == "Demo Co"
    assert store.profile["status"] == "pending"

    fifth = api.simulate_dashboard_chat({"message": "3"})
    assert fifth["data"]["stage"] == "complete"
    assert fifth["data"]["bookkeeping_software"] == "none"
    assert "Demo Co" in fifth["reply"]
    assert store.parties[-1] == ("Demo Co", GSTIN, "hindi")
    assert any(context.get("language") == "hindi" for context in store.chat_sessions)
    assert store.profile["bookkeeping_software"] == "none"
    assert store.profile["status"] == "complete"
    assert "simulator:default" not in store.sessions


def test_live_onboarding_saves_contact_after_bookkeeping_choice(monkeypatch):
    sent = []
    store = OnboardingStore()
    store.sessions["919999999999"] = {
        "phone_number": "919999999999",
        "state": "awaiting_gstin",
        "party_name": "Demo Co",
        "gstin": None,
        "language": "hindi",
        "bookkeeping_software": None,
        "metadata": {},
    }

    monkeypatch.setattr(api, "get_whatsapp_contact", lambda sender: None)
    store.install(monkeypatch, application_module=api)
    monkeypatch.setattr(api, "send_whatsapp_text", lambda *args: sent.append(args))
    monkeypatch.setattr(
        api, "update_whatsapp_message", lambda *args, **kwargs: None
    )

    api.handle_whatsapp_text(
        InboundMessage(
            message_id="m1",
            sender_id="919999999999",
            message_type="text",
            text=GSTIN,
        ),
        {},
    )
    assert store.sessions["919999999999"]["state"] == "awaiting_bookkeeping"
    assert store.contacts == []

    api.handle_whatsapp_text(
        InboundMessage(
            message_id="m2",
            sender_id="919999999999",
            message_type="text",
            text="none",
        ),
        {},
    )
    args, kwargs = store.contacts[-1]
    assert args == ("919999999999", "Demo Co", GSTIN)
    assert kwargs["language"] == "hindi"
    assert store.parties[-1] == ("Demo Co", GSTIN, "hindi")
    assert any(context.get("language") == "hindi" for context in store.chat_sessions)
    assert "919999999999" not in store.sessions
    assert sent and "Demo Co" in sent[-1][1]
