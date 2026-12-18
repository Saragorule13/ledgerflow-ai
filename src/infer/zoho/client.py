"""Minimal Zoho Books v3 HTTP client.

The transport is injectable so the whole integration can be tested without
network access. Tokens and client secrets are only placed in request headers
or form bodies and are never included in raised error messages.
"""

import json
from collections.abc import Callable
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from infer.zoho.config import ZohoConfig
from infer.zoho.errors import (
    ZohoAPIError,
    ZohoAuthError,
    ZohoConnectionError,
    ZohoRateLimitError,
)

Transport = Callable[[str, str, dict[str, str], bytes | None, float], tuple[int, bytes]]


def default_transport(
    method: str,
    url: str,
    headers: dict[str, str],
    body: bytes | None,
    timeout: float,
) -> tuple[int, bytes]:
    request = Request(url, data=body, headers=headers, method=method)
    try:
        with urlopen(request, timeout=timeout) as response:
            return int(response.status), response.read()
    except HTTPError as error:
        return int(error.code), error.read()
    except (URLError, TimeoutError, OSError) as error:
        raise ZohoConnectionError(f"Could not reach Zoho Books: {error}") from error


def _decode_json(payload: bytes) -> dict:
    if not payload:
        return {}
    try:
        data = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ZohoAPIError("Zoho Books returned an unreadable response.") from error
    return data if isinstance(data, dict) else {"data": data}


class ZohoClient:
    def __init__(self, config: ZohoConfig, transport: Transport | None = None):
        self.config = config
        self.transport = transport or default_transport

    def _call(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        json_body: dict | None = None,
        form_body: dict | None = None,
        timeout: float = 25.0,
    ) -> dict:
        request_headers = {"Accept": "application/json", "User-Agent": "LedgerFlow/1"}
        if headers:
            request_headers.update(headers)
        body: bytes | None = None
        if json_body is not None:
            request_headers["Content-Type"] = "application/json"
            body = json.dumps(json_body).encode("utf-8")
        elif form_body is not None:
            request_headers["Content-Type"] = "application/x-www-form-urlencoded"
            body = urlencode(form_body).encode("utf-8")

        status, payload = self.transport(method, url, request_headers, body, timeout)
        data = _decode_json(payload)
        message = str(
            data.get("message")
            or data.get("error_description")
            or data.get("error")
            or f"Zoho Books request failed (HTTP {status})."
        )
        if status == 401:
            raise ZohoAuthError(message)
        if status == 429:
            raise ZohoRateLimitError(
                "Zoho Books rate limit reached. Try again shortly.",
                status_code=status,
                zoho_code=data.get("code"),
            )
        if status >= 400:
            raise ZohoAPIError(
                message,
                status_code=status,
                zoho_code=data.get("code"),
            )
        if data.get("error"):
            raise ZohoAuthError(message)
        if data.get("code") not in (None, 0, "0"):
            raise ZohoAPIError(
                message,
                status_code=status,
                zoho_code=data.get("code"),
            )
        return data

    @staticmethod
    def _auth_header(access_token: str) -> dict[str, str]:
        return {"Authorization": f"Zoho-oauthtoken {access_token}"}

    # --- OAuth -----------------------------------------------------------------

    def exchange_code(self, code: str) -> dict:
        return self._call(
            "POST",
            f"{self.config.accounts_base}/oauth/v2/token",
            form_body={
                "grant_type": "authorization_code",
                "client_id": self.config.client_id or "",
                "client_secret": self.config.client_secret or "",
                "redirect_uri": self.config.redirect_uri or "",
                "code": code,
            },
        )

    def refresh_access_token(self, refresh_token: str) -> dict:
        return self._call(
            "POST",
            f"{self.config.accounts_base}/oauth/v2/token",
            form_body={
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
                "client_id": self.config.client_id or "",
                "client_secret": self.config.client_secret or "",
            },
        )

    def revoke_token(self, token: str) -> dict:
        return self._call(
            "POST",
            f"{self.config.accounts_base}/oauth/v2/token/revoke?token={quote(token, safe='')}",
        )

    # --- Organizations and masters ---------------------------------------------

    def list_organizations(self, access_token: str) -> list[dict]:
        data = self._call(
            "GET",
            f"{self.config.api_base}/organizations",
            headers=self._auth_header(access_token),
        )
        return list(data.get("organizations") or [])

    def get_organization(self, access_token: str, organization_id: str) -> dict:
        data = self._call(
            "GET",
            f"{self.config.api_base}/organizations/"
            f"{quote(organization_id, safe='')}",
            headers=self._auth_header(access_token),
        )
        return data.get("organization") or {}

    def list_contacts(
        self,
        access_token: str,
        organization_id: str,
        *,
        search_text: str | None = None,
        page: int = 1,
        per_page: int = 200,
    ) -> list[dict]:
        params = {
            "organization_id": organization_id,
            "contact_type": "vendor",
            "page": str(page),
            "per_page": str(per_page),
        }
        if search_text:
            params["search_text"] = search_text
        data = self._call(
            "GET",
            f"{self.config.api_base}/contacts?{urlencode(params)}",
            headers=self._auth_header(access_token),
        )
        return list(data.get("contacts") or [])

    def get_contact(
        self, access_token: str, organization_id: str, contact_id: str
    ) -> dict:
        data = self._call(
            "GET",
            f"{self.config.api_base}/contacts/{quote(contact_id, safe='')}"
            f"?organization_id={quote(organization_id, safe='')}",
            headers=self._auth_header(access_token),
        )
        return data.get("contact") or {}

    def create_contact(
        self, access_token: str, organization_id: str, payload: dict
    ) -> dict:
        data = self._call(
            "POST",
            f"{self.config.api_base}/contacts?organization_id="
            f"{quote(organization_id, safe='')}",
            headers=self._auth_header(access_token),
            json_body=payload,
        )
        return data.get("contact") or {}

    def list_chart_of_accounts(
        self, access_token: str, organization_id: str
    ) -> list[dict]:
        data = self._call(
            "GET",
            f"{self.config.api_base}/chartofaccounts?organization_id="
            f"{quote(organization_id, safe='')}",
            headers=self._auth_header(access_token),
        )
        return list(data.get("chartofaccounts") or [])

    def list_taxes(self, access_token: str, organization_id: str) -> list[dict]:
        data = self._call(
            "GET",
            f"{self.config.api_base}/settings/taxes?organization_id="
            f"{quote(organization_id, safe='')}",
            headers=self._auth_header(access_token),
        )
        return list(data.get("taxes") or [])

    def list_bills(
        self,
        access_token: str,
        organization_id: str,
        *,
        bill_number: str | None = None,
        vendor_id: str | None = None,
    ) -> list[dict]:
        params = {"organization_id": organization_id, "per_page": "200"}
        if bill_number:
            params["bill_number"] = bill_number
        if vendor_id:
            params["vendor_id"] = vendor_id
        data = self._call(
            "GET",
            f"{self.config.api_base}/bills?{urlencode(params)}",
            headers=self._auth_header(access_token),
        )
        return list(data.get("bills") or [])

    def create_bill(
        self, access_token: str, organization_id: str, payload: dict
    ) -> dict:
        data = self._call(
            "POST",
            f"{self.config.api_base}/bills?organization_id="
            f"{quote(organization_id, safe='')}",
            headers=self._auth_header(access_token),
            json_body=payload,
        )
        return data.get("bill") or {}
