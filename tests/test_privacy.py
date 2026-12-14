import base64
import logging
from io import StringIO

import pytest
from cryptography.exceptions import InvalidTag

from infer.config import get_settings
from infer.privacy import crypto, dlp, media, pii, tokens
from infer.privacy.crypto import PrivacyConfigError


@pytest.fixture
def enabled_privacy(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "privacy_mode", "strict")
    monkeypatch.setattr(settings, "privacy_encryption_enabled", True)
    monkeypatch.setattr(
        settings, "privacy_master_key", base64.b64encode(b"x" * 32).decode()
    )
    monkeypatch.setattr(settings, "privacy_key_version", "test-v1")
    monkeypatch.setattr(settings, "app_env", "test")
    return settings


def test_aes_gcm_roundtrip_and_context_binding(enabled_privacy):
    payload = crypto.encrypt_bytes(b"invoice bytes", "media", b"row-1")
    assert payload.startswith(crypto.MAGIC)
    assert crypto.decrypt_bytes(payload, "media", b"row-1") == b"invoice bytes"
    with pytest.raises(InvalidTag):
        crypto.decrypt_bytes(payload, "media", b"row-2")


def test_hmac_detects_changes(enabled_privacy):
    signature = crypto.hmac_hex("candidate-v1", "approval-hmac")
    assert crypto.verify_hmac("candidate-v1", signature, "approval-hmac")
    assert not crypto.verify_hmac("candidate-v2", signature, "approval-hmac")


def test_pii_local_redaction_keeps_amounts_and_invoice_numbers(enabled_privacy):
    text = "Invoice INV-1042 for ₹11,800.00. Call +91 98765 43210 or mail a@b.com GSTIN 27AAAAA0000A1Z5"
    redacted = pii.redact(text, "storage", use_sie=False)
    assert "INV-1042" in redacted
    assert "11,800.00" in redacted
    assert "+91 98765 43210" not in redacted
    assert "a@b.com" not in redacted
    assert "27AAAAA0000A1Z5" not in redacted
    assert "[PHONE REDACTED]" in redacted
    assert "[EMAIL REDACTED]" in redacted
    assert "[GSTIN REDACTED]" in redacted


def test_payload_redaction_keeps_amounts(enabled_privacy):
    payload = {
        "amount": "11800.00",
        "invoice_number": "INV-1042",
        "reason": "Call 9876543210",
        "nested": {"phone": "+919876543210"},
    }
    redacted = pii.redact_payload(payload, use_sie=False)
    assert redacted["amount"] == "11800.00"
    assert redacted["invoice_number"] == "INV-1042"
    assert "9876543210" not in redacted["reason"]
    assert "9876543210" not in redacted["nested"]["phone"]


def test_tokenize_restores_identifiers_but_never_exposes_them(enabled_privacy):
    tokenized, mapping = tokens.tokenize("Sharma Traders called 9876543210")
    assert "9876543210" not in tokenized
    assert "⟦" in tokenized
    assert mapping.restore(tokenized) == "Sharma Traders called 9876543210"


def test_outbound_dlp_blocks_another_partys_identifiers(enabled_privacy):
    screen = dlp.screen_outbound(
        "Pay 9876543210 or GSTIN 27AAAAA0000A1Z5",
        recipient="919000000001",
        allowed_values={"919000000002"},
        forbidden_values={"9876543210", "27AAAAA0000A1Z5"},
    )
    assert not screen.safe
    assert "9876543210" not in screen.redacted
    assert "27AAAAA0000A1Z5" not in screen.redacted
    assert "PHONE REDACTED" in screen.redacted


def test_outbound_dlp_allows_recipient_and_owner(enabled_privacy):
    allowed = dlp.screen_outbound(
        "Your number 919000000002 and GSTIN 27AAAAA0000A1Z5",
        recipient="919000000002",
        allowed_values={"919000000002", "27AAAAA0000A1Z5"},
        forbidden_values={"9876543210"},
    )
    assert allowed.safe
    owner = dlp.screen_outbound(
        "Vendor 27BBBBB0000B1Z5",
        recipient="919000000001",
        forbidden_values={"27BBBBB0000B1Z5"},
        owner=True,
    )
    assert owner.safe


def test_log_filter_redacts_phone_and_gstin(enabled_privacy):
    stream = StringIO()
    handler = logging.StreamHandler(stream)
    logger = logging.getLogger("privacy-log-test")
    logger.handlers = [handler]
    logger.propagate = False
    from infer.privacy.logging import install_log_redaction

    install_log_redaction(logger)
    logger.warning("payer 9876543210 GSTIN 27AAAAA0000A1Z5")
    output = stream.getvalue()
    assert "9876543210" not in output
    assert "27AAAAA0000A1Z5" not in output


def test_strict_mode_disables_optional_sie(monkeypatch):
    from infer.adapters.sie_client import enrichments_enabled

    monkeypatch.setenv("SIE_API_KEY", "test-key")
    monkeypatch.setenv("PRIVACY_MODE", "strict")
    assert not enrichments_enabled()


def test_media_encrypts_and_decrypts(tmp_path, enabled_privacy, monkeypatch):
    monkeypatch.setattr(media, "_record", lambda *args, **kwargs: None)
    target = media.write_media(tmp_path / "invoice.pdf", b"%PDF-test")
    assert target.suffix == ".enc"
    assert media.read_media(target) == b"%PDF-test"
    assert target.read_bytes() != b"%PDF-test"


def test_production_requires_master_key(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "api_key", "key")
    monkeypatch.setattr(settings, "privacy_encryption_enabled", False)
    with pytest.raises(PrivacyConfigError):
        crypto.validate_privacy_config()
