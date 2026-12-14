r"""Create a WHATSAPP-BUSINESS instance in a running Evolution API.

Run with the backend's PYTHONPATH:

    $env:PYTHONPATH = "src"; .\.venv\Scripts\python.exe scripts\create_evolution_instance.py

Required environment:
    EVOLUTION_API_KEY      Evolution AUTHENTICATION_API_KEY
    META_BUSINESS_TOKEN    permanent Business Manager access token
    META_PHONE_NUMBER_ID   Cloud API phone number ID
    META_BUSINESS_ID       WhatsApp Business account ID

Optional:
    EVOLUTION_BASE_URL     default http://localhost:8080
    EVOLUTION_INSTANCE     default ledgerflow
    LEDGERFLOW_WEBHOOK_URL per-instance webhook URL (if not using the global one)
"""

import json
import os
import sys
import urllib.error
import urllib.request


def _required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        print(f"Missing required environment variable: {name}", file=sys.stderr)
        raise SystemExit(2)
    return value


def main() -> int:
    base_url = os.environ.get("EVOLUTION_BASE_URL", "http://localhost:8080").rstrip("/")
    api_key = _required("EVOLUTION_API_KEY")
    instance = os.environ.get("EVOLUTION_INSTANCE", "ledgerflow").strip()

    body = {
        "instanceName": instance,
        "token": _required("META_BUSINESS_TOKEN"),
        "number": _required("META_PHONE_NUMBER_ID"),
        "businessId": _required("META_BUSINESS_ID"),
        "qrcode": False,
        "integration": "WHATSAPP-BUSINESS",
    }
    webhook_url = os.environ.get("LEDGERFLOW_WEBHOOK_URL", "").strip()
    if webhook_url:
        body["webhook"] = {
            "url": webhook_url,
            "byEvents": False,
            "base64": False,
            "events": ["MESSAGES_UPSERT", "CONNECTION_UPDATE"],
        }

    request = urllib.request.Request(
        f"{base_url}/instance/create",
        data=json.dumps(body).encode("utf-8"),
        headers={"apikey": api_key, "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            result = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")
        print(f"Evolution rejected instance creation (HTTP {error.code}): {detail}", file=sys.stderr)
        return 1
    except (OSError, ValueError) as error:
        print(f"Could not reach Evolution at {base_url}: {error}", file=sys.stderr)
        return 1

    print(json.dumps(result, indent=2))
    print(f"\nInstance '{instance}' created. Point Meta's WhatsApp webhook at {base_url}/webhook/meta")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
