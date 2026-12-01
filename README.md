# LedgerFlow

**Workflow:** A small trader receives invoices and payment updates through WhatsApp-style messages; the agent extracts the details, checks them, and sends uncertain cases to a human approval queue.

**Input:** Invoice photos, PDF invoices, voice notes, and UPI/bank CSV files.

**Action:** The agent creates a structured invoice or payment candidate, matches parties and invoices, applies GST/ITC checks, waits for approval, and records approved or rejected decisions in the ledger.

**Proof:** Each decision has structured JSON, confidence and rule reasons, an approval/rejection event, and an audit trace. The system is tested with repeatable fixtures and API checks.

## Current status

The local foundation is working:

- PostgreSQL with pgvector
- FastAPI health endpoint
- Seed data for sample parties
- Durable pending approval storage
- Approve and reject API actions
- Pending approval queue endpoint
- Audit events for posted and rejected invoices
- Photo and PDF upload validation with a 10 MB limit
- Typed invoice schemas with Pydantic
- Fake invoice extraction for repeatable tests
- SIE Doc Field Extraction for PNG/JPG invoices

## Run locally

Start PostgreSQL, then apply the migrations:

```powershell
Get-Content db/migrations/001_initial.sql |
  docker exec -i infer-postgres psql -U infer -d infer

Get-Content db/migrations/002_approval_runs.sql |
  docker exec -i infer-postgres psql -U infer -d infer
```

Create `.env` from `.env.example` and add your SIE key:

```env
DATABASE_URL=postgresql://infer:infer_dev@localhost:5432/infer
SIE_API_KEY=your_sie_key_here
```

Never commit `.env` or paste the API key into source files. The current SIE document model is `Qwen/Qwen3.8-27B-FP8`.

Start the API:

```powershell
$env:PYTHONPATH = "src"
.\.venv\Scripts\python.exe -m uvicorn infer.api:app --reload --reload-dir src
```

Check health:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
```

## Current demo flow

### Submit a PNG/JPG invoice through SIE

Image invoices use SIE Doc Field Extraction and enter the approval queue:

```powershell
$submitted = curl.exe -s -X POST `
  -F "file=@output\pdf\fake_invoice_demo.png;type=image/png" `
  http://127.0.0.1:8000/inputs/invoice/submit

$submitted
```

The response contains a typed candidate and a `run_id`. The candidate has `source: "sie"`.

PDF uploads are currently accepted and stored, but use the fake extractor until PDF-to-image conversion is added.

Create a fake invoice candidate:

```powershell
$run = Invoke-RestMethod -Method Post `
  -Uri http://127.0.0.1:8000/runs/fake-invoice
```

List pending approvals:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/runs/pending |
  ConvertTo-Json -Depth 10
```

Approve it:

```powershell
Invoke-RestMethod -Method Post `
  -Uri "http://127.0.0.1:8000/runs/$($run.run_id)/approve" |
  ConvertTo-Json -Depth 10
```

Or reject it:

```powershell
Invoke-RestMethod -Method Post `
  -Uri "http://127.0.0.1:8000/runs/$($run.run_id)/reject" |
  ConvertTo-Json -Depth 10
```

## Project structure

```text
src/infer/              Application code
db/migrations/          Database schema migrations
evals/fixtures/         Evaluation inputs and expected outputs
tests/                  Automated tests
```

## Next step

Add line-item extraction and confidence handling, then add PDF-to-image conversion so PDFs can use the SIE extractor too.
