import base64
from datetime import date
from decimal import Decimal
from urllib.parse import parse_qs

import pytest

from infer import api
from infer.config import get_settings
from infer.privacy.crypto import decrypt_text
from infer.schemas.invoice import InvoiceCandidate
from infer.zoho import service
from infer.zoho.bills import BillBuildError, build_bill_payload
from infer.zoho.client import ZohoClient
from infer.zoho.config import ZohoConfig, authorize_url, get_zoho_config
from infer.zoho.eligibility import check_zoho_bill_eligibility
from infer.zoho.errors import (
    ZohoAlreadyPushed,
    ZohoAPIError,
    ZohoAuthError,
    ZohoBlocked,
    ZohoConfigError,
    ZohoEncryptionRequired,
    ZohoRateLimitError,
)
from infer.zoho.mapping import (
    matching_contacts,
    normalise_tax_map,
    rate_key,
    tax_for_rate,
    zoho_place_of_supply,
)

TEST_CONFIG = ZohoConfig(
    data_center="in",
    accounts_base="https://accounts.zoho.in",
    api_base="https://www.zohoapis.in/books/v3",
    ui_base="https://books.zoho.in",
    client_id="client-id",
    client_secret="client-secret",
    redirect_uri="http://localhost:8000/zoho/oauth/callback",
)

ZOHO_SETTINGS = {
    "purchase_account_id": "ACC-PURCHASE",
    "purchase_account_name": "Purchases",
    "freight_account_id": "ACC-FREIGHT",
    "other_charges_account_id": "ACC-OTHER",
    "cess_account_id": "ACC-CESS",
    "tax_map": {"18": {"tax_id": "TAX18", "name": "GST 18%"}},
    "company_gstin": "27AABCD1234E1Z5",
    "updated_at": None,
}


def make_invoice(**overrides) -> InvoiceCandidate:
    data = {
        "supplier_name": "Sharma Traders & Co.",
        "supplier_gstin": "27AAAAA0000A1Z5",
        "invoice_number": "INV-1042",
        "invoice_date": "2026-12-15",
        "currency": "INR",
        "subtotal": "1000.00",
        "tax_amount": "180.00",
        "total_amount": "1180.00",
        "place_of_supply": "27",
        "line_items": [
            {
                "description": "Widget",
                "quantity": "2",
                "unit_price": "500",
                "tax_rate": "18",
                "hsn_code": "8479",
                "confidence": 0.99,
            }
        ],
        "confidence": 0.99,
        "source": "fake_fixture",
    }
    data.update(overrides)
    return InvoiceCandidate.model_validate(data)


def make_run(invoice: InvoiceCandidate, *, status: str = "posted", **overrides) -> dict:
    run = {
        "run_id": "run-1",
        "status": status,
        "candidate": invoice.model_dump(mode="json"),
        "ledger_entry": {"status": "posted"} if status == "posted" else None,
        "rule_results": [
            {"rule_name": "invoice_totals", "status": "pass", "reason": "ok"}
        ],
        "audit_events": [],
    }
    run.update(overrides)
    return run


class FakeTransport:
    def __init__(self, responses=None):
        self.responses = list(responses or [])
        self.calls: list[dict] = []

    def __call__(self, method, url, headers, body, timeout):
        self.calls.append(
            {
                "method": method,
                "url": url,
                "headers": headers,
                "body": body,
                "timeout": timeout,
            }
        )
        response = self.responses.pop(0) if self.responses else (200, b"{}")
        if callable(response):
            return response(method, url, headers, body)
        return response


class FakeApiClient:
    def __init__(
        self,
        *,
        contacts=None,
        bills=None,
        created_bill=None,
        created_contact=None,
        fail_create=None,
        fail_contact_gst=False,
        fail_bill_gst=False,
        organization=None,
    ):
        self.contacts = contacts or []
        self.bills = bills or []
        self.fail_contact_gst = fail_contact_gst
        self.fail_bill_gst = fail_bill_gst
        self.organization = organization or {"is_registered_for_gst": True}
        self.bill_payloads: list[dict] = []
        self.created_bill = created_bill or {
            "bill_id": "B-1",
            "bill_number": "INV-1042",
            "status": "open",
            "total": 1180,
            "vendor_name": "Sharma Traders & Co.",
            "date": "2026-12-15",
        }
        self.created_contact = created_contact
        self.fail_create = fail_create
        self.created_payload = None
        self.calls: list[tuple] = []

    def get_organization(self, access_token, organization_id):
        self.calls.append(("get_organization", organization_id))
        return self.organization

    def list_contacts(self, access_token, organization_id, *, search_text=None, **kwargs):
        self.calls.append(("list_contacts", search_text))
        return self.contacts

    def get_contact(self, access_token, organization_id, contact_id):
        self.calls.append(("get_contact", contact_id))
        return next(
            (
                item
                for item in self.contacts
                if str(item.get("contact_id")) == str(contact_id)
            ),
            {},
        )

    def create_contact(self, access_token, organization_id, payload):
        self.calls.append(("create_contact", payload))
        if self.fail_contact_gst and "gst_no" in payload:
            raise ZohoAPIError("Invalid Element gst_no", status_code=400)
        return self.created_contact or {
            "contact_id": "C-NEW",
            "contact_name": payload["contact_name"],
            "gst_no": payload.get("gst_no"),
        }

    def list_bills(self, access_token, organization_id, *, bill_number=None, vendor_id=None):
        self.calls.append(("list_bills", bill_number, vendor_id))
        return self.bills

    def create_bill(self, access_token, organization_id, payload):
        self.calls.append(("create_bill", organization_id))
        self.bill_payloads.append(payload)
        if self.fail_bill_gst and (
            "gst_treatment" in payload or "place_of_supply" in payload
        ):
            raise ZohoAPIError("Invalid Element gst_treatment", status_code=400)
        if self.fail_create:
            raise self.fail_create
        self.created_payload = payload
        return self.created_bill


