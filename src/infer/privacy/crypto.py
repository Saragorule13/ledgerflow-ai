"""Key derivation, AES-GCM envelopes, and HMAC helpers.

One master key is configured; subkeys are derived per purpose with HKDF so an
audit HMAC key can never decrypt a media file. Envelopes carry a key version so
rotation can be added without changing the schema.
"""

import base64
import hashlib
import hmac
import os

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from infer.config import get_settings

MAGIC = b"LFP1"
NONCE_BYTES = 12


class PrivacyConfigError(RuntimeError):
    """Encryption is enabled but the master key is missing or invalid."""


def _decode_master_key(value: str | None) -> bytes:
    if not value:
        raise PrivacyConfigError(
            "PRIVACY_MASTER_KEY is required when PRIVACY_ENCRYPTION_ENABLED=true."
        )
    try:
        key = base64.b64decode(value, validate=True)
    except (ValueError, TypeError) as error:
        raise PrivacyConfigError("PRIVACY_MASTER_KEY must be base64.") from error
    if len(key) != 32:
        raise PrivacyConfigError("PRIVACY_MASTER_KEY must decode to 32 bytes.")
    return key


def _master_key(value: str | bytes | None = None) -> bytes:
    if isinstance(value, bytes):
        return value
    settings = get_settings()
    configured = value or settings.privacy_master_key
    if configured:
        return _decode_master_key(configured)
    # Local/test only: HMAC still needs a stable secret. Production validation
    # requires a real key, so this fallback never protects real deployments.
    if settings.app_env.casefold() in {"local", "development", "test"}:
        return hashlib.sha256(b"ledgerflow-local-dev-privacy-key").digest()
    raise PrivacyConfigError("PRIVACY_MASTER_KEY is not configured.")


def derive_key(purpose: str, master_key: str | bytes | None = None) -> bytes:
    key = _master_key(master_key)
    return HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=None,
        info=f"ledgerflow:{purpose}:{get_settings().privacy_key_version}".encode(),
    ).derive(key)


def encryption_enabled() -> bool:
    settings = get_settings()
    if not settings.privacy_encryption_enabled:
        return False
    _decode_master_key(settings.privacy_master_key)
    return True


def _aad(purpose: str, context: bytes) -> bytes:
    return purpose.encode("utf-8") + b"|" + context


def encrypt_bytes(data: bytes, purpose: str, context: bytes = b"") -> bytes:
    key = derive_key(purpose)
    nonce = os.urandom(NONCE_BYTES)
    ciphertext = AESGCM(key).encrypt(nonce, data, _aad(purpose, context))
    version = get_settings().privacy_key_version.encode("utf-8")
    return MAGIC + b"\x00" + version + b"\x00" + nonce + ciphertext


def decrypt_bytes(payload: bytes, purpose: str, context: bytes = b"") -> bytes:
    if not payload.startswith(MAGIC + b"\x00"):
        raise PrivacyConfigError("Not a LedgerFlow privacy envelope.")
    rest = payload[len(MAGIC) + 1 :]
    version, separator, rest = rest.partition(b"\x00")
    if not separator:
        raise PrivacyConfigError("Privacy envelope has no key version.")
    if version.decode("utf-8", "replace") != get_settings().privacy_key_version:
        raise PrivacyConfigError("Privacy envelope uses a different key version.")
    if len(rest) < NONCE_BYTES + 16:
        raise PrivacyConfigError("Privacy envelope is truncated.")
    nonce, ciphertext = rest[:NONCE_BYTES], rest[NONCE_BYTES:]
    return AESGCM(derive_key(purpose)).decrypt(
        nonce, ciphertext, _aad(purpose, context)
    )


def encrypt_text(text: str | None, purpose: str, context: bytes = b"") -> bytes | None:
    if text is None or not encryption_enabled():
        return None
    return encrypt_bytes(text.encode("utf-8"), purpose, context)


def decrypt_text(payload: bytes | None, purpose: str, context: bytes = b"") -> str | None:
    if payload is None:
        return None
    return decrypt_bytes(payload, purpose, context).decode("utf-8")


def hmac_hex(value: str | bytes, purpose: str) -> str:
    message = value.encode("utf-8") if isinstance(value, str) else value
    return hmac.new(derive_key(purpose), message, hashlib.sha256).hexdigest()


def verify_hmac(value: str | bytes, signature: str | None, purpose: str) -> bool:
    if not signature:
        return False
    return hmac.compare_digest(hmac_hex(value, purpose), signature)


def sha256_hex(value: str | bytes) -> str:
    message = value.encode("utf-8") if isinstance(value, str) else value
    return hashlib.sha256(message).hexdigest()


def validate_privacy_config() -> None:
    settings = get_settings()
    if settings.privacy_mode not in {"balanced", "strict", "off"}:
        raise PrivacyConfigError("PRIVACY_MODE must be balanced, strict, or off.")
    local = settings.app_env.casefold() in {"local", "development", "test"}
    if settings.privacy_encryption_enabled:
        _decode_master_key(settings.privacy_master_key)
    if not local:
        if not settings.api_key:
            raise PrivacyConfigError("API_KEY is required outside local/test.")
        if not settings.privacy_encryption_enabled:
            raise PrivacyConfigError(
                "PRIVACY_ENCRYPTION_ENABLED must be true outside local/test."
            )
