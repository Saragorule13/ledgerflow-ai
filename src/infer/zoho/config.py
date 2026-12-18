"""Zoho Books data centers, scopes, and environment configuration."""

from dataclasses import dataclass
from urllib.parse import urlencode

from infer.config import get_settings
from infer.zoho.errors import ZohoConfigError, ZohoNotConfigured

DATA_CENTERS = {
    "in": {
        "accounts": "https://accounts.zoho.in",
        "api": "https://www.zohoapis.in/books/v3",
        "ui": "https://books.zoho.in",
    },
    "com": {
        "accounts": "https://accounts.zoho.com",
        "api": "https://www.zohoapis.com/books/v3",
        "ui": "https://books.zoho.com",
    },
    "eu": {
        "accounts": "https://accounts.zoho.eu",
        "api": "https://www.zohoapis.eu/books/v3",
        "ui": "https://books.zoho.eu",
    },
    "com.au": {
        "accounts": "https://accounts.zoho.com.au",
        "api": "https://www.zohoapis.com.au/books/v3",
        "ui": "https://books.zoho.com.au",
    },
    "jp": {
        "accounts": "https://accounts.zoho.jp",
        "api": "https://www.zohoapis.jp/books/v3",
        "ui": "https://books.zoho.jp",
    },
    "ca": {
        "accounts": "https://accounts.zohocloud.ca",
        "api": "https://www.zohoapis.ca/books/v3",
        "ui": "https://books.zohocloud.ca",
    },
}

SCOPES = (
    "ZohoBooks.bills.CREATE",
    "ZohoBooks.bills.READ",
    "ZohoBooks.contacts.CREATE",
    "ZohoBooks.contacts.READ",
    "ZohoBooks.settings.READ",
    "ZohoBooks.accountants.READ",
)

REQUIRED_ENV = (
    "ZOHO_CLIENT_ID",
    "ZOHO_CLIENT_SECRET",
    "ZOHO_REDIRECT_URI",
)


@dataclass(frozen=True)
class ZohoConfig:
    data_center: str
    accounts_base: str
    api_base: str
    ui_base: str
    client_id: str | None
    client_secret: str | None
    redirect_uri: str | None
    scopes: tuple[str, ...] = SCOPES

    @property
    def configured(self) -> bool:
        return bool(self.client_id and self.client_secret and self.redirect_uri)

    @property
    def missing_env(self) -> list[str]:
        missing = []
        if not self.client_id:
            missing.append("ZOHO_CLIENT_ID")
        if not self.client_secret:
            missing.append("ZOHO_CLIENT_SECRET")
        if not self.redirect_uri:
            missing.append("ZOHO_REDIRECT_URI")
        return missing


def get_zoho_config() -> ZohoConfig:
    settings = get_settings()
    data_center = (settings.zoho_data_center or "in").strip().lower()
    if data_center not in DATA_CENTERS:
        raise ZohoConfigError(
            "ZOHO_DATA_CENTER must be one of: " + ", ".join(sorted(DATA_CENTERS))
        )
    bases = DATA_CENTERS[data_center]
    return ZohoConfig(
        data_center=data_center,
        accounts_base=bases["accounts"],
        api_base=bases["api"],
        ui_base=bases["ui"],
        client_id=(settings.zoho_client_id or "").strip() or None,
        client_secret=(settings.zoho_client_secret or "").strip() or None,
        redirect_uri=(settings.zoho_redirect_uri or "").strip() or None,
    )


def require_zoho_configured(config: ZohoConfig) -> None:
    if not config.configured:
        missing = ", ".join(config.missing_env)
        raise ZohoNotConfigured(
            f"Zoho Books is not configured. Set {missing} before connecting."
        )


def authorize_url(config: ZohoConfig, state: str) -> str:
    require_zoho_configured(config)
    query = urlencode(
        {
            "response_type": "code",
            "client_id": config.client_id,
            "scope": ",".join(config.scopes),
            "redirect_uri": config.redirect_uri,
            "access_type": "offline",
            "prompt": "consent",
            "state": state,
        }
    )
    return f"{config.accounts_base}/oauth/v2/auth?{query}"


def bill_url(config: ZohoConfig, organization_id: str, bill_id: str) -> str:
    return f"{config.ui_base}/app#/bills/{bill_id}"