# --- config and mapping -------------------------------------------------------


def test_authorize_url_and_data_center_validation(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "zoho_client_id", "cid")
    monkeypatch.setattr(settings, "zoho_client_secret", "secret")
    monkeypatch.setattr(settings, "zoho_redirect_uri", "http://localhost:8000/zoho/oauth/callback")
    monkeypatch.setattr(settings, "zoho_data_center", "in")
    config = get_zoho_config()
    url = authorize_url(config, "state-1")
    query = parse_qs(url.split("?", 1)[1])
    assert url.startswith("https://accounts.zoho.in/oauth/v2/auth?")
    assert query["client_id"] == ["cid"]
    assert query["state"] == ["state-1"]
    assert query["access_type"] == ["offline"]
    assert query["prompt"] == ["consent"]
    assert "ZohoBooks.bills.CREATE" in query["scope"][0]

    monkeypatch.setattr(settings, "zoho_data_center", "mars")
    with pytest.raises(ZohoConfigError):
        get_zoho_config()


def test_mapping_tax_rates_place_of_supply_and_contact_matching():
    assert rate_key(Decimal("18.00")) == "18"
    assert tax_for_rate({"18": {"tax_id": "T18", "name": "GST 18%"}}, Decimal(18)) == {
        "tax_id": "T18",
        "name": "GST 18%",
    }
    assert tax_for_rate({"18": {"tax_id": "T18"}}, Decimal(12)) is None
    assert normalise_tax_map({"18.0": {"tax_id": "T18", "name": "GST"}}) == {
        "18": {"tax_id": "T18", "name": "GST"}
    }
    assert zoho_place_of_supply("27", None) == "MH"
    assert zoho_place_of_supply("Delhi", None) == "DL"
    assert zoho_place_of_supply(None, "33AABCD1234E1Z5") == "TN"
    assert zoho_place_of_supply("ZZ", None) is None

    contacts = [
        {"contact_id": "1", "contact_name": "Sharma Traders and Co", "contact_type": "vendor", "gst_no": "27AAAAA0000A1Z5"},
        {"contact_id": "2", "contact_name": "Sharma Traders & Co.", "contact_type": "customer", "gst_no": "27AAAAA0000A1Z5"},
    ]
    matched = matching_contacts(contacts, "Sharma Traders & Co.", "27AAAAA0000A1Z5")
    assert [item["contact_id"] for item in matched] == ["1"]


# --- bill payload builder -----------------------------------------------------


def test_build_bill_payload_standard_invoice():
    invoice = make_invoice()
    payload, preview = build_bill_payload(
        invoice,
        run_id="run-1",
        vendor_id="C-1",
        zoho_settings=ZOHO_SETTINGS,
        company_gstin=ZOHO_SETTINGS["company_gstin"],
        due_date=date(2027, 1, 14),
    )
    assert payload["vendor_id"] == "C-1"
    assert payload["bill_number"] == "INV-1042"
    assert payload["reference_number"] == "INV-1042"
    assert payload["date"] == "2026-12-15"
    assert payload["due_date"] == "2027-01-14"
    assert payload["place_of_supply"] == "MH"
    assert payload["gst_treatment"] == "business_gst"
    assert "run-1" in payload["notes"]
    line = payload["line_items"][0]
    assert line["account_id"] == "ACC-PURCHASE"
    assert line["tax_id"] == "TAX18"
    assert line["quantity"] == 2.0
    assert line["rate"] == 500.0
    assert line["hsn_or_sac"] == "8479"
    assert preview["total"] == "1180.00"
    assert preview["tax_total"] == "180.00"
    assert preview["line_count"] == 1


def test_bill_builder_applies_discount_components_and_round_off():
    invoice = make_invoice(
        subtotal="1000.00",
        discount_amount="100.00",
        freight_amount="50.00",
        other_charges_amount="20.00",
        cess_amount="5.00",
        tax_amount="162.00",
        total_amount="1138.00",
        line_items=[
            {
                "description": "Widget",
                "quantity": "1",
                "unit_price": "1000",
                "tax_rate": "18",
                "hsn_code": "8479",
                "confidence": 0.99,
            }
        ],
    )
    payload, preview = build_bill_payload(
        invoice,
        run_id="run-1",
        vendor_id="C-1",
        zoho_settings=ZOHO_SETTINGS,
        company_gstin=ZOHO_SETTINGS["company_gstin"],
    )
    assert payload["line_items"][0]["rate"] == 900.0
    names = [line["name"] for line in payload["line_items"]]
    assert names == ["Widget", "Freight", "Other charges", "CESS"]
    assert payload["line_items"][1]["account_id"] == "ACC-FREIGHT"
    assert payload["line_items"][2]["account_id"] == "ACC-OTHER"
    assert payload["line_items"][3]["account_id"] == "ACC-CESS"
    assert payload["adjustment"] == 1.0
    assert payload["adjustment_description"] == "Round off"
    assert preview["round_off"] == "1.00"
    assert preview["total"] == "1138.00"


