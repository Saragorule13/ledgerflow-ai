r"""Evaluate LedgerFlow invoice extraction on the synthetic Indian GST dataset.

Usage from the repository root:

    $env:PYTHONPATH = "src"
    .\.venv\Scripts\python.exe scripts\eval_dataset.py fetch --split test --limit 20
    .\.venv\Scripts\python.exe scripts\eval_dataset.py eval --report evals\report.json

``fetch`` downloads ``synthetic/metadata.jsonl`` and a balanced sample of
images into ``data/eval/indian-gst`` (gitignored). ``eval`` runs real SIE
extraction with a content-hash cache, compares against the dataset labels, and
writes a JSON report plus a printed summary. Nothing touches the LedgerFlow
database or API.
"""

from __future__ import annotations

import argparse
import sys
from decimal import Decimal
from pathlib import Path

from infer.adapters.sie_client import sie_configured
from infer.evals.dataset import fetch_dataset, load_selected
from infer.evals.metrics import (
    DEFAULT_MONEY_TOLERANCE,
    DEFAULT_NAME_FUZZY_THRESHOLD,
)
from infer.evals.runner import (
    format_summary,
    run_evaluation,
    write_report,
)

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA_DIR = ROOT / "data" / "eval" / "indian-gst"
DEFAULT_REPORT = ROOT / "evals" / "report.json"


def _fetch(args: argparse.Namespace) -> int:
    levels = None
    if args.levels:
        levels = [level.strip() for level in args.levels if level.strip()]
    selected = fetch_dataset(
        args.data_dir,
        split=args.split,
        limit=args.limit,
        levels=levels,
        force=args.force,
        progress=lambda name: print(f"downloaded {name}", flush=True),
    )
    counts: dict[str, int] = {}
    for entry in selected:
        level = str(entry.get("level") or "unknown")
        counts[level] = counts.get(level, 0) + 1
    print(
        f"Selected {len(selected)} invoice(s) from split={args.split} "
        f"into {args.data_dir}"
    )
    print("Levels: " + ", ".join(f"{level}={count}" for level, count in sorted(counts.items())))
    print(f"Manifest: {args.data_dir / 'selected.jsonl'}")
    return 0


def _eval(args: argparse.Namespace) -> int:
    if not sie_configured():
        print(
            "SIE_API_KEY is not configured; set it in .env to run real extraction.",
            file=sys.stderr,
        )
        return 1
    try:
        entries = load_selected(args.data_dir)
    except FileNotFoundError as error:
        print(f"{error}", file=sys.stderr)
        return 1
    cache_dir = None if args.no_cache else args.cache_dir
    report = run_evaluation(
        entries,
        args.data_dir,
        cache_dir=cache_dir,
        tolerance=Decimal(args.tolerance),
        fuzzy_threshold=args.fuzzy_threshold,
        split=args.split,
    )
    path = write_report(report, args.report)
    print(format_summary(report))
    print(f"\nReport written to {path}")
    return 0 if report["metrics"]["error_count"] == 0 else 2


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Fetch and evaluate the synthetic Indian GST invoice dataset.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    fetch_parser = subparsers.add_parser(
        "fetch",
        help="Download metadata and selected images into the gitignored data dir.",
    )
    fetch_parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    fetch_parser.add_argument("--split", default="test")
    fetch_parser.add_argument("--limit", type=int, default=20)
    fetch_parser.add_argument(
        "--levels",
        nargs="+",
        help="Optional subset of levels, e.g. clean scan photo.",
    )
    fetch_parser.add_argument("--force", action="store_true")
    fetch_parser.set_defaults(handler=_fetch)

    eval_parser = subparsers.add_parser(
        "eval",
        help="Run extraction on the selected entries and write a metrics report.",
    )
    eval_parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    eval_parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    eval_parser.add_argument(
        "--cache-dir",
        type=Path,
        default=None,
        help="SIE response cache directory (default: <data-dir>/cache).",
    )
    eval_parser.add_argument("--no-cache", action="store_true")
    eval_parser.add_argument(
        "--tolerance",
        default=str(DEFAULT_MONEY_TOLERANCE),
        help="Absolute money tolerance for numeric matches.",
    )
    eval_parser.add_argument(
        "--fuzzy-threshold",
        type=float,
        default=DEFAULT_NAME_FUZZY_THRESHOLD,
    )
    eval_parser.add_argument("--split", default=None)
    eval_parser.set_defaults(handler=_eval)
    return parser


def main() -> int:
    parser = _build_parser()
    args = parser.parse_args()
    if getattr(args, "cache_dir", None) is None:
        args.cache_dir = args.data_dir / "cache"
    return args.handler(args)


if __name__ == "__main__":
    raise SystemExit(main())
