"""PII redaction compatibility wrapper.

The implementation lives in :mod:`infer.privacy.pii` so storage, logs, model
prompts, and audit payloads share one detector. Local GSTIN/phone/email/account
patterns always run; SIE PII/GLiNER add names and other spans in balanced mode.
"""

from infer.privacy.pii import redact


def redact_text(text: str) -> str:
    return redact(text, purpose="storage")