def test_bill_builder_blocks_missing_mappings_and_bad_place_of_supply():
    invoice = make_invoice()
    with pytest.raises(BillBuildError, match="GST rate 18%"):
        build_bill_payload(
            invoice,
            run_id="run-1",
            vendor_id="C-1",
            zoho_settings={**ZOHO_SETTINGS, "tax_map": {}},
            company_gstin=ZOHO_SETTINGS["company_gstin"],
        )
    freight_invoice = make_invoice(
        freight_amount="50.00",
        subtotal="1000.00",
        tax_amount="180.00",
        total_amount="1230.00",
    )
    with pytest.raises(BillBuildError, match="freight"):
        build_bill_payload(
            freight_invoice,
            run_id="run-1",
            vendor_id="C-1",
            zoho_settings={**ZOHO_SETTINGS, "freight_account_id": None},
            company_gstin=ZOHO_SETTINGS["company_gstin"],
        )
    with pytest.raises(BillBuildError, match="Place of supply"):
        build_bill_payload(
            make_invoice(place_of_supply="ZZ"),
            run_id="run-1",
            vendor_id="C-1",
            zoho_settings=ZOHO_SETTINGS,
            company_gstin=ZOHO_SETTINGS["company_gstin"],
        )


# --- eligibility --------------------------------------------------------------


def test_zoho_eligibility_checks_mappings_and_states():
    invoice = make_invoice()
    run = make_run(invoice)
    ready = check_zoho_bill_eligibility(
        run,
        ZOHO_SETTINGS,
        company_gstin=ZOHO_SETTINGS["company_gstin"],
        connected=True,
    )
    assert ready.eligible
    assert ready.blockers == []

    not_connected = check_zoho_bill_eligibility(
        run, ZOHO_SETTINGS, company_gstin=ZOHO_SETTINGS["company_gstin"], connected=False
    )
    assert any("not connected" in blocker for blocker in not_connected.blockers)

    missing_tax = check_zoho_bill_eligibility(
        run,
        {**ZOHO_SETTINGS, "tax_map": {}},
        company_gstin=ZOHO_SETTINGS["company_gstin"],
        connected=True,
    )
    assert any("GST rate 18%" in blocker for blocker in missing_tax.blockers)

    existing = check_zoho_bill_eligibility(
        run,
        ZOHO_SETTINGS,
        company_gstin=ZOHO_SETTINGS["company_gstin"],
        connected=True,
        existing_push={"bill_number": "ZB-1"},
    )
    assert any("already pushed" in blocker for blocker in existing.blockers)

    unapproved = check_zoho_bill_eligibility(
        make_run(invoice, status="needs_approval"),
        ZOHO_SETTINGS,
        company_gstin=ZOHO_SETTINGS["company_gstin"],
        connected=True,
    )
    assert any("not been approved" in blocker for blocker in unapproved.blockers)

    rcm = check_zoho_bill_eligibility(
        make_run(make_invoice(reverse_charge=True)),
        ZOHO_SETTINGS,
        company_gstin=ZOHO_SETTINGS["company_gstin"],
        connected=True,
    )
    assert any("Reverse-charge" in blocker for blocker in rcm.blockers)

    foreign = check_zoho_bill_eligibility(
        make_run(make_invoice(currency="USD")),
        ZOHO_SETTINGS,
        company_gstin=ZOHO_SETTINGS["company_gstin"],
        connected=True,
    )
    assert any("Currency USD" in blocker for blocker in foreign.blockers)


# --- HTTP client --------------------------------------------------------------


def test_zoho_client_builds_bill_url_and_headers_and_surfaces_errors():
    transport = FakeTransport(
        [
            (200, b'{"code":0,"bill":{"bill_id":"B-1","bill_number":"INV-1042"}}'),
            (401, b'{"code":57,"message":"Invalid token"}'),
            (429, b'{"code":44,"message":"Too many requests"}'),
            (400, b'{"code":1000,"message":"Vendor is required"}'),
        ]
    )
    client = ZohoClient(TEST_CONFIG, transport=transport)
    bill = client.create_bill("access-token", "ORG1", {"vendor_id": "C1"})
    assert bill["bill_id"] == "B-1"
    call = transport.calls[0]
    assert call["method"] == "POST"
    assert call["url"] == "https://www.zohoapis.in/books/v3/bills?organization_id=ORG1"
    assert call["headers"]["Authorization"] == "Zoho-oauthtoken access-token"
    assert call["body"] == b'{"vendor_id": "C1"}'

    with pytest.raises(ZohoAuthError) as auth_error:
        client.list_organizations("secret-token")
    assert "secret-token" not in str(auth_error.value)
    with pytest.raises(ZohoRateLimitError):
        client.list_taxes("token", "ORG1")
    with pytest.raises(ZohoAPIError) as api_error:
        client.list_taxes("token", "ORG1")
    assert api_error.value.status_code == 400


