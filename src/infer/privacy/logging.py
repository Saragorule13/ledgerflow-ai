"""Log redaction.

This filter is deliberately local-only: logging must never call a model or
block on the network. Phone numbers, GSTINs, emails, UTRs, account numbers and
long tokens are replaced before the record reaches a handler.
"""

import logging
import re

from infer.privacy.pii import redact

_TOKEN = re.compile(
    r"\b(?:sk|pk|api|key|token|secret)[-_]?[A-Za-z0-9]{12,}\b", re.IGNORECASE
)


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            record.msg = _TOKEN.sub("[TOKEN]", redact(str(record.msg), "log", use_sie=False))
            if isinstance(record.args, tuple):
                record.args = tuple(
                    _TOKEN.sub("[TOKEN]", redact(str(arg), "log", use_sie=False))
                    if isinstance(arg, str)
                    else arg
                    for arg in record.args
                )
            elif isinstance(record.args, dict):
                record.args = {
                    key: (
                        _TOKEN.sub("[TOKEN]", redact(str(value), "log", use_sie=False))
                        if isinstance(value, str)
                        else value
                    )
                    for key, value in record.args.items()
                }
        except Exception:  # noqa: BLE001 - logging must never break the request
            # A logging filter must never break the request path.
            record.msg = "[log redaction failed]"
            record.args = ()
        return True


def _install_filter(target: logging.Logger | logging.Handler) -> None:
    if any(isinstance(item, RedactingFilter) for item in target.filters):
        return
    target.addFilter(RedactingFilter())


def install_log_redaction(logger: logging.Logger | None = None) -> None:
    targets = (
        [logger]
        if logger is not None
        else [logging.getLogger(), logging.getLogger("infer")]
    )
    for target in targets:
        _install_filter(target)
        for handler in target.handlers:
            _install_filter(handler)


def mask_phone(value: str) -> str:
    digits = "".join(character for character in value if character.isdigit())
    if len(digits) <= 4:
        return "****"
    return f"****{digits[-4:]}"
