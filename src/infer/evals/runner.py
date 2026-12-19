"""Run invoice extraction against gold dataset entries and aggregate metrics."""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from infer.adapters.sie_client import model
from infer.adapters.sie_extractor import extract_invoice_with_sie
from infer.evals.dataset import (
    DATASET_LICENSE,
    dataset_info,
    entry_image_path,
    gold_invoice_from_entry,
)
from infer.evals.metrics import (
    DEFAULT_MONEY_TOLERANCE,
    DEFAULT_NAME_FUZZY_THRESHOLD,
    aggregate,
    score_invoice,
)
from infer.rules.confidence_rules import validate_extraction_confidence
from infer.rules.invoice_rules import validate_invoice_totals
from infer.schemas.invoice import InvoiceCandidate, NormalizedInput

ExtractFn = Callable[[Path], tuple[dict, float | None]]

LIMITATIONS = [
    "The dataset is synthetic (25 products, 4 layouts): extraction numbers are directional, not production accuracy.",
    "Buyer name/GSTIN, supplier state code, supply type, and the CGST/SGST/IGST split are not in InvoiceCandidate and are not scored.",
    "HSN top-3 accuracy is not computed because extraction returns only one HSN code per line item.",
    "The dataset prints a round_off in grand_total; LedgerFlow's totals rule has no round_off field, so strict reconciliation can hold otherwise-correct invoices.",
    "The fixed test split is sampled deterministically; small sample sizes have wide uncertainty.",
]


