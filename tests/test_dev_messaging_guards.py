import asyncio

import pytest
from fastapi import HTTPException

from infer import api


def test_dev_whatsapp_routes_are_blocked_outside_demo(monkeypatch):
    monkeypatch.setattr(api.settings, "app_env", "production")
    monkeypatch.setattr(api.settings, "demo_endpoints_enabled", False)

    with pytest.raises(HTTPException) as error:
        api.list_dev_whatsapp_inbox()
    assert error.value.status_code == 404

    with pytest.raises(HTTPException) as error:
        api.register_dev_whatsapp_contact({"phone_number": "919999999999"})
    assert error.value.status_code == 404


def test_dev_whatsapp_process_rejects_paths_outside_media(monkeypatch, tmp_path):
    monkeypatch.setattr(api.settings, "app_env", "local")
    monkeypatch.setattr(api.settings, "demo_endpoints_enabled", False)
    monkeypatch.setattr(
        api,
        "WHATSAPP_INBOUND_QUEUE",
        [
            {
                "message_id": "m-secret",
                "sender_id": "919999999999",
                "message_type": "text",
                "text": "hello",
            }
        ],
    )
    secret = tmp_path / "secret.txt"
    secret.write_text("not media", encoding="utf-8")

    with pytest.raises(HTTPException) as error:
        asyncio.run(
            api.process_dev_whatsapp_message(
                {"message_id": "m-secret", "storage_path": str(secret)}
            )
        )
    assert error.value.status_code == 400
    assert "data/media" in error.value.detail