def test_zoho_client_token_exchange_uses_form_encoding():
    transport = FakeTransport(
        [
            (
                200,
                b'{"access_token":"a","refresh_token":"r","expires_in":3600}',
            )
        ]
    )
    client = ZohoClient(TEST_CONFIG, transport=transport)
    data = client.exchange_code("auth-code")
    assert data["access_token"] == "a"
    call = transport.calls[0]
    assert call["url"] == "https://accounts.zoho.in/oauth/v2/token"
    form = parse_qs(call["body"].decode())
    assert form["grant_type"] == ["authorization_code"]
    assert form["code"] == ["auth-code"]


# --- OAuth service ------------------------------------------------------------


class FakeOAuthClient:
    def __init__(self, config):
        self.config = config
        self.organizations = [{"organization_id": 42, "name": "Demo Books"}]
        self.exchanged = None

    def exchange_code(self, code):
        self.exchanged = code
        return {
            "access_token": "access-token",
            "refresh_token": "refresh-token",
            "expires_in": 3600,
            "scope": "ZohoBooks.bills.CREATE",
        }

    def list_organizations(self, access_token):
        return self.organizations

    def revoke_token(self, token):
        return {"status": "success"}


def test_start_oauth_requires_encryption_and_stores_state(monkeypatch):
    monkeypatch.setattr(service, "get_zoho_config", lambda: TEST_CONFIG)
    monkeypatch.setattr(service, "_encryption_ready", lambda: True)
    saved = []
    monkeypatch.setattr(
        service,
        "save_zoho_oauth_state",
        lambda state, dc, **kwargs: saved.append((state, dc, kwargs)),
    )
    body = service.start_zoho_oauth(flow="onboarding", conversation_id="whatsapp:9199")
    assert body["authorize_url"].startswith("https://accounts.zoho.in/oauth/v2/auth?")
    assert saved and saved[0][1] == "in"
    assert saved[0][2] == {"flow": "onboarding", "conversation_id": "whatsapp:9199"}
    assert f"state={saved[0][0]}" in body["authorize_url"]

    monkeypatch.setattr(service, "_encryption_ready", lambda: False)
    with pytest.raises(ZohoEncryptionRequired):
        service.start_zoho_oauth()


def test_complete_oauth_encrypts_tokens_and_selects_single_organization(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "privacy_encryption_enabled", True)
    monkeypatch.setattr(settings, "privacy_master_key", base64.b64encode(b"x" * 32).decode())
    monkeypatch.setattr(service, "get_zoho_config", lambda: TEST_CONFIG)
    monkeypatch.setattr(
        service,
        "consume_zoho_oauth_state",
        lambda state: {"data_center": "in", "flow": "settings", "conversation_id": None}
        if state == "state-1"
        else None,
    )
    monkeypatch.setattr(service, "ZohoClient", FakeOAuthClient)
    saved = []
    monkeypatch.setattr(service, "save_zoho_connection", lambda **kwargs: saved.append(kwargs))

    redirect = service.complete_zoho_oauth("auth-code", "state-1")
    assert redirect.endswith("/settings?zoho=connected#zoho")
    assert saved
    connection = saved[0]
    assert connection["organization_id"] == "42"
    assert connection["organization_name"] == "Demo Books"
    assert connection["access_token_enc"] != b"access-token"
    assert connection["refresh_token_enc"] != b"refresh-token"
    assert decrypt_text(connection["access_token_enc"], "zoho-oauth", b"access") == "access-token"
    assert decrypt_text(connection["refresh_token_enc"], "zoho-oauth", b"refresh") == "refresh-token"

    assert service.complete_zoho_oauth("auth-code", "bad-state").endswith("?zoho=error#zoho")


def test_onboarding_oauth_flow_redirects_to_connected_page(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "privacy_encryption_enabled", True)
    monkeypatch.setattr(settings, "privacy_master_key", base64.b64encode(b"x" * 32).decode())
    monkeypatch.setattr(service, "get_zoho_config", lambda: TEST_CONFIG)
    monkeypatch.setattr(
        service,
        "consume_zoho_oauth_state",
        lambda state: {
            "data_center": "in",
            "flow": "onboarding",
            "conversation_id": "whatsapp:9199",
        },
    )
    monkeypatch.setattr(service, "ZohoClient", FakeOAuthClient)
    monkeypatch.setattr(service, "save_zoho_connection", lambda **kwargs: None)

    redirect = service.complete_zoho_oauth("auth-code", "state-1")
    assert redirect.endswith("/zoho/connected?status=connected")

    error_redirect = service.complete_zoho_oauth(None, "state-1", "access_denied")
    assert error_redirect.endswith("/zoho/connected?status=error")


