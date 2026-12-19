"""Fetch and adapt the synthetic Indian GST invoice dataset for evaluation.

Dataset: ``Divya52/indian-gst-invoices`` on Hugging Face (CC BY 4.0).
It contains synthetic Indian GST invoices with exact ground-truth JSON in
``synthetic/metadata.jsonl`` and images under ``synthetic/images/``.

All downloaded data goes under a gitignored ``data/`` directory; nothing here
writes to the repository's tracked files except the selected manifest when the
caller passes a data directory inside the repository (``data/`` is ignored).
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path
from typing import Any

from infer.evals.metrics import GoldInvoice, GoldLineItem, parse_decimal

DATASET_ID = "Divya52/indian-gst-invoices"
DATASET_URL = f"https://huggingface.co/datasets/{DATASET_ID}"
DATASET_LICENSE = "CC BY 4.0"
DATASET_NAME = "Indian GST invoices (synthetic)"
METADATA_URL = (
    f"https://huggingface.co/datasets/{DATASET_ID}"
    "/resolve/main/synthetic/metadata.jsonl"
)
METADATA_RELATIVE_PATH = "synthetic/metadata.jsonl"
SYNTHETIC_DIRNAME = "synthetic"
SELECTED_FILENAME = "selected.jsonl"


def image_url(file_name: str) -> str:
    return (
        f"https://huggingface.co/datasets/{DATASET_ID}"
        f"/resolve/main/synthetic/{file_name}"
    )


def fetch_url(url: str, timeout: float = 60.0) -> bytes:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "ledgerflow-eval/1.0"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read()
    except urllib.error.HTTPError as error:
        raise RuntimeError(
            f"HTTP {error.code} while fetching {url}"
        ) from error
    except urllib.error.URLError as error:
        raise RuntimeError(
            f"Could not fetch {url}: {error.reason}"
        ) from error


def load_metadata(path: Path) -> list[dict]:
    entries: list[dict] = []
    with Path(path).open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError as error:
                raise ValueError(
                    f"Invalid JSON on line {line_number} of {path}: {error}"
                ) from error
    return entries


def select_entries(
    entries: list[dict],
    *,
    split: str | None = None,
    limit: int | None = None,
    levels: list[str] | None = None,
) -> list[dict]:
    """Deterministically select a balanced sample across invoice levels.

    Entries are filtered by split/levels and round-robined across the level
    buckets (clean, photo, scan) so a small sample covers the difficulty range.
    """
    filtered = [
        entry
        for entry in entries
        if (split is None or entry.get("split") == split)
        and (levels is None or entry.get("level") in levels)
    ]
    filtered.sort(key=lambda entry: str(entry.get("id") or entry.get("file_name") or ""))
    if limit is None or limit <= 0 or limit >= len(filtered):
        return filtered

    buckets: dict[str, list[dict]] = {}
    for entry in filtered:
        buckets.setdefault(str(entry.get("level") or "unknown"), []).append(entry)
    ordered_levels = sorted(buckets)
    selected: list[dict] = []
    position = 0
    while len(selected) < limit:
        added = False
        for level in ordered_levels:
            bucket = buckets[level]
            if position < len(bucket):
                selected.append(bucket[position])
                added = True
                if len(selected) >= limit:
                    break
        if not added:
            break
        position += 1
    return selected


def entry_image_path(data_dir: Path, entry: dict) -> Path:
    return Path(data_dir) / SYNTHETIC_DIRNAME / str(entry["file_name"])


def load_selected(data_dir: Path) -> list[dict]:
    path = Path(data_dir) / SELECTED_FILENAME
    if not path.exists():
        raise FileNotFoundError(
            f"{path} does not exist. Run the fetch command first."
        )
    return load_metadata(path)


def _text_or_none(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _sum_present(values: list[Decimal | None]) -> Decimal | None:
    present = [value for value in values if value is not None]
    if not present:
        return None
    return sum(present, Decimal(0))


def gold_invoice_from_entry(entry: dict) -> GoldInvoice:
    """Map one dataset entry's label JSON to the fields we can score."""
    label = entry.get("label")
    if isinstance(label, str):
        label = json.loads(label)
    if not isinstance(label, dict):
        raise TypeError("Dataset entry has no label object.")
    supplier = label.get("supplier") or {}
    totals = label.get("totals") or {}

    tax_amount = _sum_present(
        [parse_decimal(totals.get(key)) for key in ("cgst", "sgst", "igst")]
    )
    round_off = parse_decimal(totals.get("round_off")) or Decimal(0)

    line_items = tuple(
        GoldLineItem(
            description=_text_or_none(item.get("description")),
            quantity=parse_decimal(item.get("quantity")),
            unit_price=parse_decimal(item.get("rate")),
            tax_rate=parse_decimal(item.get("gst_rate")),
            hsn_code=_text_or_none(item.get("hsn_sac")),
        )
        for item in (label.get("line_items") or [])
        if isinstance(item, dict)
    )

    return GoldInvoice(
        invoice_number=_text_or_none(label.get("invoice_number")),
        invoice_date=_text_or_none(label.get("invoice_date")),
        supplier_name=_text_or_none(supplier.get("name")),
        supplier_gstin=_text_or_none(supplier.get("gstin")),
        place_of_supply=_text_or_none(label.get("place_of_supply")),
        reverse_charge=(
            bool(label["reverse_charge"])
            if label.get("reverse_charge") is not None
            else None
        ),
        currency="INR",
        subtotal=parse_decimal(totals.get("taxable_value")),
        tax_amount=tax_amount,
        total_amount=parse_decimal(totals.get("grand_total")),
        round_off=round_off,
        line_items=line_items,
        supply_type=_text_or_none(label.get("supply_type")),
    )


def dataset_info(split: str | None, sample_size: int) -> dict:
    return {
        "name": DATASET_NAME,
        "dataset_id": DATASET_ID,
        "url": DATASET_URL,
        "license": DATASET_LICENSE,
        "config": SYNTHETIC_DIRNAME,
        "split": split,
        "sample_size": sample_size,
        "synthetic": True,
    }


def fetch_dataset(
    data_dir: Path,
    *,
    split: str = "test",
    limit: int = 20,
    levels: list[str] | None = None,
    force: bool = False,
    fetch: Callable[[str], bytes] = fetch_url,
    progress: Callable[[str], None] | None = None,
) -> list[dict]:
    """Download metadata and the selected image files into ``data_dir``."""
    data_dir = Path(data_dir)
    synthetic_dir = data_dir / SYNTHETIC_DIRNAME
    synthetic_dir.mkdir(parents=True, exist_ok=True)
    metadata_path = synthetic_dir / "metadata.jsonl"
    if force or not metadata_path.exists():
        metadata_path.write_bytes(fetch(METADATA_URL))

    entries = load_metadata(metadata_path)
    selected = select_entries(
        entries,
        split=split,
        limit=limit,
        levels=levels,
    )
    if not selected:
        raise ValueError(
            f"No entries matched split={split!r} levels={levels!r}."
        )

    for entry in selected:
        image_path = entry_image_path(data_dir, entry)
        if image_path.exists() and image_path.stat().st_size > 0 and not force:
            continue
        image_path.parent.mkdir(parents=True, exist_ok=True)
        image_path.write_bytes(fetch(image_url(entry["file_name"])))
        if progress is not None:
            progress(entry["file_name"])

    selected_path = data_dir / SELECTED_FILENAME
    with selected_path.open("w", encoding="utf-8") as handle:
        for entry in selected:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return selected
