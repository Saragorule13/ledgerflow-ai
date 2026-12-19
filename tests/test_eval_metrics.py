from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

from infer.evals.dataset import (
    fetch_dataset,
    gold_invoice_from_entry,
    load_selected,
    select_entries,
)
from infer.evals.metrics import (
    aggregate,
    normalize_hsn,
    place_of_supply_matches,
    score_invoice,
)
from infer.evals.runner import (
    format_summary,
    run_evaluation,
    write_report,
)


def _label() -> dict:
    return {
        "invoice_number": "INV/25-26/0692",
        "invoice_date": "2026-01-26",
        "supplier": {
            "name": "Bharat Traders Pvt Ltd",
            "gstin": "36GUOCL7121F4Z2",
            "address": "299, Main Bazaar, Hyderabad - 502078",
            "state": "Telangana",
            "state_code": "36",
        },
        "buyer": {
            "name": "Ganga Marketing",
            "gstin": None,
            "address": "36, Main Bazaar, New Delhi - 110051",
            "state": "Delhi",
            "state_code": "07",
        },
        "place_of_supply": "Delhi (07)",
        "supply_type": "inter_state",
        "reverse_charge": False,
        "line_items": [
            {
                "description": "Masala Tea 1kg",
                "hsn_sac": "0902",
                "quantity": 3.0,
                "unit": "PKT",
                "rate": 391.0,
                "taxable_value": 1173.0,
                "gst_rate": 5.0,
                "cgst_amount": None,
                "sgst_amount": None,
                "igst_amount": 58.65,
                "total": None,
            },
            {
                "description": "A4 Copier Paper 75 GSM",
                "hsn_sac": "4802",
                "quantity": 2.0,
                "unit": "REAM",
                "rate": 269.0,
                "taxable_value": 538.0,
                "gst_rate": 18.0,
                "cgst_amount": None,
                "sgst_amount": None,
                "igst_amount": 96.84,
                "total": None,
            },
        ],
        "totals": {
            "taxable_value": 1711.0,
            "cgst": 0.0,
            "sgst": 0.0,
            "igst": 155.49,
            "round_off": 0.0,
            "grand_total": 1866.49,
        },
    }


def _entry(label: dict | None = None, **overrides) -> dict:
    entry = {
        "id": "syn_0_00000",
        "file_name": "images/syn_0_00000.png",
        "split": "test",
        "level": "clean",
        "layout": "classic",
        "supply_type": "inter_state",
        "label": json.dumps(label or _label()),
    }
    entry.update(overrides)
    return entry


def _candidate(label: dict | None = None) -> dict:
    label = label or _label()
    totals = label["totals"]
    tax = Decimal(str(totals["cgst"])) + Decimal(str(totals["sgst"])) + Decimal(
        str(totals["igst"])
    )
    return {
        "supplier_name": label["supplier"]["name"],
        "supplier_gstin": label["supplier"]["gstin"],
        "invoice_number": label["invoice_number"],
        "invoice_date": label["invoice_date"],
        "subtotal": str(totals["taxable_value"]),
        "discount_amount": "0",
        "freight_amount": "0",
        "other_charges_amount": "0",
        "cess_amount": "0",
        "tax_amount": str(tax),
        "total_amount": str(totals["grand_total"]),
        "place_of_supply": label["place_of_supply"],
        "reverse_charge": label["reverse_charge"],
        "currency": "INR",
        "line_items": [
            {
                "description": item["description"],
                "quantity": str(item["quantity"]),
                "unit_price": str(item["rate"]),
                "tax_rate": str(item["gst_rate"]),
                "hsn_code": item["hsn_sac"],
                "confidence": 0.98,
            }
            for item in label["line_items"]
        ],
        "confidence": 0.96,
        "source": "sie",
    }


