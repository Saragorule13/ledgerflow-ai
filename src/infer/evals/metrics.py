"""Pure scoring functions for comparing extracted invoices with gold labels."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from difflib import SequenceMatcher
from typing import Any

from infer.rules.party_matching import ABBREVIATIONS

DEFAULT_MONEY_TOLERANCE = Decimal("0.01")
DEFAULT_NAME_FUZZY_THRESHOLD = 0.85
LINE_ITEM_MATCH_THRESHOLD = 0.5

HEADER_FIELDS = (
    "invoice_number",
    "supplier_name",
    "supplier_gstin",
    "invoice_date",
    "place_of_supply",
    "reverse_charge",
    "currency",
    "subtotal",
    "tax_amount",
    "total_amount",
)
MONEY_FIELDS = ("subtotal", "tax_amount", "total_amount")
LINE_FIELDS = ("description", "quantity", "unit_price", "tax_rate", "hsn_code")


@dataclass(frozen=True)
class GoldLineItem:
    description: str | None
    quantity: Decimal | None
    unit_price: Decimal | None
    tax_rate: Decimal | None
    hsn_code: str | None


@dataclass(frozen=True)
class GoldInvoice:
    invoice_number: str | None
    invoice_date: str | None
    supplier_name: str | None
    supplier_gstin: str | None
    place_of_supply: str | None
    reverse_charge: bool | None
    currency: str | None
    subtotal: Decimal | None
    tax_amount: Decimal | None
    total_amount: Decimal | None
    round_off: Decimal
    line_items: tuple[GoldLineItem, ...]
    supply_type: str | None = None


def parse_decimal(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, Decimal):
        return value
    text = (
        str(value)
        .strip()
        .replace(",", "")
        .replace("%", "")
        .replace("₹", "")
        .replace("INR", "")
        .replace("Rs.", "")
        .strip()
    )
    if not text:
        return None
    try:
        return Decimal(text)
    except InvalidOperation:
        return None


def normalize_text(value: Any) -> str:
    if value is None:
        return ""
    return " ".join(str(value).strip().casefold().split())


def normalize_gstin(value: Any) -> str:
    if value is None:
        return ""
    return re.sub(r"\s+", "", str(value)).upper()


def normalize_currency(value: Any) -> str:
    text = normalize_text(value)
    if text in {"inr", "rs", "rs.", "₹", "rupees", "rupee"}:
        return "inr"
    return text


def normalize_date(value: Any) -> str:
    if value is None:
        return ""
    if hasattr(value, "isoformat") and not isinstance(value, str):
        return str(value.isoformat())[:10]
    text = str(value).strip()
    if not text:
        return ""
    if re.match(r"^\d{4}-\d{2}-\d{2}", text):
        return text[:10]
    match = re.match(r"^(\d{1,2})[-/](\d{1,2})[-/](\d{4})$", text)
    if match:
        day, month, year = match.groups()
        return f"{int(year):04d}-{int(month):02d}-{int(day):02d}"
    return text.casefold()


def normalize_hsn(value: Any) -> str:
    if value is None:
        return ""
    digits = re.sub(r"\D", "", str(value))
    if not digits:
        return ""
    return digits.lstrip("0") or digits


def _supply_parts(value: Any) -> tuple[str | None, str]:
    if value is None:
        return None, ""
    text = str(value).strip().casefold()
    if not text:
        return None, ""
    match = re.search(r"\((\d+)\)", text)
    code = match.group(1).strip().zfill(2) if match else None
    name = re.sub(r"\(\s*\d+\s*\)", "", text).strip()
    if code is None and re.fullmatch(r"\d{1,2}", name):
        code = name.zfill(2)
        name = ""
    return code, name


def place_of_supply_matches(expected: Any, predicted: Any) -> bool:
    expected_code, expected_name = _supply_parts(expected)
    predicted_code, predicted_name = _supply_parts(predicted)
    if not expected_code and not expected_name:
        return False
    if not predicted_code and not predicted_name:
        return False
    if expected_code and predicted_code:
        return expected_code == predicted_code
    if expected_name and predicted_name:
        return (
            expected_name == predicted_name
            or predicted_name in expected_name
            or expected_name in predicted_name
        )
    return normalize_text(expected) == normalize_text(predicted)


def _name_tokens(value: Any) -> list[str]:
    normalized = normalize_text(value)
    for short, full in ABBREVIATIONS.items():
        normalized = re.sub(rf"\b{re.escape(short)}\b", full, normalized)
    return re.findall(r"[a-z0-9]+", normalized)


def name_similarity(left: Any, right: Any) -> float:
    left_tokens = _name_tokens(left)
    right_tokens = _name_tokens(right)
    if not left_tokens or not right_tokens:
        return 0.0
    left_set = set(left_tokens)
    right_set = set(right_tokens)
    coverage = len(left_set & right_set) / len(left_set)
    sequence = SequenceMatcher(
        None,
        " ".join(left_tokens),
        " ".join(right_tokens),
    ).ratio()
    return round(0.7 * coverage + 0.3 * sequence, 3)


def _is_blank(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    return False


def _to_json(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value)
    return value


def _field(
    outcome: str,
    expected: Any,
    predicted: Any,
    *,
    similarity: float | None = None,
    abs_error: Decimal | None = None,
    false_positive: bool = False,
) -> dict:
    record: dict[str, Any] = {
        "outcome": outcome,
        "expected": _to_json(expected),
        "predicted": _to_json(predicted),
    }
    if similarity is not None:
        record["similarity"] = similarity
    if abs_error is not None:
        record["abs_error"] = float(abs_error)
    if false_positive:
        record["false_positive"] = True
    return record


def _exact_field(expected: Any, predicted: Any, comparator) -> dict:
    if _is_blank(expected):
        return _field(
            "skipped_null_gold",
            expected,
            predicted,
            false_positive=not _is_blank(predicted),
        )
    if _is_blank(predicted):
        return _field("incorrect", expected, predicted)
    correct = bool(comparator(expected, predicted))
    return _field("correct" if correct else "incorrect", expected, predicted)


def _number_field(
    expected: Any,
    predicted: Any,
    tolerance: Decimal,
) -> dict:
    if _is_blank(expected):
        return _field(
            "skipped_null_gold",
            expected,
            predicted,
            false_positive=not _is_blank(predicted),
        )
    expected_number = parse_decimal(expected)
    if expected_number is None:
        return _field("skipped_null_gold", expected, predicted)
    predicted_number = parse_decimal(predicted)
    if predicted_number is None:
        return _field("incorrect", expected, predicted)
    difference = abs(expected_number - predicted_number)
    return _field(
        "correct" if difference <= tolerance else "incorrect",
        expected,
        predicted,
        abs_error=difference,
    )


def _bool_field(expected: Any, predicted: Any) -> dict:
    if _is_blank(expected):
        return _field(
            "skipped_null_gold",
            expected,
            predicted,
            false_positive=not _is_blank(predicted),
        )
    predicted_bool = _to_bool(predicted)
    if predicted_bool is None:
        return _field("incorrect", expected, predicted)
    return _field(
        "correct" if bool(expected) is predicted_bool else "incorrect",
        expected,
        predicted,
    )


def _to_bool(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if value is None:
        return None
    text = str(value).strip().casefold()
    if text in {"true", "yes", "1", "y"}:
        return True
    if text in {"false", "no", "0", "n", ""}:
        return False
    return None


def _supplier_name_field(expected: Any, predicted: Any) -> dict:
    if _is_blank(expected):
        return _field(
            "skipped_null_gold",
            expected,
            predicted,
            false_positive=not _is_blank(predicted),
        )
    similarity = (
        name_similarity(expected, predicted)
        if not _is_blank(predicted)
        else 0.0
    )
    correct = normalize_text(expected) == normalize_text(predicted)
    return _field(
        "correct" if correct else "incorrect",
        expected,
        predicted,
        similarity=similarity,
    )


def _transaction_field(expected: Any, predicted: Any) -> dict:
    if _is_blank(expected):
        return _field(
            "skipped_null_gold",
            expected,
            predicted,
            false_positive=not _is_blank(predicted),
        )
    if _is_blank(predicted):
        return _field("incorrect", expected, predicted)
    return _field(
        "correct"
        if normalize_text(expected) == normalize_text(predicted)
        else "incorrect",
        expected,
        predicted,
    )


def _line_item_match_score(
    gold: GoldLineItem,
    predicted: dict,
    tolerance: Decimal,
) -> float:
    description = name_similarity(gold.description, predicted.get("description"))
    gold_hsn = normalize_hsn(gold.hsn_code)
    predicted_hsn = normalize_hsn(predicted.get("hsn_code"))
    hsn_equal = bool(gold_hsn) and gold_hsn == predicted_hsn
    quantity_ok = _numbers_close(
        gold.quantity,
        parse_decimal(predicted.get("quantity")),
        tolerance,
    )
    price_ok = _numbers_close(
        gold.unit_price,
        parse_decimal(predicted.get("unit_price")),
        tolerance,
    )
    rate_ok = _numbers_close(
        gold.tax_rate,
        parse_decimal(predicted.get("tax_rate")),
        tolerance,
    )
    return (
        0.4 * description
        + 0.2 * float(hsn_equal)
        + 0.15 * float(quantity_ok)
        + 0.15 * float(price_ok)
        + 0.1 * float(rate_ok)
    )


def _numbers_close(
    expected: Decimal | None,
    predicted: Decimal | None,
    tolerance: Decimal,
) -> bool:
    if expected is None or predicted is None:
        return False
    return abs(expected - predicted) <= tolerance


def _line_item_fields(
    gold: GoldLineItem,
    predicted: dict,
    tolerance: Decimal,
) -> dict:
    description_similarity = (
        name_similarity(gold.description, predicted.get("description"))
        if not _is_blank(gold.description) and not _is_blank(predicted.get("description"))
        else 0.0
    )
    return {
        "description": _exact_field(
            gold.description,
            predicted.get("description"),
            lambda left, right: normalize_text(left) == normalize_text(right),
        )
        | {"similarity": round(description_similarity, 3)},
        "quantity": _number_field(
            gold.quantity,
            predicted.get("quantity"),
            tolerance,
        ),
        "unit_price": _number_field(
            gold.unit_price,
            predicted.get("unit_price"),
            tolerance,
        ),
        "tax_rate": _number_field(
            gold.tax_rate,
            predicted.get("tax_rate"),
            tolerance,
        ),
        "hsn_code": _exact_field(
            gold.hsn_code,
            predicted.get("hsn_code"),
            lambda left, right: normalize_hsn(left) == normalize_hsn(right),
        ),
    }


def _score_line_items(
    extracted_items: Any,
    gold_items: tuple[GoldLineItem, ...],
    tolerance: Decimal,
) -> dict:
    predicted_items = [
        item for item in (extracted_items or []) if isinstance(item, dict)
    ]
    candidate_pairs: list[tuple[float, int, int]] = []
    for gold_index, gold_item in enumerate(gold_items):
        for predicted_index, predicted_item in enumerate(predicted_items):
            score = _line_item_match_score(gold_item, predicted_item, tolerance)
            candidate_pairs.append((score, gold_index, predicted_index))
    candidate_pairs.sort(key=lambda item: (-item[0], item[1], item[2]))
    used_gold: set[int] = set()
    used_predicted: set[int] = set()
    matched_pairs: list[tuple[int, int, float]] = []
    for score, gold_index, predicted_index in candidate_pairs:
        if score < LINE_ITEM_MATCH_THRESHOLD:
            break
        if gold_index in used_gold or predicted_index in used_predicted:
            continue
        used_gold.add(gold_index)
        used_predicted.add(predicted_index)
        matched_pairs.append((gold_index, predicted_index, score))

    pairs = [
        {
            "match_score": round(score, 3),
            **_line_item_fields(
                gold_items[gold_index],
                predicted_items[predicted_index],
                tolerance,
            ),
        }
        for gold_index, predicted_index, score in matched_pairs
    ]
    matched = len(matched_pairs)
    gold_count = len(gold_items)
    predicted_count = len(predicted_items)
    return {
        "gold_count": gold_count,
        "predicted_count": predicted_count,
        "matched": matched,
        "missing": gold_count - matched,
        "extra": predicted_count - matched,
        "exact_count": gold_count == predicted_count,
        "pairs": pairs,
    }


def _parse_confidence(value: Any) -> float | None:
    number = parse_decimal(value)
    if number is None:
        return None
    result = float(number)
    if result < 0 or result > 1:
        return None
    return result


def score_invoice(
    extracted: dict,
    gold: GoldInvoice,
    *,
    tolerance: Decimal = DEFAULT_MONEY_TOLERANCE,
    fuzzy_threshold: float = DEFAULT_NAME_FUZZY_THRESHOLD,
) -> dict:
    """Compare one extracted candidate dict against a gold invoice."""
    header = {
        "invoice_number": _transaction_field(
            gold.invoice_number,
            extracted.get("invoice_number"),
        ),
        "supplier_name": _supplier_name_field(
            gold.supplier_name,
            extracted.get("supplier_name"),
        ),
        "supplier_gstin": _exact_field(
            gold.supplier_gstin,
            extracted.get("supplier_gstin"),
            lambda left, right: normalize_gstin(left) == normalize_gstin(right),
        ),
        "invoice_date": _exact_field(
            gold.invoice_date,
            extracted.get("invoice_date"),
            lambda left, right: normalize_date(left) == normalize_date(right),
        ),
        "place_of_supply": _exact_field(
            gold.place_of_supply,
            extracted.get("place_of_supply"),
            place_of_supply_matches,
        ),
        "reverse_charge": _bool_field(
            gold.reverse_charge,
            extracted.get("reverse_charge"),
        ),
        "currency": _exact_field(
            gold.currency,
            extracted.get("currency"),
            lambda left, right: normalize_currency(left) == normalize_currency(right),
        ),
        "subtotal": _number_field(
            gold.subtotal,
            extracted.get("subtotal"),
            tolerance,
        ),
        "tax_amount": _number_field(
            gold.tax_amount,
            extracted.get("tax_amount"),
            tolerance,
        ),
        "total_amount": _number_field(
            gold.total_amount,
            extracted.get("total_amount"),
            tolerance,
        ),
    }
    header_all_correct = all(
        record["outcome"] == "correct"
        for record in header.values()
        if record["outcome"] != "skipped_null_gold"
    )
    return {
        "confidence": _parse_confidence(extracted.get("confidence")),
        "header": header,
        "header_all_correct": header_all_correct,
        "line_items": _score_line_items(
            extracted.get("line_items"),
            gold.line_items,
            tolerance,
        ),
    }


def _rate(numerator: int, denominator: int) -> float | None:
    if not denominator:
        return None
    return round(numerator / denominator, 4)


def _mean(values: list[float]) -> float | None:
    if not values:
        return None
    return round(sum(values) / len(values), 4)


def _percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    if lower == upper:
        return round(ordered[lower], 2)
    value = ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)
    return round(value, 2)


def _f1(matched: int, gold_total: int, predicted_total: int) -> float | None:
    if not gold_total or not predicted_total:
        return None
    precision = matched / predicted_total
    recall = matched / gold_total
    if precision + recall == 0:
        return 0.0
    return round(2 * precision * recall / (precision + recall), 4)


def aggregate(
    per_invoice: list[dict],
    *,
    fuzzy_threshold: float = DEFAULT_NAME_FUZZY_THRESHOLD,
    tolerance: Decimal = DEFAULT_MONEY_TOLERANCE,
) -> dict:
    """Aggregate per-invoice results into the report metrics block."""
    ok = [row for row in per_invoice if row.get("status") == "ok"]

    field_accuracy: dict[str, dict] = {}
    for field in HEADER_FIELDS:
        applicable = correct = skipped = false_positives = 0
        abs_errors: list[float] = []
        similarities: list[float] = []
        for row in ok:
            record = (row.get("header") or {}).get(field)
            if not isinstance(record, dict):
                continue
            outcome = record.get("outcome")
            if outcome == "skipped_null_gold":
                skipped += 1
                if record.get("false_positive"):
                    false_positives += 1
            elif outcome in {"correct", "incorrect"}:
                applicable += 1
                if outcome == "correct":
                    correct += 1
            if record.get("abs_error") is not None:
                abs_errors.append(float(record["abs_error"]))
            if record.get("similarity") is not None:
                similarities.append(float(record["similarity"]))
        stats = {
            "applicable": applicable,
            "correct": correct,
            "accuracy": _rate(correct, applicable),
            "skipped_null_gold": skipped,
            "null_gold_false_positives": false_positives,
        }
        if field in MONEY_FIELDS:
            stats["mean_abs_error"] = _mean(abs_errors)
            stats["max_abs_error"] = max(abs_errors) if abs_errors else None
        if field == "supplier_name":
            fuzzy_correct = sum(
                1 for value in similarities if value >= fuzzy_threshold
            )
            stats["fuzzy_threshold"] = fuzzy_threshold
            stats["fuzzy_correct"] = fuzzy_correct
            stats["fuzzy_accuracy"] = _rate(fuzzy_correct, len(similarities))
            stats["mean_similarity"] = _mean(similarities)
        field_accuracy[field] = stats

    gold_total = predicted_total = matched = missing = extra = 0
    exact_count_matches = 0
    line_field_counts = {
        field: {"applicable": 0, "correct": 0} for field in LINE_FIELDS
    }
    description_similarities: list[float] = []
    for row in ok:
        line_items = row.get("line_items") or {}
        gold_total += int(line_items.get("gold_count") or 0)
        predicted_total += int(line_items.get("predicted_count") or 0)
        matched += int(line_items.get("matched") or 0)
        missing += int(line_items.get("missing") or 0)
        extra += int(line_items.get("extra") or 0)
        if line_items.get("exact_count"):
            exact_count_matches += 1
        for pair in line_items.get("pairs") or []:
            for field in LINE_FIELDS:
                record = pair.get(field)
                if not isinstance(record, dict):
                    continue
                outcome = record.get("outcome")
                if outcome == "skipped_null_gold":
                    continue
                line_field_counts[field]["applicable"] += 1
                if outcome == "correct":
                    line_field_counts[field]["correct"] += 1
                if field == "description" and record.get("similarity") is not None:
                    description_similarities.append(float(record["similarity"]))
    description_fuzzy_correct = sum(
        1
        for value in description_similarities
        if value >= fuzzy_threshold
    )
    line_items_stats = {
        "gold_total": gold_total,
        "predicted_total": predicted_total,
        "matched": matched,
        "missing": missing,
        "extra": extra,
        "precision": _rate(matched, predicted_total),
        "recall": _rate(matched, gold_total),
        "f1": _f1(matched, gold_total, predicted_total),
        "exact_count_rate": _rate(exact_count_matches, len(ok)),
        "field_accuracy": {
            field: {
                "applicable": counts["applicable"],
                "correct": counts["correct"],
                "accuracy": _rate(counts["correct"], counts["applicable"]),
            }
            for field, counts in line_field_counts.items()
        },
        "description_fuzzy": {
            "threshold": fuzzy_threshold,
            "applicable": len(description_similarities),
            "correct": description_fuzzy_correct,
            "accuracy": _rate(
                description_fuzzy_correct,
                len(description_similarities),
            ),
            "mean_similarity": _mean(description_similarities),
        },
    }

    calibrated_rows = [
        row
        for row in ok
        if isinstance(row.get("confidence"), (int, float))
    ]
    header_accuracy = _rate(
        sum(1 for row in ok if row.get("header_all_correct")),
        len(ok),
    )
    bins: list[dict] = []
    ece: float | None = None
    mean_predicted_confidence: float | None = None
    if calibrated_rows:
        for index in range(10):
            items = [
                row
                for row in calibrated_rows
                if min(
                    9,
                    max(0, int(float(row["confidence"]) * 10)),
                )
                == index
            ]
            if not items:
                continue
            mean_confidence = sum(
                float(row["confidence"]) for row in items
            ) / len(items)
            mean_accuracy = sum(
                1 for row in items if row.get("header_all_correct")
            ) / len(items)
            bins.append(
                {
                    "range": f"{index / 10:.1f}-{(index + 1) / 10:.1f}",
                    "count": len(items),
                    "mean_confidence": round(mean_confidence, 4),
                    "accuracy": round(mean_accuracy, 4),
                }
            )
        ece = round(
            sum(
                (bucket["count"] / len(calibrated_rows))
                * abs(bucket["accuracy"] - bucket["mean_confidence"])
                for bucket in bins
            ),
            4,
        )
        mean_predicted_confidence = round(
            sum(float(row["confidence"]) for row in calibrated_rows)
            / len(calibrated_rows),
            4,
        )
    confidence_stats = {
        "count": len(calibrated_rows),
        "mean_predicted": mean_predicted_confidence,
        "ece": ece,
        "accuracy": header_accuracy,
        "bins": bins,
    }

    latencies = [
        float(row["latency_ms"])
        for row in ok
        if isinstance(row.get("latency_ms"), (int, float))
    ]
    latency_stats = {
        "count": len(latencies),
        "p50_ms": _percentile(latencies, 0.5),
        "p95_ms": _percentile(latencies, 0.95),
        "mean_ms": _mean(latencies),
    }

    rules_observed: dict[str, Any] = {}
    for rule_name in ("totals", "confidence"):
        statuses = [
            (row.get("rules") or {}).get(rule_name)
            for row in ok
            if isinstance((row.get("rules") or {}).get(rule_name), str)
        ]
        rules_observed[f"{rule_name}_evaluated"] = len(statuses)
        rules_observed[f"{rule_name}_pass_rate"] = _rate(
            sum(1 for status in statuses if status == "pass"),
            len(statuses),
        )
    rules_observed["validation_errors"] = sum(
        1
        for row in ok
        if (row.get("rules") or {}).get("validation_error")
    )

    round_off_values = [
        abs(float(row["gold_round_off"]))
        for row in ok
        if isinstance(row.get("gold_round_off"), (int, float))
    ]
    round_off_present = sum(
        1
        for value in round_off_values
        if value > float(tolerance)
    )

    return {
        "invoice_count": len(per_invoice),
        "ok_count": len(ok),
        "error_count": len(per_invoice) - len(ok),
        "header_all_correct_rate": header_accuracy,
        "field_accuracy": field_accuracy,
        "line_items": line_items_stats,
        "confidence": confidence_stats,
        "latency": latency_stats,
        "rules_observed": rules_observed,
        "gold_stats": {
            "round_off_present_count": round_off_present,
            "round_off_present_share": _rate(
                round_off_present,
                len(round_off_values),
            ),
            "round_off_mean_abs": _mean(round_off_values),
        },
    }