def test_complete_oauth_leaves_multiple_organizations_unselected(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "privacy_encryption_enabled", True)
    monkeypatch.setattr(settings, "privacy_master_key", base64.b64encode(b"x" * 32).decode())
    monkeypatch.setattr(service, "get_zoho_config", lambda: TEST_CONFIG)
    monkeypatch.setattr(
        service,
        "consume_zoho_oauth_state",
        lambda state: {"data_center": "in", "flow": "settings", "conversation_id": None},
    )
    saved = []
    monkeypatch.setattr(service, "save_zoho_connection", lambda **kwargs: saved.append(kwargs))

    class MultiOrgClient(FakeOAuthClient):
        def __init__(self, config):
            super().__init__(config)
            self.organizations = [
                {"organization_id": 1, "name": "One"},
                {"organization_id": 2, "name": "Two"},
            ]

    monkeypatch.setattr(service, "ZohoClient", MultiOrgClient)
    service.complete_zoho_oauth("auth-code", "state-1")
    assert saved[0]["organization_id"] is None
    assert len(saved[0]["organizations"]) == 2


def test_refresh_tokens_updates_and_marks_reauth_on_failure(monkeypatch):
    monkeypatch.setattr(service, "_encrypt_token", lambda token, context: f"enc:{token}".encode())
    updates = []
    monkeypatch.setattr(service, "update_zoho_tokens", lambda **kwargs: updates.append(kwargs))
    marked = []
    monkeypatch.setattr(service, "mark_zoho_connection_error", lambda message, status="needs_reauth": marked.append(message))

    class RefreshClient:
        def refresh_access_token(self, token):
            return {"access_token": "new-access", "expires_in": 3600, "refresh_token": "new-refresh"}

    assert service._refresh_tokens(RefreshClient(), "old-refresh") == "new-access"
    assert updates[0]["access_token_enc"] == b"enc:new-access"
    assert updates[0]["refresh_token_enc"] == b"enc:new-refresh"

    class FailingClient:
        def refresh_access_token(self, token):
            raise ZohoAuthError("invalid refresh")

    with pytest.raises(ZohoAuthError):
        service._refresh_tokens(FailingClient(), "old-refresh")
    assert marked


# --- vendor resolution and push lifecycle -------------------------------------


def test_find_vendor_matches_creates_and_blocks_ambiguity(monkeypatch):
    monkeypatch.setattr(service, "get_zoho_contact_link", lambda key: None)
    saved_links = []
    monkeypatch.setattr(service, "save_zoho_contact_link", lambda **kwargs: saved_links.append(kwargs))
    monkeypatch.setattr(service, "delete_zoho_contact_link", lambda key: None)

    client = FakeApiClient(
        contacts=[
            {
                "contact_id": "C1",
                "contact_name": "Sharma Traders & Co.",
                "contact_type": "vendor",
                "gst_no": "27AAAAA0000A1Z5",
            }
        ]
    )
    found = service._find_vendor(
        client, "token", "ORG1", "Sharma Traders & Co.", "27AAAAA0000A1Z5", create=False
    )
    assert found["status"] == "existing"
    assert found["contact_id"] == "C1"
    assert saved_links[-1]["created"] is False

    new_client = FakeApiClient(contacts=[])
    created = service._find_vendor(
        new_client, "token", "ORG1", "New Supplier", "27BBBBB0000B1Z5", create=True
    )
    assert created["status"] == "created"
    assert created["contact_id"] == "C-NEW"
    assert saved_links[-1]["created"] is True
    create_call = next(call for call in new_client.calls if call[0] == "create_contact")
    assert create_call[1]["contact_name"] == "New Supplier"
    assert create_call[1]["gst_no"] == "27BBBBB0000B1Z5"

    ambiguous_client = FakeApiClient(
        contacts=[
            {"contact_id": "C1", "contact_name": "Sharma Traders & Co.", "contact_type": "vendor"},
            {"contact_id": "C2", "contact_name": "Sharma Traders and Co", "contact_type": "vendor"},
        ]
    )
    ambiguous = service._find_vendor(
        ambiguous_client, "token", "ORG1", "Sharma Traders & Co.", None, create=True
    )
    assert ambiguous["status"] == "ambiguous"
    assert len(ambiguous["candidates"]) == 2


def test_find_vendor_retries_without_gst_fields_for_non_gst_org(monkeypatch):
    monkeypatch.setattr(service, "get_zoho_contact_link", lambda key: None)
    saved_links = []
    monkeypatch.setattr(service, "save_zoho_contact_link", lambda **kwargs: saved_links.append(kwargs))
    monkeypatch.setattr(service, "delete_zoho_contact_link", lambda key: None)
    client = FakeApiClient(contacts=[], fail_contact_gst=True)

    created = service._find_vendor(
        client, "token", "ORG1", "New Supplier", "27BBBBB0000B1Z5", create=True
    )

    assert created["status"] == "created"
    assert saved_links[-1]["gst_no"] == "27BBBBB0000B1Z5"
    contact_calls = [call[1] for call in client.calls if call[0] == "create_contact"]
    assert len(contact_calls) == 2
    assert contact_calls[0]["gst_no"] == "27BBBBB0000B1Z5"
    assert "gst_no" not in contact_calls[1]
    assert "gst_treatment" not in contact_calls[1]


