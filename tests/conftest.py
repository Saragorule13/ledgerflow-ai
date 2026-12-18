import pytest

from infer.adapters import sie_client
from infer.config import get_settings

_REAL_GET_CLIENT = sie_client.get_sie_client


@pytest.fixture(autouse=True)
def offline_sie(monkeypatch):
    """Keep the suite offline: .env may hold a real SIE key."""
    monkeypatch.delenv("SIE_API_KEY", raising=False)
    _REAL_GET_CLIENT.cache_clear()
    yield
    _REAL_GET_CLIENT.cache_clear()


@pytest.fixture(autouse=True)
def isolated_media_encryption(monkeypatch):
    """Tests assume plaintext media paths unless a privacy test enables encryption."""
    monkeypatch.setattr(get_settings(), "privacy_encryption_enabled", False)


@pytest.fixture(autouse=True)
def isolated_demo_suppliers(monkeypatch):
    """Keep the demo new-supplier bypass off unless a test explicitly enables it."""
    monkeypatch.setattr(get_settings(), "demo_allow_new_suppliers", False)


@pytest.fixture(autouse=True)
def isolated_zoho_demo_mode(monkeypatch):
    """Keep Zoho's non-GST demo bypass off unless a test explicitly enables it."""
    monkeypatch.setattr(get_settings(), "zoho_demo_mode", False)
