import base64
from datetime import UTC, datetime

import pytest

from infer import api
from infer.config import get_settings
from infer.database import (
    _audit_canonical,
    candidate_hash,
    candidate_hmac_value,
    verify_candidate_hmac,
)
from infer.privacy.crypto import hmac_hex, sha256_hex, verify_hmac


@pytest.fixture(autouse=True)
def privacy_key(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "privacy_mode", "strict")
    monkeypatch.setattr(settings, "app_env", "test")
    monkeypatch.setattr(settings, "privacy_key_version", "test-v1")
    monkeypatch.setattr(
        settings, "privacy_master_key", base64.b64encode(b"k" * 32).decode()
    )
    yield


def test_candidate_hmac_binds_the_candidate():
    candidate = {"invoice_number": "INV-1", "total_amount": "11800.00"}
    signature = candidate_hmac_value(candidate)
    assert verify_candidate_hmac(candidate, signature)
    assert not verify_candidate_hmac(
        {**candidate, "total_amount": "11801.00"}, signature
    )
    assert not verify_candidate_hmac(candidate, None)


def test_candidate_hash_still_stable_for_legacy_runs():
    candidate = {"a": 1, "b": "two"}
    assert candidate_hash(candidate) == sha256_hex('{"a":1,"b":"two"}')


def test_export_hmac_detects_a_changed_file():
    content = "<ENVELOPE>voucher</ENVELOPE>"
    signature = hmac_hex(content, "export-hmac")
    assert verify_hmac(content, signature, "export-hmac")
    assert not verify_hmac(content.replace("voucher", "altered"), signature, "export-hmac")


def test_audit_canonical_changes_with_payload_or_previous_hash():
    first = _audit_canonical(
        "run-1",
        "invoice_posted",
        {"invoice_number": "INV-1"},
        datetime(2026, 12, 14, tzinfo=UTC),
        "seed",
    )
    second = _audit_canonical(
        "run-1",
        "invoice_posted",
        {"invoice_number": "INV-2"},
        datetime(2026, 12, 14, tzinfo=UTC),
        "seed",
    )
    assert sha256_hex(first) != sha256_hex(second)


def test_privacy_and_audit_routes(monkeypatch):
    monkeypatch.setattr(
        api,
        "verify_audit_chain",
        lambda limit=None: {"valid": True, "checked": 3, "legacy": 1, "first_invalid": None},
    )
    assert api.verify_audit_trail()["valid"] is True
    status = api.privacy_status()
    assert status["mode"] == get_settings().privacy_mode
    assert status["audit_chain"]["checked"] == 3