def test_gold_invoice_maps_dataset_label_fields():
    gold = gold_invoice_from_entry(_entry())
    assert gold.supplier_name == "Bharat Traders Pvt Ltd"
    assert gold.supplier_gstin == "36GUOCL7121F4Z2"
    assert gold.invoice_number == "INV/25-26/0692"
    assert gold.invoice_date == "2026-01-26"
    assert gold.place_of_supply == "Delhi (07)"
    assert gold.reverse_charge is False
    assert gold.currency == "INR"
    assert gold.subtotal == Decimal("1711.0")
    assert gold.tax_amount == Decimal("155.49")
    assert gold.total_amount == Decimal("1866.49")
    assert gold.round_off == Decimal(0)
    assert gold.supply_type == "inter_state"
    assert len(gold.line_items) == 2
    first = gold.line_items[0]
    assert first.description == "Masala Tea 1kg"
    assert first.quantity == Decimal("3.0")
    assert first.unit_price == Decimal("391.0")
    assert first.tax_rate == Decimal("5.0")
    assert first.hsn_code == "0902"


def test_score_invoice_exact_match():
    gold = gold_invoice_from_entry(_entry())
    result = score_invoice(_candidate(), gold)
    assert result["confidence"] == 0.96
    assert result["header_all_correct"] is True
    for record in result["header"].values():
        assert record["outcome"] == "correct"
    line_items = result["line_items"]
    assert line_items["matched"] == 2
    assert line_items["missing"] == 0
    assert line_items["extra"] == 0
    assert line_items["exact_count"] is True
    for pair in line_items["pairs"]:
        for field in ("description", "quantity", "unit_price", "tax_rate", "hsn_code"):
            assert pair[field]["outcome"] == "correct"


def test_normalization_and_tolerances():
    gold = gold_invoice_from_entry(_entry())
    candidate = _candidate()
    candidate["supplier_gstin"] = "36guocl 7121f4z2"
    candidate["supplier_name"] = "  bharat   traders pvt ltd "
    candidate["place_of_supply"] = "Delhi"
    candidate["currency"] = "Rs."
    candidate["line_items"][0]["hsn_code"] = "902"
    candidate["total_amount"] = "1866.495"
    result = score_invoice(candidate, gold)
    assert result["header"]["supplier_gstin"]["outcome"] == "correct"
    assert result["header"]["supplier_name"]["outcome"] == "correct"
    assert result["header"]["place_of_supply"]["outcome"] == "correct"
    assert result["header"]["currency"]["outcome"] == "correct"
    assert result["header"]["total_amount"]["outcome"] == "correct"
    assert result["line_items"]["pairs"][0]["hsn_code"]["outcome"] == "correct"

    candidate = _candidate()
    candidate["total_amount"] = "1866.51"
    result = score_invoice(candidate, gold)
    record = result["header"]["total_amount"]
    assert record["outcome"] == "incorrect"
    assert record["abs_error"] == 0.02
    assert result["header_all_correct"] is False

    assert place_of_supply_matches("Delhi (07)", "07")
    assert place_of_supply_matches("Delhi (07)", "Delhi")
    assert not place_of_supply_matches("Delhi (07)", "Gujarat (24)")
    assert normalize_hsn("0902") == normalize_hsn("902")


def test_null_gold_fields_are_skipped_and_false_positives_flagged():
    label = _label()
    label["supplier"]["gstin"] = None
    gold = gold_invoice_from_entry(_entry(label))

    candidate = _candidate(label)
    candidate["supplier_gstin"] = ""
    result = score_invoice(candidate, gold)
    record = result["header"]["supplier_gstin"]
    assert record["outcome"] == "skipped_null_gold"
    assert not record.get("false_positive")

    candidate["supplier_gstin"] = "36GUOCL7121F4Z2"
    result = score_invoice(candidate, gold)
    record = result["header"]["supplier_gstin"]
    assert record["outcome"] == "skipped_null_gold"
    assert record["false_positive"] is True


def test_line_item_matching_handles_missing_and_extra_items():
    gold = gold_invoice_from_entry(_entry())
    candidate = _candidate()
    candidate["line_items"] = [candidate["line_items"][0]]
    candidate["line_items"].append(
        {
            "description": "Leather Shoes",
            "quantity": "1",
            "unit_price": "1255",
            "tax_rate": "5",
            "hsn_code": "6403",
            "confidence": 0.9,
        }
    )
    result = score_invoice(candidate, gold)
    line_items = result["line_items"]
    assert line_items["gold_count"] == 2
    assert line_items["predicted_count"] == 2
    assert line_items["matched"] == 1
    assert line_items["missing"] == 1
    assert line_items["extra"] == 1
    assert line_items["exact_count"] is True