def test_push_bill_retries_without_gst_fields_for_non_gst_org(monkeypatch):
    run = make_run(make_invoice())
    monkeypatch.setattr(service, "get_approval_run_detail", lambda run_id: run)
    fake = FakeApiClient(
        contacts=[
            {
                "contact_id": "C1",
                "contact_name": "Sharma Traders & Co.",
                "contact_type": "vendor",
                "gst_no": "27AAAAA0000A1Z5",
            }
        ],
        fail_bill_gst=True,
    )
    _patch_service_connection(monkeypatch, fake_client=fake)
    created = []
    monkeypatch.setattr(
        service,
        "create_zoho_push",
        lambda **kwargs: created.append(kwargs)
        or {
            "push_id": 4,
            "run_id": "run-1",
            "organization_id": "ORG1",
            "zoho_bill_id": "B-1",
            "bill_number": "INV-1042",
            "status": "created",
            "error": None,
            "created_at": "2026-12-15T10:00:00+00:00",
        },
    )

    result = service.push_zoho_bill("run-1")

    assert result["status"] == "created"
    assert len(fake.bill_payloads) == 2
    first, second = fake.bill_payloads
    assert first["gst_treatment"] == "business_gst"
    assert first["place_of_supply"] == "MH"
    assert first["line_items"][0]["hsn_or_sac"] == "8479"
    assert "gst_treatment" not in second
    assert "place_of_supply" not in second
    assert "hsn_or_sac" not in second["line_items"][0]


def test_push_bill_blocks_when_zoho_organization_has_no_gst_enabled(monkeypatch):
    run = make_run(make_invoice())
    monkeypatch.setattr(service, "get_approval_run_detail", lambda run_id: run)
    fake = FakeApiClient(organization={"is_registered_for_gst": False})
    _patch_service_connection(monkeypatch, fake_client=fake)

    with pytest.raises(ZohoBlocked) as caught:
        service.push_zoho_bill("run-1")

    assert any("not GST-registered" in blocker for blocker in caught.value.blockers)
    assert any("Enable GST" in blocker for blocker in caught.value.blockers)
    assert not any(call[0] == "create_contact" for call in fake.calls)
    assert not any(call[0] == "create_bill" for call in fake.calls)


def test_preview_bill_blocks_when_zoho_organization_has_no_gst_enabled(monkeypatch):
    run = make_run(make_invoice())
    monkeypatch.setattr(service, "get_approval_run_detail", lambda run_id: run)
    fake = FakeApiClient(organization={"is_registered_for_gst": False})
    _patch_service_connection(monkeypatch, fake_client=fake)

    result = service.preview_zoho_bill("run-1")

    assert result["eligible"] is False
    assert any("Enable GST" in blocker for blocker in result["blockers"])


def test_zoho_demo_mode_accepts_non_gst_org_and_audits_bypass(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "app_env", "local")
    monkeypatch.setattr(settings, "zoho_demo_mode", True)
    run = make_run(make_invoice())
    monkeypatch.setattr(service, "get_approval_run_detail", lambda run_id: run)
    fake = FakeApiClient(organization={"is_registered_for_gst": False})
    _patch_service_connection(monkeypatch, fake_client=fake)
    created = []
    audits = []
    monkeypatch.setattr(
        service,
        "insert_audit_event",
        lambda *args, **kwargs: audits.append((args, kwargs)),
    )
    monkeypatch.setattr(
        service,
        "create_zoho_push",
        lambda **kwargs: created.append(kwargs)
        or {
            "push_id": 5,
            "run_id": "run-1",
            "organization_id": "ORG1",
            "zoho_bill_id": "B-1",
            "bill_number": "INV-1042",
            "status": "created",
            "error": None,
            "created_at": "2026-12-15T10:00:00+00:00",
        },
    )

    result = service.push_zoho_bill("run-1")

    assert result["status"] == "created"
    assert result["demo_mode"] is True
    assert result["demo_non_gst"] is True
    assert result["preview"]["demo_non_gst"] is True
    payload = fake.created_payload
    assert "gst_treatment" not in payload
    assert "place_of_supply" not in payload
    assert all("tax_id" not in line for line in payload["line_items"])
    assert all("hsn_or_sac" not in line for line in payload["line_items"])
    demo_line = payload["line_items"][-1]
    assert "non-GST Zoho org" in demo_line["name"]
    assert demo_line["rate"] == 180.0
    assert sum(
        line["quantity"] * line["rate"] for line in payload["line_items"]
    ) == 1180.0
    bypass_events = [item for item in audits if item[0][1] == "demo_zoho_non_gst_bypass"]
    assert len(bypass_events) == 1
    event_payload = bypass_events[0][0][2]
    assert event_payload["demo_only"] is True
    assert event_payload["flag"] == "ZOHO_DEMO_MODE"
    assert event_payload["organization_id"] == "ORG1"
    assert created[-1]["request_summary"]["demo_non_gst"] is True


def test_preview_bill_demo_mode_accepts_non_gst_org(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "app_env", "local")
    monkeypatch.setattr(settings, "zoho_demo_mode", True)
    run = make_run(make_invoice())
    monkeypatch.setattr(service, "get_approval_run_detail", lambda run_id: run)
    fake = FakeApiClient(organization={"is_registered_for_gst": False})
    _patch_service_connection(monkeypatch, fake_client=fake)

    result = service.preview_zoho_bill("run-1")

    assert result["eligible"] is True
    assert result["blockers"] == []
    assert result["demo_mode"] is True
    assert result["preview"]["demo_non_gst"] is True
    assert any("non-GST organization accepted" in warning for warning in result["warnings"])


