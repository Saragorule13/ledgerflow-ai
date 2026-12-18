"""Typed Zoho Books integration errors.

Messages are safe to return to the operator: they never include access tokens,
refresh tokens, authorization codes, or the client secret.
"""


class ZohoError(RuntimeError):
    pass


class ZohoConfigError(ZohoError):
    pass


class ZohoNotConfigured(ZohoError):
    pass


class ZohoEncryptionRequired(ZohoError):
    pass


class ZohoNotConnected(ZohoError):
    pass


class ZohoValidationError(ZohoError):
    pass


class ZohoRunNotFound(ZohoError):
    pass


class ZohoAuthError(ZohoError):
    pass


class ZohoBlocked(ZohoError):
    def __init__(self, blockers: list[str], warnings: list[str] | None = None):
        self.blockers = list(blockers)
        self.warnings = list(warnings or [])
        super().__init__("; ".join(self.blockers) or "Blocked by LedgerFlow checks.")


class ZohoAlreadyPushed(ZohoError):
    def __init__(self, push: dict):
        self.push = push
        bill_number = push.get("bill_number") or push.get("zoho_bill_id") or "unknown"
        super().__init__(f"This invoice was already pushed to Zoho Books (bill {bill_number}).")


class ZohoAPIError(ZohoError):
    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        zoho_code: str | int | None = None,
    ):
        self.status_code = status_code
        self.zoho_code = zoho_code
        super().__init__(message)


class ZohoRateLimitError(ZohoAPIError):
    pass


class ZohoConnectionError(ZohoError):
    pass
