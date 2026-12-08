import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from infer import api


@pytest.fixture
def production(monkeypatch):
    monkeypatch.setattr(api.settings, "app_env", "production")
    monkeypatch.setattr(api.settings, "api_key", "secret-key")
    monkeypatch.setattr(api.settings, "demo_endpoints_enabled", False)
    monkeypatch.setattr(api, "archive_demo_approval_runs", lambda: 2)


def test_demo_routes_are_disabled_in_production_by_default(production):
    with pytest.raises(HTTPException) as error:
        api.archive_demo_approvals()
    assert error.value.status_code == 404

    with pytest.raises(HTTPException) as error:
        api.simulate_dashboard_chat({"message": "HELP"})
    assert error.value.status_code == 404


def test_flag_unlocks_demo_routes_in_production(production, monkeypatch):
    monkeypatch.setattr(api.settings, "demo_endpoints_enabled", True)

    assert api.archive_demo_approvals()["status"] == "archived"


def test_flag_keeps_send_test_local_only(production, monkeypatch):
    monkeypatch.setattr(api.settings, "demo_endpoints_enabled", True)

    with pytest.raises(HTTPException) as error:
        api.send_dev_whatsapp_test({"phone_number": "+910000000000"})
    assert error.value.status_code == 404


def test_flag_does_not_bypass_api_key(production, monkeypatch):
    monkeypatch.setattr(api.settings, "demo_endpoints_enabled", True)
    client = TestClient(api.app)

    assert client.post("/dev/approvals/archive-demo").status_code == 401
    assert client.post("/dev/approvals/archive-demo", headers={"x-api-key": "wrong"}).status_code == 401

    response = client.post("/dev/approvals/archive-demo", headers={"x-api-key": "secret-key"})
    assert response.status_code == 200
    assert response.json()["archived_count"] == 2