def _mime_type(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".png":
        return "image/png"
    if suffix in {".jpg", ".jpeg"}:
        return "image/jpeg"
    raise ValueError(f"Unsupported image type for extraction: {path.name}")


def extract_with_sie(image_path: Path) -> tuple[dict, float]:
    """Run the same extraction adapter the upload endpoint uses for photos."""
    normalized = NormalizedInput(
        source_type="photo",
        filename=image_path.name,
        mime_type=_mime_type(image_path),
        storage_path=str(image_path),
        received_at=datetime.now(UTC),
    )
    started = time.perf_counter()
    candidate = extract_invoice_with_sie(normalized)
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    return candidate.model_dump(mode="json"), elapsed_ms


def _cache_key(image_path: Path) -> str:
    return hashlib.sha256(image_path.read_bytes()).hexdigest()


def _cache_file(cache_dir: Path, key: str) -> Path:
    return cache_dir / f"{key}.json"


def _read_cache(cache_dir: Path, key: str) -> dict | None:
    path = _cache_file(cache_dir, key)
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    candidate = payload.get("candidate")
    return candidate if isinstance(candidate, dict) else None


def _write_cache(cache_dir: Path, key: str, candidate: dict) -> None:
    cache_dir.mkdir(parents=True, exist_ok=True)
    _cache_file(cache_dir, key).write_text(
        json.dumps({"candidate": candidate}, ensure_ascii=False),
        encoding="utf-8",
    )


def _evaluate_rules(candidate_dict: dict) -> dict:
    try:
        candidate = InvoiceCandidate.model_validate(candidate_dict)
    except Exception as error:  # noqa: BLE001 - report malformed model output
        return {"validation_error": f"{type(error).__name__}: {error}"}
    totals = validate_invoice_totals(candidate)
    confidence = validate_extraction_confidence(candidate)
    return {
        "totals": totals.status,
        "totals_reason": totals.reason,
        "confidence": confidence.status,
        "confidence_reason": confidence.reason,
    }


def _score_entry(
    entry: dict,
    data_dir: Path,
    extract_fn: ExtractFn,
    cache_dir: Path | None,
    tolerance: Decimal,
    fuzzy_threshold: float,
) -> dict:
    row: dict[str, Any] = {
        "id": entry.get("id"),
        "file_name": entry.get("file_name"),
        "split": entry.get("split"),
        "level": entry.get("level"),
        "layout": entry.get("layout"),
        "supply_type": entry.get("supply_type"),
    }
    image_path = entry_image_path(data_dir, entry)
    if not image_path.exists():
        row["status"] = "error"
        row["error"] = (
            f"Image not found: {image_path}. Re-run the fetch command "
            "for this selection."
        )
        return row

    gold = gold_invoice_from_entry(entry)
    row["gold_round_off"] = float(gold.round_off)

    cached = False
    candidate: dict | None = None
    latency_ms: float | None = None
    if cache_dir is not None:
        key = _cache_key(image_path)
        candidate = _read_cache(cache_dir, key)
        cached = candidate is not None
    if candidate is None:
        try:
            candidate, latency_ms = extract_fn(image_path)
        except Exception as error:  # noqa: BLE001 - record per-invoice failures
            row["status"] = "error"
            row["error"] = f"{type(error).__name__}: {error}"
            return row
        if cache_dir is not None:
            _write_cache(cache_dir, key, candidate)

    row.update(
        score_invoice(
            candidate,
            gold,
            tolerance=tolerance,
            fuzzy_threshold=fuzzy_threshold,
        )
    )
    row["status"] = "ok"
    row["cached"] = cached
    row["latency_ms"] = None if cached else latency_ms
    row["rules"] = _evaluate_rules(candidate)
    return row


def run_evaluation(
    entries: list[dict],
    data_dir: Path,
    *,
    extract_fn: ExtractFn | None = None,
    cache_dir: Path | None = None,
    tolerance: Decimal = DEFAULT_MONEY_TOLERANCE,
    fuzzy_threshold: float = DEFAULT_NAME_FUZZY_THRESHOLD,
    split: str | None = None,
) -> dict:
    extractor = extract_fn or extract_with_sie
    rows = [
        _score_entry(
            entry=entry,
            data_dir=Path(data_dir),
            extract_fn=extractor,
            cache_dir=cache_dir,
            tolerance=tolerance,
            fuzzy_threshold=fuzzy_threshold,
        )
        for entry in entries
    ]
    metrics = aggregate(
        rows,
        fuzzy_threshold=fuzzy_threshold,
        tolerance=tolerance,
    )
    if split is None:
        splits = sorted({str(entry.get("split")) for entry in entries})
        split = ",".join(splits) if splits else None
    return {
        "dataset": dataset_info(split, len(entries)),
        "generated_at": datetime.now(UTC).isoformat(),
        "extractor": {
            "capability": "extraction",
            "model": model("extraction"),
        },
        "thresholds": {
            "money_tolerance": str(tolerance),
            "name_fuzzy_threshold": fuzzy_threshold,
        },
        "metrics": metrics,
        "per_invoice": rows,
        "limitations": LIMITATIONS,
    }


def write_report(report: dict, report_path: Path) -> Path:
    path = Path(report_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return path


def _fmt_pct(value: float | None) -> str:
    if value is None:
        return "n/a"
    return f"{value * 100:.1f}%"


def _fmt_number(value: float | None, digits: int = 3) -> str:
    if value is None:
        return "n/a"
    return f"{value:.{digits}f}"


def format_summary(report: dict) -> str:
    dataset = report["dataset"]
    metrics = report["metrics"]
    lines = [
        f"Dataset: {dataset['name']} ({dataset['dataset_id']}, {DATASET_LICENSE}, synthetic)",
        (
            f"Split: {dataset.get('split')}  sample_size={dataset['sample_size']}  "
            f"ok={metrics['ok_count']}  errors={metrics['error_count']}"
        ),
        "",
        f"Header all-correct rate: {_fmt_pct(metrics['header_all_correct_rate'])}",
        "Field accuracy:",
    ]
    for field, stats in metrics["field_accuracy"].items():
        suffix = ""
        if stats.get("fuzzy_accuracy") is not None:
            suffix = (
                f"  fuzzy>={stats['fuzzy_threshold']:.2f}: "
                f"{_fmt_pct(stats['fuzzy_accuracy'])}"
            )
        lines.append(
            f"  {field:<16} {_fmt_pct(stats['accuracy']):>7}  "
            f"({stats['correct']}/{stats['applicable']}){suffix}"
        )
    line_items = metrics["line_items"]
    lines.extend(
        [
            "",
            (
                f"Line items: P={_fmt_number(line_items['precision'])} "
                f"R={_fmt_number(line_items['recall'])} "
                f"F1={_fmt_number(line_items['f1'])}  "
                f"matched={line_items['matched']}/{line_items['gold_total']} "
                f"missing={line_items['missing']} extra={line_items['extra']}  "
                f"exact_count={_fmt_pct(line_items['exact_count_rate'])}"
            ),
        ]
    )
    for field, stats in line_items["field_accuracy"].items():
        lines.append(
            f"  {field:<16} {_fmt_pct(stats['accuracy']):>7}  "
            f"({stats['correct']}/{stats['applicable']})"
        )
    fuzzy = line_items["description_fuzzy"]
    lines.append(
        f"  {'description_fuzzy':<16} {_fmt_pct(fuzzy['accuracy']):>7}  "
        f"mean_sim={_fmt_number(fuzzy['mean_similarity'])}"
    )
    confidence = metrics["confidence"]
    latency = metrics["latency"]
    rules = metrics["rules_observed"]
    lines.extend(
        [
            "",
            (
                f"Confidence: mean={_fmt_number(confidence['mean_predicted'])} "
                f"ece={_fmt_number(confidence['ece'])} "
                f"accuracy={_fmt_pct(confidence['accuracy'])}"
            ),
            (
                f"Latency (fresh calls): n={latency['count']} "
                f"p50={_fmt_number(latency['p50_ms'], 1)}ms "
                f"p95={_fmt_number(latency['p95_ms'], 1)}ms"
            ),
            (
                f"Rules observed: totals pass={_fmt_pct(rules['totals_pass_rate'])} "
                f"confidence pass={_fmt_pct(rules['confidence_pass_rate'])}"
            ),
            "",
            "Limitations:",
        ]
    )
    lines.extend(f"- {item}" for item in report.get("limitations", []))
    return "\n".join(lines)