def _row(candidate: dict, gold, *, confidence: float | None = 0.96, latency=100.0,
         rules=None, status="ok", round_off=0.0) -> dict:
    row = {
        "status": status,
        "confidence": confidence,
        "latency_ms": latency,
        "gold_round_off": round_off,
        "rules": rules or {"totals": "pass", "confidence": "pass"},
    }
    if status == "ok":
        row.update(score_invoice(candidate, gold))
        row["confidence"] = confidence
    return row


def test_aggregate_metrics():
    gold = gold_invoice_from_entry(_entry())
    good = _row(_candidate(), gold, latency=100.0)

    bad_candidate = _candidate()
    bad_candidate["total_amount"] = "999.00"
    bad_candidate["line_items"] = [bad_candidate["line_items"][0]]
    bad = _row(
        bad_candidate,
        gold,
        confidence=0.4,
        latency=300.0,
        rules={"totals": "hold", "confidence": "hold"},
        round_off=0.25,
    )
    error = {"status": "error", "error": "SIEUnavailableError: timeout"}
    metrics = aggregate([good, bad, error], fuzzy_threshold=0.85)

    assert metrics["invoice_count"] == 3
    assert metrics["ok_count"] == 2
    assert metrics["error_count"] == 1
    assert metrics["header_all_correct_rate"] == 0.5
    total_stats = metrics["field_accuracy"]["total_amount"]
    assert total_stats["applicable"] == 2
    assert total_stats["correct"] == 1
    assert total_stats["accuracy"] == 0.5
    assert total_stats["max_abs_error"] is not None
    supplier_stats = metrics["field_accuracy"]["supplier_name"]
    assert supplier_stats["fuzzy_accuracy"] == 1.0

    line_items = metrics["line_items"]
    assert line_items["matched"] == 3
    assert line_items["gold_total"] == 4
    assert line_items["predicted_total"] == 3
    assert line_items["missing"] == 1
    assert line_items["precision"] == 1.0
    assert line_items["recall"] == 0.75
    assert line_items["f1"] == round(2 * 1.0 * 0.75 / 1.75, 4)

    confidence = metrics["confidence"]
    assert confidence["count"] == 2
    assert confidence["mean_predicted"] == 0.68
    assert confidence["accuracy"] == 0.5
    assert confidence["ece"] is not None

    latency = metrics["latency"]
    assert latency["count"] == 2
    assert latency["p50_ms"] == 200.0
    assert 290.0 <= latency["p95_ms"] <= 300.0

    rules = metrics["rules_observed"]
    assert rules["totals_pass_rate"] == 0.5
    assert rules["confidence_pass_rate"] == 0.5
    assert metrics["gold_stats"]["round_off_present_count"] == 1
    assert metrics["gold_stats"]["round_off_present_share"] == 0.5


def test_select_entries_is_balanced_and_deterministic():
    entries = [
        {"id": "a", "split": "test", "level": "clean"},
        {"id": "b", "split": "test", "level": "clean"},
        {"id": "c", "split": "test", "level": "scan"},
        {"id": "d", "split": "test", "level": "photo"},
        {"id": "e", "split": "train", "level": "clean"},
        {"id": "f", "split": "test", "level": "photo"},
        {"id": "g", "split": "test", "level": "scan"},
    ]
    first = select_entries(entries, split="test", limit=4)
    second = select_entries(list(reversed(entries)), split="test", limit=4)
    assert [entry["id"] for entry in first] == [entry["id"] for entry in second]
    assert len(first) == 4
    counts = {
        level: sum(1 for entry in first if entry["level"] == level)
        for level in ("clean", "scan", "photo")
    }
    assert counts == {"clean": 2, "scan": 1, "photo": 1}
    assert all(entry["split"] == "test" for entry in first)