def test_zoho_demo_mode_is_ignored_in_production_even_with_demo_endpoints(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "zoho_demo_mode", True)
    monkeypatch.setattr(settings, "demo_endpoints_enabled", True)
    run = make_run(make_invoice())
    monkeypatch.setattr(service, "get_approval_run_detail", lambda run_id: run)
    fake = FakeApiClient(organization={"is_registered_for_gst": False})
    _patch_service_connection(monkeypatch, fake_client=fake)

    assert service._zoho_demo_mode_enabled() is False
    with pytest.raises(ZohoBlocked) as caught:
        service.push_zoho_bill("run-1")
    assert any("not GST-registered" in blocker for blocker in caught.value.blockers)
    assert not any(call[0] == "create_bill" for call in fake.calls)


def _patch_service_connection(monkeypatch, *, fake_client, connection=None, settings=None, existing_push=None):
    monkeypatch.setattr(service, "get_zoho_config", lambda: TEST_CONFIG)
    monkeypatch.setattr(service, "_encryption_ready", lambda: True)
    monkeypatch.setattr(
        service,
        "get_zoho_connection",
        lambda include_tokens=False: connection
        or {
            "status": "connected",
            "organization_id": "ORG1",
            "organization_name": "Demo Books",
            "organizations": [{"organization_id": "ORG1", "organization_name": "Demo Books"}],
            "data_center": "in",
            "last_error": None,
            "token_expires_at": None,
        },
    )
    monkeypatch.setattr(service, "get_zoho_settings", lambda: settings or ZOHO_SETTINGS)
    monkeypatch.setattr(service, "get_zoho_created_push", lambda run_id, org: existing_push)
    monkeypatch.setattr(service, "list_zoho_pushes", lambda run_id=None, limit=50: [])
    monkeypatch.setattr(service, "get_zoho_contact_link", lambda key: None)
    saved_links = []
    monkeypatch.setattr(service, "save_zoho_contact_link", lambda **kwargs: saved_links.append(kwargs))
    monkeypatch.setattr(service, "delete_zoho_contact_link", lambda key: None)
    monkeypatch.setattr(service, "get_posted_invoice_by_number", lambda number: {"due_date": "2027-01-14"})
    monkeypatch.setattr(
        service,
        "_with_access_token",
        lambda callback: callback(fake_client, "access-token", "ORG1"),
    )
    return saved_links


def test_preview_bill_resolves_existing_vendor_and_payload(monkeypatch):
    run = make_run(make_invoice())
    monkeypatch.setattr(service, "get_approval_run_detail", lambda run_id: run)
    fake = FakeApiClient(
        contacts=[
            {
                "contact_id": "C1",
                "contact_name": "Sharma Traders & Co.",
                "contact_type": "vendor",
                "gst_no": "27AAAAA0000A1Z5",
            }
        ]
    )
    _patch_service_connection(monkeypatch, fake_client=fake)
    preview = service.preview_zoho_bill("run-1")
    assert preview["connected"] is True
    assert preview["eligible"] is True
    assert preview["preview"]["vendor_id"] == "C1"
    assert preview["preview"]["total"] == "1180.00"
    assert preview["preview"]["bill_number"] == "INV-1042"
    assert preview["existing_push"] is None


def test_preview_bill_is_blocked_when_disconnected(monkeypatch):
    run = make_run(make_invoice())
    monkeypatch.setattr(service, "get_approval_run_detail", lambda run_id: run)
    monkeypatch.setattr(service, "get_zoho_config", lambda: TEST_CONFIG)
    monkeypatch.setattr(service, "_encryption_ready", lambda: True)
    monkeypatch.setattr(service, "get_zoho_connection", lambda include_tokens=False: None)
    monkeypatch.setattr(service, "get_zoho_settings", lambda: ZOHO_SETTINGS)
    monkeypatch.setattr(service, "list_zoho_pushes", lambda run_id=None, limit=50: [])
    preview = service.preview_zoho_bill("run-1")
    assert preview["connected"] is False
    assert preview["eligible"] is False
    assert any("not connected" in blocker for blocker in preview["blockers"])


def test_push_bill_creates_once_and_returns_bill_url(monkeypatch):
    run = make_run(make_invoice())
    monkeypatch.setattr(service, "get_approval_run_detail", lambda run_id: run)
    fake = FakeApiClient(
        contacts=[
            {
                "contact_id": "C1",
                "contact_name": "Sharma Traders & Co.",
                "contact_type": "vendor",
                "gst_no": "27AAAAA0000A1Z5",
            }
        ]
    )
    _patch_service_connection(monkeypatch, fake_client=fake)
    created = []
    monkeypatch.setattr(
        service,
        "create_zoho_push",
        lambda **kwargs: created.append(kwargs)
        or {
            "push_id": 1,
            "run_id": kwargs["run_id"],
            "organization_id": kwargs["organization_id"],
            "zoho_bill_id": kwargs["zoho_bill_id"],
            "bill_number": kwargs["bill_number"],
            "status": kwargs["status"],
            "error": None,
            "created_at": "2026-12-15T10:00:00+00:00",
        },
    )
    result = service.push_zoho_bill("run-1")
    assert result["status"] == "created"
    assert result["reconciled"] is False
    assert result["push"]["bill_number"] == "INV-1042"
    assert result["bill_url"].endswith("#/bills/B-1")
    assert fake.created_payload["vendor_id"] == "C1"
    assert fake.created_payload["bill_number"] == "INV-1042"
    assert created[-1]["status"] == "created"


