"""Shared SIE client, model registry, and error handling.

Every SIE adapter goes through this module so that:

* one HTTP client (and connection pool) is reused instead of one per call;
* timeouts are explicit instead of the SDK defaults (150s read, 900s provisioning);
* SDK errors, which subclass ``Exception`` rather than ``RuntimeError``, become
  ``SIEUnavailableError`` so the API's existing error handling catches them.

Core extraction waits for a cold model. Optional enrichments (OCR evidence,
search, classification, guardrails, PII, translation) use a short provisioning
budget and are skipped when SIE is slow or down, so they never block an invoice.
Run ``scripts/warm_sie_models.py`` before a demo to start every model.
"""

import logging
import os
from collections.abc import Callable
from functools import lru_cache
from typing import Any

from dotenv import load_dotenv
from sie_sdk import SIEClient, SIEError

load_dotenv()

logger = logging.getLogger(__name__)

DEFAULT_BASE_URL = "https://api.superlinked.com"

# Model per capability. Each can be overridden with an environment variable,
# e.g. SIE_MODEL_SPEECH=nvidia/parakeet-tdt-0.6b-v3.
_DEFAULT_MODELS = {
    "extraction": "Qwen/Qwen3.8-27B-FP8",
    "reply": "Qwen/Qwen3.8-27B-FP8",
    "rerank": "Qwen/Qwen3-Reranker-0.6B",
    "speech": "openai/whisper-large-v3-turbo",
    "ocr_document": "docling",
    "ocr_image": "docling:ocr",
    "embedding": "BAAI/bge-m3",
    "entities": "fastino/gliner2-large-v1",
    "classify": "knowledgator/gliclass-instruct-large-v1.0",
    "guard": "Qwen/Qwen3Guard-Gen-4B",
    "pii": "superlinked/pii-redact",
    "translate": "google/madlad400-3b-mt",
}

class SIEUnavailableError(RuntimeError):
    """SIE could not complete a request (network, capacity, credits, or limits)."""


def model(capability: str) -> str:
    return os.environ.get(f"SIE_MODEL_{capability.upper()}", _DEFAULT_MODELS[capability])


def sie_configured() -> bool:
    return bool(os.environ.get("SIE_API_KEY"))


def enrichments_enabled() -> bool:
    """Optional SIE features run only with a key and outside strict privacy mode."""
    if os.environ.get("PRIVACY_MODE", "balanced").lower() == "strict":
        return False
    return sie_configured() and os.environ.get("SIE_ENRICHMENTS", "true").lower() not in {"0", "false", "no"}


def _float_env(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


CORE_PROVISION_TIMEOUT_S = _float_env("SIE_PROVISION_TIMEOUT_S", 120.0)
ENRICHMENT_PROVISION_TIMEOUT_S = _float_env("SIE_ENRICHMENT_PROVISION_TIMEOUT_S", 20.0)


@lru_cache(maxsize=1)
def get_sie_client() -> SIEClient:
    api_key = os.environ.get("SIE_API_KEY")
    if not api_key:
        raise SIEUnavailableError("SIE_API_KEY is not configured.")
    return SIEClient(
        api_key=api_key,
        base_url=os.environ.get("SIE_BASE_URL", DEFAULT_BASE_URL),
        connect_timeout_s=_float_env("SIE_CONNECT_TIMEOUT_S", 10.0),
        read_timeout_s=_float_env("SIE_READ_TIMEOUT_S", 90.0),
    )


def call_sie[T](what: str, request: Callable[[SIEClient], T], client: Any | None = None) -> T:
    """Run one SIE request and normalise SDK errors into SIEUnavailableError."""
    try:
        return request(client if client is not None else get_sie_client())
    except SIEUnavailableError:
        raise
    except SIEError as error:
        raise SIEUnavailableError(f"SIE {what} failed: {type(error).__name__}: {error}") from error


def optional_sie[T](what: str, request: Callable[[SIEClient], T], default: T) -> T:
    """Run an enrichment; on any SIE or parsing failure log it and return ``default``."""
    if not enrichments_enabled():
        return default
    try:
        return call_sie(what, request)
    except (SIEUnavailableError, KeyError, IndexError, TypeError, ValueError) as error:
        logger.warning("Skipping SIE %s: %s", what, error)
        return default
