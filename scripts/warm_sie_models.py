"""Start every SIE model LedgerFlow uses, so the first demo request is fast.

SIE scales idle models to zero. Optional features give up after a short
provisioning wait (SIE_ENRICHMENT_PROVISION_TIMEOUT_S, default 20s) and are
skipped, so run this a few minutes before a demo:

    .\\.venv\\Scripts\\python.exe scripts\\warm_sie_models.py

Each request is tiny and costs a few credits.
"""

import io
import math
import struct
import sys
import time
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from sie_sdk import SIEError

from infer.adapters.sie_client import get_sie_client, model

PROVISION_TIMEOUT_S = 900


def _tone() -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(b"".join(struct.pack("<h", int(2000 * math.sin(i / 6))) for i in range(8000)))
    return buffer.getvalue()


def main() -> None:
    sie = get_sie_client()
    sample_pdf = Path("output/pdf/fake_invoice_demo.pdf")
    sample_png = Path("output/pdf/fake_invoice_demo.png")
    checks = {
        "extraction": lambda: sie.chat_completions(model("extraction"), [{"role": "user", "content": "Reply OK"}], max_completion_tokens=4, provision_timeout_s=PROVISION_TIMEOUT_S),
        "rerank": lambda: sie.score(model("rerank"), {"text": "stationery"}, [{"id": "0", "text": "HSN 4820 notebooks"}], provision_timeout_s=PROVISION_TIMEOUT_S),
        "speech": lambda: sie.extract(model("speech"), {"audio": {"data": _tone(), "format": "wav"}}, provision_timeout_s=PROVISION_TIMEOUT_S),
        "ocr_document": lambda: sie.extract(model("ocr_document"), {"document": {"data": sample_pdf.read_bytes(), "format": "pdf"}}, provision_timeout_s=PROVISION_TIMEOUT_S),
        "ocr_image": lambda: sie.extract(model("ocr_image"), {"images": [sample_png.read_bytes()]}, provision_timeout_s=PROVISION_TIMEOUT_S),
        "embedding": lambda: sie.encode(model("embedding"), [{"text": "Sharma Traders"}], output_types=["dense"], provision_timeout_s=PROVISION_TIMEOUT_S),
        "entities": lambda: sie.extract(model("entities"), {"text": "payment for bill 1042"}, labels=["bill number"], provision_timeout_s=PROVISION_TIMEOUT_S),
        "classify": lambda: sie.extract(model("classify"), {"text": "gym membership"}, labels=["club membership", "business goods"], provision_timeout_s=PROVISION_TIMEOUT_S),
        "guard": lambda: sie.chat_completions(model("guard"), [{"role": "user", "content": "Invoice status?"}], max_completion_tokens=20, provision_timeout_s=PROVISION_TIMEOUT_S),
        "pii": lambda: sie.extract(model("pii"), {"text": "Call 9876543210"}, provision_timeout_s=PROVISION_TIMEOUT_S),
        "translate": lambda: sie.generate(model("translate"), "<2mr> Balance due INR 6800.", max_new_tokens=32, provision_timeout_s=PROVISION_TIMEOUT_S),
    }
    failures = 0
    for capability, request in checks.items():
        started = time.time()
        try:
            request()
            print(f"  ready  {capability:<13} {model(capability)}  ({time.time() - started:.1f}s)")
        except (SIEError, OSError, KeyError, ValueError) as error:
            failures += 1
            print(f"  FAILED {capability:<13} {model(capability)}: {type(error).__name__}: {error}")
    sie.close()
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