def test_push_bill_rejects_local_duplicate_and_reconciles_existing_zoho_bill(monkeypatch):
    run = make_run(make_invoice())
    monkeypatch.setattr(service, "get_approval_run_detail", lambda run_id: run)
    fake = FakeApiClient()
    _patch_service_connection(
        monkeypatch,
        fake_client=fake,
        existing_push={
            "push_id": 9,
            "run_id": "run-1",
            "organization_id": "ORG1",
            "zoho_bill_id": "B-OLD",
            "bill_number": "INV-1042",
            "status": "created",
            "created_at": "2026-12-15T10:00:00+00:00",
        },
    )
    with pytest.raises(ZohoAlreadyPushed):
        service.push_zoho_bill("run-1")
    assert not any(call[0] == "create_bill" for call in fake.calls)

    fake2 = FakeApiClient(
        contacts=[
            {
                "contact_id": "C1",
                "contact_name": "Sharma Traders & Co.",
                "contact_type": "vendor",
                "gst_no": "27AAAAA0000A1Z5",
            }
        ],
        bills=[{"bill_id": "ZB-EXISTING", "bill_number": "INV-1042", "vendor_id": "C1"}],
    )
    _patch_service_connection(monkeypatch, fake_client=fake2)
    created = []
    monkeypatch.setattr(
        service,
        "create_zoho_push",
        lambda **kwargs: created.append(kwargs)
        or {
            "push_id": 2,
            "run_id": kwargs["run_id"],
            "organization_id": kwargs["organization_id"],
            "zoho_bill_id": kwargs["zoho_bill_id"],
            "bill_number": kwargs["bill_number"],
            "status": "created",
            "error": None,
            "created_at": "2026-12-15T10:00:00+00:00",
        },
    )
    result = service.push_zoho_bill("run-1")
    assert result["reconciled"] is True
    assert result["push"]["zoho_bill_id"] == "ZB-EXISTING"
    assert not any(call[0] == "create_bill" for call in fake2.calls)
    assert created[-1]["response_summary"]["reconciled"] is True


def test_push_bill_records_failure_and_blocks_ambiguous_vendor(monkeypatch):
    run = make_run(make_invoice())
    monkeypatch.setattr(service, "get_approval_run_detail", lambda run_id: run)
    failing = FakeApiClient(
        contacts=[
            {
                "contact_id": "C1",
                "contact_name": "Sharma Traders & Co.",
                "contact_type": "vendor",
                "gst_no": "27AAAAA0000A1Z5",
            }
        ],
        fail_create=ZohoAPIError("Vendor is invalid", status_code=400),
    )
    _patch_service_connection(monkeypatch, fake_client=failing)
    failed = []
    monkeypatch.setattr(
        service,
        "create_zoho_push",
        lambda **kwargs: failed.append(kwargs)
        or {
            "push_id": 3,
            "run_id": "run-1",
            "organization_id": "ORG1",
            "zoho_bill_id": None,
            "bill_number": "INV-1042",
            "status": kwargs["status"],
            "error": kwargs["error"],
            "created_at": "2026-12-15T10:00:00+00:00",
        },
    )
    with pytest.raises(ZohoAPIError):
        service.push_zoho_bill("run-1")
    assert failed[-1]["status"] == "failed"
    assert "Vendor is invalid" in failed[-1]["error"]

    ambiguous = FakeApiClient(
        contacts=[
            {"contact_id": "C1", "contact_name": "Sharma Traders & Co.", "contact_type": "vendor"},
            {"contact_id": "C2", "contact_name": "Sharma Traders and Co", "contact_type": "vendor"},
        ]
    )
    _patch_service_connection(monkeypatch, fake_client=ambiguous)
    with pytest.raises(ZohoBlocked, match="Multiple Zoho Books vendors"):
        service.push_zoho_bill("run-1")


# --- API callback and error mapping -------------------------------------------


def test_oauth_callback_route_redirects_and_error_mapping():
    from fastapi.responses import RedirectResponse

    original = api.complete_zoho_oauth
    try:
        api.complete_zoho_oauth = lambda code, state, error: "http://localhost:3000/settings?zoho=connected#zoho"
        response = api.zoho_oauth_callback(code="c", state="s", error=None)
        assert isinstance(response, RedirectResponse)
        assert response.status_code == 302
        assert response.headers["location"] == "http://localhost:3000/settings?zoho=connected#zoho"
    finally:
        api.complete_zoho_oauth = original

    error = api._zoho_http_error(ZohoAlreadyPushed({"bill_number": "ZB-1"}))
    assert error.status_code == 409
    assert error.detail["push"]["bill_number"] == "ZB-1"
    blocked = api._zoho_http_error(ZohoBlocked(["Map a tax"], ["warning"]))
    assert blocked.status_code == 409
    assert blocked.detail["blockers"] == ["Map a tax"]
    auth = api._zoho_http_error(ZohoAuthError("Reconnect"))
    assert auth.status_code == 409
    assert auth.detail["reconnect_required"] is True
    upstream = api._zoho_http_error(ZohoAPIError("Bad request", status_code=400))
    assert upstream.status_code == 502