def test_fetch_dataset_uses_injected_fetcher_and_writes_manifest(tmp_path):
    entries = [
        _entry(id="syn_0_00000", split="test", level="clean"),
        _entry(id="syn_0_00001", split="test", level="photo", file_name="images/syn_0_00001.jpg"),
        _entry(id="syn_0_00002", split="train", level="scan"),
    ]
    metadata_bytes = (
        "\n".join(json.dumps(entry) for entry in entries) + "\n"
    ).encode("utf-8")
    calls: list[str] = []

    def fake_fetch(url: str) -> bytes:
        calls.append(url)
        if url.endswith("metadata.jsonl"):
            return metadata_bytes
        return b"image-bytes-" + url.rsplit("/", 1)[-1].encode()

    selected = fetch_dataset(
        tmp_path,
        split="test",
        limit=2,
        fetch=fake_fetch,
    )
    assert len(selected) == 2
    assert (tmp_path / "synthetic" / "metadata.jsonl").exists()
    assert (tmp_path / "synthetic" / "images" / "syn_0_00000.png").exists()
    assert (tmp_path / "synthetic" / "images" / "syn_0_00001.jpg").exists()
    manifest = load_selected(tmp_path)
    assert [entry["id"] for entry in manifest] == [entry["id"] for entry in selected]

    calls.clear()
    fetch_dataset(tmp_path, split="test", limit=2, fetch=fake_fetch)
    assert calls == []


def _write_runner_fixture(tmp_path: Path) -> tuple[Path, list[dict]]:
    entry = _entry()
    data_dir = tmp_path / "data"
    image_path = data_dir / "synthetic" / entry["file_name"]
    image_path.parent.mkdir(parents=True, exist_ok=True)
    image_path.write_bytes(b"png-bytes")
    selected_path = data_dir / "selected.jsonl"
    selected_path.write_text(
        json.dumps(entry, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return data_dir, [entry]


def test_run_evaluation_with_fake_extractor_and_cache(tmp_path):
    data_dir, entries = _write_runner_fixture(tmp_path)
    calls = {"count": 0}

    def fake_extract(_path: Path):
        calls["count"] += 1
        return _candidate(), 250.0

    report = run_evaluation(
        entries,
        data_dir,
        extract_fn=fake_extract,
        cache_dir=tmp_path / "cache",
    )
    assert calls["count"] == 1
    assert report["dataset"]["sample_size"] == 1
    assert report["dataset"]["synthetic"] is True
    metrics = report["metrics"]
    assert metrics["ok_count"] == 1
    assert metrics["error_count"] == 0
    assert metrics["header_all_correct_rate"] == 1.0
    assert metrics["line_items"]["matched"] == 2
    assert metrics["rules_observed"]["totals_pass_rate"] == 1.0
    assert metrics["rules_observed"]["confidence_pass_rate"] == 1.0
    assert metrics["latency"]["p50_ms"] == 250.0
    row = report["per_invoice"][0]
    assert row["status"] == "ok"
    assert row["cached"] is False
    assert row["rules"]["totals"] == "pass"
    assert isinstance(row["gold_round_off"], float)

    cached_report = run_evaluation(
        entries,
        data_dir,
        extract_fn=fake_extract,
        cache_dir=tmp_path / "cache",
    )
    assert calls["count"] == 1
    cached_row = cached_report["per_invoice"][0]
    assert cached_row["cached"] is True
    assert cached_row["latency_ms"] is None
    assert cached_report["metrics"]["latency"]["count"] == 0

    summary = format_summary(report)
    assert "Header all-correct rate" in summary
    assert "Limitations:" in summary

    report_path = write_report(report, tmp_path / "reports" / "report.json")
    saved = json.loads(report_path.read_text(encoding="utf-8"))
    assert saved["metrics"]["ok_count"] == 1


def test_run_evaluation_records_extractor_errors(tmp_path):
    data_dir, entries = _write_runner_fixture(tmp_path)

    def failing_extract(_path: Path):
        raise RuntimeError("SIE unavailable")

    report = run_evaluation(
        entries,
        data_dir,
        extract_fn=failing_extract,
        cache_dir=None,
    )
    assert report["metrics"]["ok_count"] == 0
    assert report["metrics"]["error_count"] == 1
    row = report["per_invoice"][0]
    assert row["status"] == "error"
    assert "SIE unavailable" in row["error"]
