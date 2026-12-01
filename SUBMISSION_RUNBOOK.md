# LedgerFlow Submission Runbook

## Submission framing

**Workflow:** A small trader receives invoices through WhatsApp-style inputs; the agent extracts details, checks them, and routes uncertain cases to a human.

**Input:** Invoice photos and PDF invoices are working in the current demo. Voice notes and UPI/bank CSV files are planned.

**Action:** The agent validates uploads, extracts invoice fields with SIE, checks line items and totals, waits for approval, and records the ledger decision.

**Proof:** The demo shows structured JSON, SIE output, rule results, approval status, a ledger row, and an audit event.

## What was built

- FastAPI API with health and invoice endpoints.
- PostgreSQL with pgvector and migrations.
- Durable pending, approve, and reject workflow.
- Pydantic schemas for inputs, invoices, line items, and decisions.
- JPG, JPEG, PNG, and PDF upload validation with a 10 MB limit.
- PyMuPDF PDF-to-PNG rendering.
- SIE Doc Field Extraction using `Qwen/Qwen3.8-27B-FP8`.
- Arithmetic validation for subtotal, tax, and total.
- Confidence validation with a default threshold of `0.85`.
- Fake extractor for deterministic tests and fallback behavior.

## Local setup

Create `.env` from `.env.example` and add the SIE key:

```env
DATABASE_URL=postgresql://infer:infer_dev@localhost:5432/infer
SIE_API_KEY=your_sie_key_here
```

Never commit `.env` or paste the API key into source files.

Start PostgreSQL and apply migrations:

```powershell
docker start infer-postgres
Get-Content db/migrations/001_initial.sql | docker exec -i infer-postgres psql -U infer -d infer
Get-Content db/migrations/002_approval_runs.sql | docker exec -i infer-postgres psql -U infer -d infer
```

Start the API:

```powershell
$env:PYTHONPATH = "src"
.\.venv\Scripts\python.exe -m uvicorn infer.api:app --host 127.0.0.1 --port 8000
```

Check health:

```powershell
curl.exe --max-time 5 http://127.0.0.1:8000/health
```

Expected:

```json
{"status":"ok","database":"ok"}
```

## Main PDF demo

Submit the synthetic invoice:

```powershell
$submitted = curl.exe -s -X POST -F "file=@output\pdf\fake_invoice_demo.pdf;type=application/pdf" http://127.0.0.1:8000/inputs/invoice/submit | ConvertFrom-Json
$submitted | ConvertTo-Json -Depth 10
```

Expected evidence:

```json
{
  "status": "needs_approval",
  "candidate": {
    "source": "sie",
    "invoice_number": "DEMO-001",
    "total_amount": "1180.00"
  },
  "rule_result": {"status": "pass"}
}
```

Show the pending queue:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/runs/pending | ConvertTo-Json -Depth 10
```

Approve the run:

```powershell
$runId = $submitted.run_id
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/runs/$runId/approve" | ConvertTo-Json -Depth 10
```

Expected:

```json
{"status":"posted"}
```

Prove the ledger and audit event:

```powershell
docker exec -i infer-postgres psql -U infer -d infer -c "SELECT invoice_number, total_amount, status FROM invoices ORDER BY id DESC LIMIT 3;"
docker exec -i infer-postgres psql -U infer -d infer -c "SELECT run_id, event_type, created_at FROM audit_events ORDER BY id DESC LIMIT 5;"
```

Show `posted` and `invoice_posted` in the results.

## Image and rejection demos

For an image invoice, submit:

```powershell
curl.exe -X POST -F "file=@output\pdf\fake_invoice_demo.png;type=image/png" http://127.0.0.1:8000/inputs/invoice/submit
```

The response should show `"source": "sie"`.

For rejection:

```powershell
$run = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/runs/fake-invoice
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/runs/$($run.run_id)/reject" | ConvertTo-Json -Depth 10
```

## Verification

```powershell
$env:PYTHONPATH = "src"
.\.venv\Scripts\python.exe -m compileall src\infer
.\.venv\Scripts\python.exe -m pytest tests -q
```

The tests cover upload validation, fake extraction, PDF rendering, invoice arithmetic, and confidence rules.

## Demo narration

1. “The trader uploads an invoice as a PDF or image.”
2. “SIE extracts the invoice fields and line items into typed JSON.”
3. “Python independently checks arithmetic and confidence.”
4. “The system pauses before posting because money decisions require approval.”
5. “The operator approves or rejects the candidate.”
6. “The ledger row and audit event prove what happened.”

## Current limitations

- WhatsApp is simulated through the API upload boundary.
- Voice notes and UPI/bank CSV files are not implemented yet.
- Only the first PDF page is sent to SIE.
- SIE confidence is model-reported and not yet calibrated.
- HSN matching, GSTIN checks, mock GSTR-2B checks, blocked-category rules, Langfuse, and the approval UI remain.

## Security checklist

- [ ] `.env` is not committed.
- [ ] The SIE API key is not in source code or screenshots.
- [ ] Demo data is synthetic.
- [ ] `data/` is ignored by Git.
- [ ] The SIE key has a limited spending cap.
- [ ] The recorded demo does not expose secrets.

## Suggested submission commit

```text
feat: build SIE-backed invoice approval workflow
```
