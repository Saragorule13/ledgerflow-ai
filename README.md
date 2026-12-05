# LedgerFlow

**A WhatsApp finance agent for Indian small businesses, built on 11 Superlinked Intelligence Engine (SIE) models.** Vendors send invoices, voice notes, and payment statements the way they already do: on WhatsApp. LedgerFlow reads them, checks GST and totals, matches payments, drafts reminders, and asks a human before anything touches the ledger.

> Superlinked has permission to republish this project as an example.

Licensed under the [MIT License](LICENSE).

---

## Why this agent

Ramesh runs a stationery wholesale shop in Pune. Every day his suppliers send bills as WhatsApp photos and PDFs, and his customers pay by UPI with narrations like *"part payment bill 1042"*. In the evening, he or a part-time munim types each bill into Tally, checks the GSTIN, works out which payment belongs to which invoice, and decides who to chase. A typo in a total or a missed duplicate costs real money, and a forgotten follow-up keeps cash stuck for months.

Ramesh is not unusual:

- **10 crore+** MSMEs are registered in India ([Ministry of MSME, Oct 2026](https://cfo.economictimes.indiatimes.com/news/strategy-operations/msme-registrations-cross-10-crore-in-india-nearly-38-women-led-enterprises/136177358)), and **1.7 crore** businesses are registered for GST ([PIB, Sep 2026](https://static.pib.gov.in/WriteReadData/specificdocs/documents/2026/oct/doc_10142_20261009_21430401.pdf)).
- An estimated **₹8.1 lakh crore** owed to MSMEs is stuck in delayed payments ([Economic Survey 2025-26](https://economictimes.indiatimes.com/small-biz/sme-sector/rs-8-1-lakh-crore-stuck-in-delayed-msme-payments-eco-survey-2026/articleshow/127765852.cms)).
- Finance teams at smaller firms spend **30–40% of their time** on reconciliation and matching transactions ([Bain, via Moneycontrol](https://www.moneycontrol.com/news/business/india-s-msmes-face-rs-60-lakh-crore-credit-gap-smaller-firms-worst-hit-bain-14027909.html)).
- India is WhatsApp's largest market, with **500 million+** users ([Ozonetel, 2026](https://ozonetel.com/whatsapp-business-api/)), so invoices already arrive there.

The need is not another accounting app. It is an agent that works inside WhatsApp, handles the routine cases, and **knows when to stop and ask**.

## The agent in four questions

| | |
|---|---|
| **Workflow** — whose job is this, and how is it done today? | The owner or a part-time accountant of a small trading business. Today they retype bills from WhatsApp into Tally or Excel, check GSTINs by hand, match UPI credits to invoices by eye, and send payment reminders from memory. |
| **Input** — what comes in, and in what form? | Invoice **photos** and **PDFs**, **voice notes** in English, Hindi, or Hinglish, **UPI/bank CSV** statements, and free-text **WhatsApp messages** such as *"Iska payment pending hai kya?"* |
| **Action** — what does the agent produce or change? | A typed invoice record with line items, ten validation checks (including the vendor match), and an approval task. On approval it **posts to the ledger**. For payments it **matches** them to invoices, flags partial payments and overpayments, and **drafts reminders** in the party's language. It replies to the vendor on WhatsApp. |
| **Proof** — how do you show it got it right? | Every number is checked against something independent: line items must add up to the total, and the invoice number, total, and GSTIN must appear in the **OCR text of the document**. Each rule records a pass or hold with a reason. Nothing is posted without an explicit human approval. Every approval, rejection, override, and reminder decision is written to an **audit trail**. AI-written replies are rejected if they contain a number that is not in the verified facts. 109 automated tests cover the rules and the SIE adapters. |

## How SIE is used

LedgerFlow uses one SIE API key for every model, from document understanding to safety. Each model has one job, and the agent never trusts a model's output on its own: rules, cross-checks, and a human approval sit between every model and the ledger.

| SIE capability | Model | What it does in LedgerFlow | How the output is checked |
|---|---|---|---|
| **Doc field extraction** + **Structured output** | `Qwen/Qwen3.8-27B-FP8` | Reads the invoice image into strict-schema JSON: supplier, GSTIN, number, date, totals, line items | Pydantic schema, arithmetic check, OCR evidence check |
| **Doc to Markdown / OCR** | `docling`, `docling:ocr` | Reads every page of a PDF or photo; feeds multi-page text to extraction | Its text is the independent evidence for the `ocr_evidence` rule |
| **Search** | `BAAI/bge-m3` | Finds HSN/SAC codes by meaning; suggests vendors and payers despite spelling differences | Suggestions only become *needs clarification*, never an automatic match |
| **Rerank** | `Qwen/Qwen3-Reranker-0.6B` | Orders HSN candidates for each line item | Extracted HSN must agree with the top match, or the invoice is held |
| **Named entities** | `fastino/gliner2-large-v1` | Pulls invoice references out of UPI narrations (*"against bill 7781"*) | Exact invoice numbers match; partial ones ask for confirmation |
| **Classify** | `knowledgator/gliclass-instruct-large-v1.0` | Flags line items that may be blocked input tax credit under section 17(5) | Flags hold the invoice for review; they never decide on credit |
| **Speech to text** | `openai/whisper-large-v3-turbo` | Transcribes voice notes, including Hindi and Hinglish | Transcript is screened by the guardrail before any model sees it |
| **Chat** | `Qwen/Qwen3.8-27B-FP8` | Phrases WhatsApp replies in English, Hindi, or Hinglish | Rejected if it contains a number not in the facts; a fixed reply is sent instead |
| **Guardrails** | `Qwen/Qwen3Guard-Gen-4B` | Checks generated replies and inbound voice transcripts | Unsafe text is blocked |
| **Redact (PII)** | `superlinked/pii-redact` | Removes names, phone and account numbers from override reasons before they enter the audit trail | Local regex runs as well, so an outage never stores raw PII |
| **Translation** | `google/madlad400-3b-mt` | Writes payment reminders in Gujarati, Tamil, Bengali, and other Indian languages | Rejected if any amount changes; English is sent instead |

**Built to survive the real world.** All SIE calls go through [`sie_client.py`](src/infer/adapters/sie_client.py): one shared client, explicit timeouts, and SDK errors converted into errors the API handles. Extraction is the only required model. Every other capability is optional: if SIE is slow or unavailable, that step is skipped and the rule falls back to local logic, so a cold model can never block an invoice. Any model can be swapped with `SIE_MODEL_<CAPABILITY>`.

## Architecture

<img width="773" height="417" alt="LedgerFlow architecture" src="https://github.com/user-attachments/assets/e3b5c931-0e0d-4095-bf8b-9800a9554647" />

```text
WhatsApp / simulator / dashboard upload
  → FastAPI adapters (upload checks, PDF render, ffmpeg for audio)
  → SIE: OCR (Docling) + extraction (Qwen3.8 27B, strict JSON) | speech (Whisper)
  → Pydantic validation
  → rules: totals · OCR evidence · confidence · HSN (bge-m3 search + Qwen rerank)
           · GSTIN · GSTR-2B · blocked ITC (GLiClass) · duplicates · vendor match
  → LangGraph approval workflow (PostgreSQL checkpoints; pauses for a human)
  → PostgreSQL: approval runs, ledger, payments, reminders, audit events
  → dashboard + WhatsApp reply (Qwen phrasing → number check → Qwen3Guard)

Payment CSV → parse → match (regex + GLiNER2 references + bge-m3 payer similarity)
  → partial / overpaid / unmatched → reminder draft (template or MADLAD) → approval
```

### Tech stack

| Layer | Technology |
|---|---|
| AI models | Superlinked Intelligence Engine, `sie-sdk` (11 models above) |
| API | Python 3.14, FastAPI, Pydantic v2 |
| Workflow | LangGraph with a PostgreSQL checkpointer for durable approval pauses |
| Data | PostgreSQL with pgvector; SQL migrations in `db/migrations` |
| Documents and audio | PyMuPDF (PDF rendering), ffmpeg (voice notes) |
| Messaging | Meta WhatsApp Cloud API and Twilio WhatsApp webhooks, with signature checks |
| Frontend | Next.js 15, React 19, TypeScript; no UI libraries |
| Testing | pytest (109 tests, fake SIE clients, no network), TypeScript checks, Next.js production build |

## Demo

The demo runs inside the **LedgerFlow WhatsApp Simulator** in the dashboard, which uses the real backend:

1. Upload an invoice PDF. Watch the stages: reading, extracting, running checks.
2. See the extracted invoice card, the checks that passed, and an approval request.
3. Approve from the chat. The invoice is posted to the ledger and the audit trail.
4. Send a part-payment CSV, or use **Simulate UPI payment**. LedgerFlow shows the remaining balance.
5. Ask *"Iska payment pending hai kya?"*. The answer comes in Hinglish, built from database rows.
6. Approve the reminder. Open the Audit Trail to see every decision with its reason.

Held invoices show exactly which rule failed. They can be rejected, or overridden with a reason that is redacted and recorded.

## Run locally

**1. Database.** Start PostgreSQL with pgvector, then apply every migration in order:

```powershell
Get-ChildItem db/migrations/*.sql | Sort-Object Name | ForEach-Object {
  Get-Content $_.FullName | docker exec -i infer-postgres psql -U infer -d infer
}
$env:PYTHONPATH = "src"; .\.venv\Scripts\python.exe -m infer.seed
```

**2. Configuration.** Copy `.env.example` to `.env` and set `SIE_API_KEY`. Never commit `.env`.

**3. Warm the SIE models.** SIE scales idle models to zero, so start them before a demo:

```powershell
.\.venv\Scripts\python.exe scripts\warm_sie_models.py
```

**4. Backend.**

```powershell
$env:PYTHONPATH = "src"
.\.venv\Scripts\python.exe -m uvicorn infer.api:app --reload --reload-dir src
```

**5. Frontend.** Open http://localhost:3000.

```powershell
cd frontend; npm install; npm run dev
```

**6. Demo files.** Create a fresh invoice (₹11,800) and a matching ₹5,000 part payment. Each run uses a new invoice number, so the duplicate check doesn't hold rehearsals:

```powershell
.\.venv\Scripts\python.exe scripts\create_demo_scenario.py
```

## Verification

```powershell
$env:PYTHONPATH = "src"; .\.venv\Scripts\python.exe -m pytest -q   # backend: 109 tests
cd frontend; npm run lint; npm run build                            # types and production build
```

The tests replace SIE with fake clients, so they run offline. They cover upload checks, extraction parsing, every validation rule, OCR evidence, HSN search and rerank, vendor and payment matching, reminders and translation checks, guardrail parsing, PII redaction, and the approval routes.

## Key API routes

| Route | Purpose |
|---|---|
| `POST /inputs/invoice/submit` | Upload an invoice image or PDF; returns the extracted candidate, rule results, and approval status |
| `POST /inputs/payments/submit` | Upload a payment CSV; returns matches and reminder drafts |
| `POST /runs/{id}/approve` · `/reject` · `/override` | Decide on an invoice; override needs a reason |
| `POST /reminders/{id}/approve` · `/reject` | Decide on a payment reminder |
| `GET /runs`, `/runs/{id}`, `/invoices`, `/payments`, `/audit-events` | Data for the dashboard |
| `POST /dev/chat/simulate`, `/dev/chat/simulate/upload` | WhatsApp Simulator |
| `POST /webhook/whatsapp`, `/webhook/twilio/whatsapp` | Live WhatsApp providers |

## Project structure

```text
src/infer/adapters/   SIE models, file upload, PDF, voice, WhatsApp and Twilio
src/infer/rules/      Validation, matching, reminder, and reply rules
src/infer/graph/      LangGraph approval workflow
src/infer/api.py      FastAPI routes
db/migrations/        PostgreSQL schema
frontend/             Next.js dashboard and WhatsApp Simulator
scripts/              Demo data, SIE warm-up, utilities
tests/                pytest suite
```

## Limitations

- The HSN catalogue is a starter list of common headings, not the full CBIC master, and the mock GSTR-2B check uses a fixed list of GSTINs.
- Marathi reminder translations currently fail the number check, so they are sent in English.
- The dashboard has no sign-in yet; it is meant for local use.

## License

[MIT](LICENSE). Superlinked has permission to republish this project as an example.
