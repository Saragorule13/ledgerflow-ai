r"""Smoke test the Evolution outbound adapter.

    $env:PYTHONPATH = "src"; .\.venv\Scripts\python.exe scripts\evolution_smoke.py 919999999999 "hello"

Requires EVOLUTION_BASE_URL, EVOLUTION_API_KEY and EVOLUTION_INSTANCE in the
environment (or .env, which config.py loads).
"""

import sys

from infer.adapters.evolution_whatsapp import send_evolution_text
from infer.config import get_settings


def main() -> int:
    if len(sys.argv) < 2:
        print("Usage: evolution_smoke.py <recipient-number> [message]", file=sys.stderr)
        return 2
    recipient = sys.argv[1]
    message = sys.argv[2] if len(sys.argv) > 2 else "LedgerFlow evolution smoke test"

    settings = get_settings()
    if not (settings.evolution_base_url and settings.evolution_api_key):
        print("Set EVOLUTION_BASE_URL and EVOLUTION_API_KEY first.", file=sys.stderr)
        return 2

    response = send_evolution_text(
        settings.evolution_base_url,
        settings.evolution_api_key,
        settings.evolution_instance,
        recipient,
        message,
    )
    print(response)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
