# LedgerFlow

**Workflow:** A small trader receives invoices and payment updates through WhatsApp-style messages; the agent extracts the details, checks them, and sends uncertain cases to a human approval queue.

**Input:** Invoice photos, PDF invoices, voice notes, and UPI/bank CSV files.

**Action:** The agent creates a structured invoice or payment candidate, matches parties and invoices, applies GST/ITC checks, waits for approval, and records approved or rejected decisions in the ledger.

**Proof:** Each decision has structured JSON, confidence and rule reasons, an approval/rejection event, and an audit trace. The system is tested with repeatable fixtures and API checks.

## Architecture
<img width="773" height="417" alt="image" src="https://github.com/user-attachments/assets/e3b5c931-0e0d-4095-bf8b-9800a9554647" />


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
- SIE Doc Field Extraction for image and rendered PDF invoices
- HSN catalog matching and SIE reranking
- Party matching with ambiguity handling
- GSTIN, mock GSTR-2B, blocked-category and duplicate-invoice checks
- UPI/bank CSV parsing and payment-to-invoice matching
- Partial-payment reminder drafts with approval endpoints
- Unified invoice and reminder queue at `/approvals/pending`
- WhatsApp webhook verification, signature validation and message deduplication
- WhatsApp media URL/bytes download helper and invoice/voice routing
- WhatsApp approval message payloads and Approve/Reject reply parsing
- Voice-note normalization with ffmpeg support
- English, Hinglish and Hindi reply drafts
- Outgoing-message guardrails and PII redaction helpers
- Persistent LangGraph approval workflow with PostgreSQL checkpoints
- Extracted invoice candidates enter the persistent graph before approval
- Payment reminders use the same persistent graph and thread-based approval
- 60 repeatable automated tests

## Run locally

Start PostgreSQL, then apply the migrations:

```powershell
Get-Content db/migrations/001_initial.sql |
  docker exec -i infer-postgres psql -U infer -d infer

Get-Content db/migrations/002_approval_runs.sql |
  docker exec -i infer-postgres psql -U infer -d infer

Get-Content db/migrations/003_payments_and_reminders.sql |
  docker exec -i infer-postgres psql -U infer -d infer
```

If `psql` is not installed locally, apply the third migration through the project environment:

```powershell
$env:PYTHONPATH = "src"
.\.venv\Scripts\python.exe scripts\apply_migration.py
```

Create `.env` from `.env.example` and add your SIE key:

```env
DATABASE_URL=postgresql://infer:infer_dev@localhost:5432/infer
SIE_API_KEY=your_sie_key_here
WHATSAPP_VERIFY_TOKEN=dev-verify-token
# WHATSAPP_APP_SECRET=your_meta_app_secret
```

Never commit `.env` or paste the API key into source files.

### SIE models

All SIE calls go through `src/infer/adapters/sie_client.py`, which uses one shared client and explicit timeouts, and turns SDK errors into errors the API handles. Extraction is required. Every other capability is optional: if SIE is slow or unavailable it is skipped and the rule falls back to its local logic.

| Capability | Model | Used for |
|---|---|---|
| Doc field extraction | `Qwen/Qwen3.8-27B-FP8` | Invoice header and line items from the page image |
| Doc to Markdown / OCR | `docling`, `docling:ocr` | Text of every PDF page; `ocr_evidence` rule checks the invoice number, total, and GSTIN appear in it |
| Search | `BAAI/bge-m3` | HSN candidates from the starter catalogue; vendor and payer suggestions |
| Rerank | `Qwen/Qwen3-Reranker-0.6B` | Ordering HSN candidates |
| Named entities | `fastino/gliner2-large-v1` | Invoice references in bank/UPI narrations |
| Classify | `knowledgator/gliclass-instruct-large-v1.0` | Possible blocked ITC (section 17(5)) line items, held for review |
| Guardrails | `Qwen/Qwen3Guard-Gen-4B` | Generated replies and voice transcripts |
| Redact (PII) | `superlinked/pii-redact` | Override reasons before they enter the audit trail |
| Translation | `google/madlad400-3b-mt` | Reminders for parties in other Indian languages; rejected if a number changes |
| Speech to text | `openai/whisper-large-v3-turbo` | Voice notes, including Hindi and Hinglish |
| Chat | `Qwen/Qwen3.8-27B-FP8` | Reply phrasing; rejected if it adds a number not in the facts |

Semantic or entity matches never auto-match a vendor or payment; they produce `needs_clarification`. Override any model with `SIE_MODEL_<CAPABILITY>`, or turn optional features off with `SIE_ENRICHMENTS=false`. SIE scales idle models to zero, so warm them before a demo:

```powershell
.\.venv\Scripts\python.exe scripts\warm_sie_models.py
```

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

PDF uploads are rendered to an image and extracted through SIE. The first page is used for this prototype.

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

### Submit a UPI/bank CSV

The payment path parses transactions, matches them to open invoices and creates an approval-required reminder for partial payments:

```powershell
$payments = curl.exe -s -X POST `
  -F "file=@tests\fixtures\demo_payments.csv;type=text/csv" `
  http://127.0.0.1:8000/inputs/payments/submit |
  ConvertFrom-Json

$payments | ConvertTo-Json -Depth 10
```

