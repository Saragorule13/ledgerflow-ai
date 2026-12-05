import pytest

from infer.adapters import sie_client

_REAL_GET_CLIENT = sie_client.get_sie_client


@pytest.fixture(autouse=True)
def offline_sie(monkeypatch):
    """Keep the suite offline: .env may hold a real SIE key."""
    monkeypatch.delenv("SIE_API_KEY", raising=False)
    _REAL_GET_CLIENT.cache_clear()
    yield
    _REAL_GET_CLIENT.cache_clear()
