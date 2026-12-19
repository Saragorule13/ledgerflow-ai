# Evaluation harness

This directory holds the dataset evaluation harness for invoice extraction when
real invoices are unavailable. It uses the synthetic Indian GST invoice dataset
[`Divya52/indian-gst-invoices`](https://huggingface.co/datasets/Divya52/indian-gst-invoices)
(CC BY 4.0).

## Run it

From the repository root:

```powershell
$env:PYTHONPATH = "src"
.\.venv\Scripts\python.exe scripts\eval_dataset.py fetch --split test --limit 20
.\.venv\Scripts\python.exe scripts\eval_dataset.py eval --report evals\report.json
```

- `fetch` downloads `synthetic/metadata.jsonl` and a balanced sample of images
  (clean / scan / photo) into `data/eval/indian-gst/` (gitignored), and writes
  `selected.jsonl`. Adjust with `--levels`, `--limit`, or `--split`.
- `eval` runs the real SIE extraction adapter (`extract_invoice_with_sie`) on
  the selected images, caches responses by content hash under
  `data/eval/indian-gst/cache/`, scores each candidate against the dataset
  label, and writes `evals/report.json` plus a printed summary.
- `--no-cache` forces fresh SIE calls.

## What is scored

- Header fields: `invoice_number`, `supplier_name` (exact + fuzzy similarity),
  `supplier_gstin`, `invoice_date`, `place_of_supply`, `reverse_charge`,
  `currency`, `subtotal`, `tax_amount`, `total_amount`.
- Line items: greedy matching by description similarity, HSN, quantity, price,
  and tax rate; micro precision/recall/F1; per-field accuracy; HSN exact match.
- Confidence calibration (ECE), latency percentiles, SIE error rate, and the
  observed pass rate of the totals and confidence rules.

Gold `null` fields (not printed on the invoice) are skipped from accuracy and
tracked as skipped/absent; a prediction on a gold-null field is reported as a
false positive.

## Limitations

- The dataset is synthetic (25 products, 4 layouts, fixed test split). Metrics
  are directional, not production accuracy.
- Buyer name/GSTIN, supplier state code, supply type, and the CGST/SGST/IGST
  split are not in `InvoiceCandidate` and are not scored.
- HSN top-3 accuracy is not computed because extraction returns only one HSN
  code per line item.
- Dataset invoices include a printed `round_off` in `grand_total`, but
  LedgerFlow's totals rule has no round-off field, so strict reconciliation can
  hold otherwise-correct invoices. `gold_stats` reports how often that applies.