The demo CSV produces a partial match for `DEMO-001` with an `INR 680.00` balance. Approve the generated reminder:

```powershell
$reminderId = $payments.payments[0].reminder_id

Invoke-RestMethod -Method Post `
  -Uri "http://127.0.0.1:8000/reminders/$reminderId/approve" |
  ConvertTo-Json -Depth 10
```

View all pending invoice and reminder approvals in one queue:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/approvals/pending |
  ConvertTo-Json -Depth 10
```

No WhatsApp message is sent automatically. Approval only changes the reminder state; WhatsApp delivery is the next integration phase.

### Test the WhatsApp webhook locally

Verify the callback challenge:

```powershell
Invoke-WebRequest `
  "http://127.0.0.1:8000/webhook/whatsapp?hub.mode=subscribe&hub.verify_token=dev-verify-token&hub.challenge=demo-challenge" |
  Select-Object -ExpandProperty Content
```

Post a Meta-style image event:

```powershell
$payload = @{
  entry = @(@{
    changes = @(@{
      value = @{
        messages = @(@{
          from = "919999999999"
          id = "wamid.demo-001"
          type = "image"
          image = @{ id = "media-001" }
        })
      }
    })
  })
} | ConvertTo-Json -Depth 10

Invoke-RestMethod `
  -Method Post `
  -Uri "http://127.0.0.1:8000/webhook/whatsapp" `
  -ContentType "application/json" `
  -Body $payload |
  ConvertTo-Json -Depth 10
```

The first event is accepted and repeated submissions with the same message ID are marked as duplicates. The normalized message is placed in the local dev inbox and routed to the invoice pipeline for image/document messages or the voice pipeline for audio messages:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/dev/whatsapp/inbox |
  ConvertTo-Json -Depth 10
```

When `WHATSAPP_ACCESS_TOKEN` is configured, `download_meta_media` retrieves the media URL and bytes using the Meta Graph API. Set `WHATSAPP_AUTO_PROCESS=true` to process inbound image/document messages in the background. Set `WHATSAPP_SEND_ENABLED=true` together with `WHATSAPP_PHONE_NUMBER_ID` to send an interactive approval card back to the sender after extraction. Sending is disabled by default for local safety.

Required production settings:

```text
WHATSAPP_VERIFY_TOKEN=your_webhook_verify_token
WHATSAPP_APP_SECRET=your_meta_app_secret
WHATSAPP_ACCESS_TOKEN=your_meta_access_token
WHATSAPP_PHONE_NUMBER_ID=your_test_phone_number_id
WHATSAPP_AUTO_PROCESS=true
WHATSAPP_SEND_ENABLED=true
```

The webhook returns quickly and schedules media download, invoice extraction, and the optional approval-card send as a background task. Processing status is visible in `/dev/whatsapp/inbox` during local development.

For a local end-to-end mock, process a queued image using a local media path:

```powershell
$messageId = "wamid.demo-001"

$process = @{
  message_id = $messageId
  storage_path = (Resolve-Path "output\pdf\fake_invoice_demo.png").Path
  filename = "fake_invoice_demo.png"
  mime_type = "image/png"
} | ConvertTo-Json

Invoke-RestMethod `
  -Method Post `
  -Uri "http://127.0.0.1:8000/dev/whatsapp/process" `
  -ContentType "application/json" `
  -Body $process |
  ConvertTo-Json -Depth 10
```

This uses the same invoice submission and approval pipeline as a direct upload. Voice messages are currently held until the speech-to-text phase is implemented.

Approval replies can be simulated locally with the same button ID format used by WhatsApp:

```powershell
$reply = @{
  entry = @(@{
    changes = @(@{
      value = @{
        messages = @(@{
          interactive = @{
            button_reply = @{ id = "approve:reminder-1" }
          }
        })
      }
    })
  })
} | ConvertTo-Json -Depth 10

Invoke-RestMethod `
  -Method Post `
  -Uri "http://127.0.0.1:8000/dev/whatsapp/approval-reply" `
  -ContentType "application/json" `
  -Body $reply |
  ConvertTo-Json -Depth 10
```

The live sender helper is ready for a configured Meta access token and phone-number ID; local development does not send external messages. Voice notes are normalized to WAV and transcribed through SIE's `nvidia/parakeet-tdt-0.6b-v3` extractor.

## Verification

Run the complete local test suite:

```powershell
$env:PYTHONPATH = "src"
.\.venv\Scripts\python.exe -m pytest -q
```

The suite covers upload validation, PDF rendering, extraction schemas, invoice rules, GST/ITC checks, HSN matching, party matching, payment parsing, payment matching, reminders and the unified approval queue.

Invoice approval runs use a PostgreSQL-backed LangGraph checkpointer. The graph pauses at the approval interrupt and resumes with the same `run_id` when `/approve` or `/reject` is called, so the state survives an API restart.

## Project structure

```text
src/infer/              Application code
db/migrations/          Database schema migrations
evals/fixtures/         Evaluation inputs and expected outputs
tests/                  Automated tests
```

## Next step

Connect the unified approval queue to WhatsApp or a small approval page. The core invoice and payment pipeline is complete locally; the next work is messaging, voice-note input and production hardening.
