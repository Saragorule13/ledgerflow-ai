# LedgerFlow

**A WhatsApp finance agent for Indian small businesses, built on 11 Superlinked Intelligence Engine (SIE) models.** Vendors send invoices, voice notes, and payment statements the way they already do: on WhatsApp. LedgerFlow reads them, checks GST and totals, matches payments, drafts reminders, exports approved vouchers to TallyPrime, produces weekly/monthly/FY vendor reports, and asks a human before anything touches the ledger. Media and message bodies are encrypted, PII is redacted before logs/models, and approvals, exports, and the audit trail are tamper-evident.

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
| **Action** — what does the agent produce or change? | A typed invoice record with line items, validation checks (including the vendor match), and an approval task. On approval it **posts to the ledger** and can deliver a **TallyPrime purchase voucher** straight into the chat. It also exports **Payment vouchers**, **Debit Notes**, inventory vouchers, companion masters, and multi-voucher **batch files**. For payments it **matches** them to invoices, flags partial payments and overpayments, and **drafts reminders** in the party's language. The owner can request **weekly/monthly/FY vendor reports** in the dashboard or WhatsApp, and track **vendor payables** (what is owed, due dates, part payments, and payments made to suppliers). |
| **Proof** — how do you show it got it right? | Every number is checked against something independent: line items must add up to the total, and the invoice number, total, and GSTIN must appear in the **OCR text of the document**. Each rule records a pass or hold with a reason. Nothing is posted without an explicit human approval. Every approval, rejection, override, export, and reminder decision is written to a **tamper-evident audit trail**. Approval candidates and Tally files are HMAC-signed, so edits are detected. AI-written replies are rejected if they contain a number that is not in the verified facts. **401 automated tests** cover the rules, SIE adapters, TallyPrime vouchers/exports, reports, payables, privacy/integrity controls, and chat workflows. |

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
| **Redact (PII)** | `superlinked/pii-redact` | Detects and removes PII from storage, logs, audit payloads, and model prompts | Local regex always runs; an SIE outage never stores raw phone/GSTIN/email/account |
| **Translation** | `google/madlad400-3b-mt` | Writes payment reminders in Gujarati, Tamil, Bengali, and other Indian languages | Rejected if any amount changes; English is sent instead |

**Built to survive the real world.** All SIE calls go through [`sie_client.py`](src/infer/adapters/sie_client.py): one shared client, explicit timeouts, and SDK errors converted into errors the API handles. Extraction is the only required model. Every other capability is optional: if SIE is slow or unavailable, that step is skipped and the rule falls back to local logic, so a cold model can never block an invoice. Any model can be swapped with `SIE_MODEL_<CAPABILITY>`.

## WhatsApp onboarding

New businesses can onboard entirely in the simulator or live WhatsApp:

```text
START → language preference → business name → GSTIN
→ bookkeeping software (1 TallyPrime / 2 Zoho Books / 3 None)
→ Tally setup / Zoho setup in chat / finish
```

- **Bookkeeping choice:** accepts numbers, names, and Hinglish/Hindi equivalents; invalid replies re-prompt without losing progress.
- **TallyPrime:** the Tally chat setup starts automatically with the business name and GSTIN already prefilled (starting at the voucher-type question). Saving completes onboarding; cancelling returns to the bookkeeping menu.
- **Zoho Books:** the bot sends a one-time OAuth link in chat. After Zoho consent, the browser shows `/zoho/connected` with “return to WhatsApp and reply DONE”. The chat then selects the Zoho organization (auto if there is one), chooses the purchase account, auto-detects optional freight/other-charges/CESS accounts, maps GST rates to Zoho taxes (auto where unambiguous, asks only when ambiguous), and reviews/saves the mapping with the onboarding GSTIN. If Zoho is not configured on the server or encryption is not ready, the bot explains and returns to Tally/None instead of sending the user to Settings.
- **None:** completes onboarding without connecting bookkeeping software.
- **Business owner:** the first onboarding stores the owner phone and business profile. After that, only the owner number, a number in `WHATSAPP_ADMIN_NUMBERS`, or the simulator operator can restart onboarding or change bookkeeping setup; other live numbers get an owner-only reply.
- **After completion:** the existing WhatsApp contact, party registration, and chat session activation behavior is preserved for invoices, payments, and reports.

## TallyPrime Export

After an invoice is approved, ask in the chat *"Export to TallyPrime"* or press **Export approved invoice to TallyPrime**. LedgerFlow builds a purchase voucher, stores it, and sends it into the conversation as a downloadable document. The accountant imports it with **Alt+O → Import → Transactions**.

For Zoho Books, ask *"Push to Zoho Books"* / *"Export to Zoho Books"* (or use the **Push to Zoho Books** quick prompt). LedgerFlow pushes the focused approved invoice as a Zoho Books Bill, replies with the bill number and link, and reports blockers if setup, mapping, or the connection is incomplete.

- **Formats:** XML for every TallyPrime release ([official sample structure](https://help.tallysolutions.com/sample-xml/)). Native JSON for TallyPrime 7.0+ ([JSON import](https://help.tallysolutions.com/import-data-from-xml-or-json/)), marked experimental.
- **Voucher:** an accounting invoice of type Purchase by default. When every line item is mapped to a Tally stock item it becomes an inventory voucher, so stock is updated too. The supplier is credited with the total; the purchase ledger and the input CGST + SGST (same state) or IGST (other state) ledgers are debited. Trade discount, freight, other charges, and CESS are posted to their own mapped ledgers, and the place of supply comes from the invoice when shown. RCM invoices are deliberately **not** auto-exported: self-assessed reverse-charge tax needs a manual review, and the export reports that blocker. A round-off of up to ₹1 is allowed. Entries always balance. Line items with HSN, quantity, rate, and GST go in the narration (and in the inventory entries when mapped), along with the LedgerFlow run ID and the supplier invoice number.
- **Ledger mapping:** set under **Settings → TallyPrime**: company name and GSTIN, plus purchase, CGST, SGST, IGST, round-off, bank, cash, discount, freight, other-charge, and CESS ledgers, with optional per-supplier ledger names. Unset values use defaults that are labelled as defaults on every export. Company GSTIN is required, because it decides how tax is split.
- **Payment vouchers:** a matched, partial, or overpaid UPI/bank payment can be exported as a Payment voucher (`GET`/`POST /payments/{id}/tally-export`). It debits the bank ledger, credits the payer ledger, uses the UTR as reference, and allocates the amount to the matched invoice (`Agst Ref`) or `On Account`. Overpayments carry a reconciliation warning.
- **Debit Notes:** `GET`/`POST /runs/{id}/tally-debit-note` reverses an approved purchase invoice. The voucher debits the supplier, credits purchase/tax ledgers, returns mapped stock to the godown, and records the operator's reason in the narration and audit trail. A reason of at least 5 characters is required; a second debit note needs `{"force": true}`.
- **Inventory vouchers:** map each supplier line description to a Tally stock item — `PUT /tally/stock-items` with `supplier_name` (blank for all suppliers), `item_description`, `stock_item_name`, `unit`, `godown`, `hsn_code`. When every line is mapped, the export is an **Inventory Voucher** (`ALLINVENTORYENTRIES` with quantity, rate, godown/batch and accounting allocation) and Tally updates stock. Otherwise it falls back to the accounting invoice and the response names the unmapped lines, so nothing is hidden.
- **Companion masters file:** `GET /runs/{id}/tally-masters` generates an `All Masters` XML that creates every ledger and stock item the voucher references (`Sundry Creditors`, `Purchase Accounts`, `Duties & Taxes`, `Indirect Expenses`). Import masters once, then the voucher — this removes the usual "ledger does not exist" import failure.
- **Re-export guard:** an invoice exports once. `POST /runs/{id}/tally-export` returns `409` with the existing export if repeated; pass `{"force": true}` only after a failed Tally import.
- **Auto-export on approval:** set `TALLY_AUTO_EXPORT=true` and approving an invoice also generates and stores its TallyPrime voucher (XML). The approval response reports `auto_export`; a blocked or already-exported invoice never fails the approval itself.
- **Approval binding:** every queued run stores a SHA-256 **and an HMAC** of the exact invoice candidate it was shown for. If that candidate is changed before approval, the approve request returns `409` and asks for a re-review, so a stale approval can never post edited data.
- **Batch export:** `POST /tally-exports/batch` with `since` / `until` (invoice date, `YYYY-MM-DD`), optional `run_ids`, `format`, `limit`, and `force`. It builds **one** import file containing many vouchers, stores it, and returns every skipped invoice with its reason (held, duplicate, already exported, missing mapping). Download with `GET /tally-exports/batch/{id}/download`.
- **Setup in the chat:** owners who never open the dashboard can reply *"Set up Tally"*. LedgerFlow asks the same nine questions one at a time (company, GSTIN, voucher type, the five ledgers, and supplier ledger names as `Supplier = Ledger`). SKIP keeps the value shown, CLEAR removes it, and CANCEL stops. The questions come in English, Hinglish, or Hindi: the language of the request, else the language the chat is already using, and replying ENGLISH, HINGLISH, or HINDI switches mid-way. Hinglish and Hindi command words work too (chhodo / छोड़ें, hatao / हटाएं, radd karo / रद्द, haan / हाँ); ledger names stay exactly as typed. The GSTIN is checked for format and state code. Answers are kept as a draft for 30 minutes and saved only when the owner replies SAVE to the summary, or a number to change one answer first. The save is recorded in the audit trail with the chat as its channel. On live WhatsApp only the numbers in `WHATSAPP_ADMIN_NUMBERS` can do this, so vendors can't change the ledger mapping.
- **Never exported:** invoices that are unapproved, rejected, held without a recorded override, duplicates, missing supplier, invoice number, total, or date, or failing the totals, GSTIN, or currency checks. These are re-checked at export time. Every export is written to the audit trail with its file hash.

## Zoho Books

Use Zoho Books instead of (or alongside) TallyPrime. Connect once in **Settings → Zoho Books** or through WhatsApp onboarding (`START → … → Zoho Books`), map the Zoho references, then push an approved invoice with one click from the invoice detail page.

- **Setup:** create a Zoho API client (Authorization Code flow), register the callback URL, and set `ZOHO_CLIENT_ID`, `ZOHO_CLIENT_SECRET`, and `ZOHO_REDIRECT_URI` (for example `http://localhost:8000/zoho/oauth/callback`). `ZOHO_DATA_CENTER` defaults to `in`; `com`, `eu`, `com.au`, `jp`, and `ca` are also supported. `PRIVACY_ENCRYPTION_ENABLED=true` and a valid `PRIVACY_MASTER_KEY` are required because OAuth tokens are stored encrypted.

  For a local presentation using synthetic invoices only, `ZOHO_DEMO_MODE=true` allows a push to a Zoho organisation that has GST disabled. The flag is hard-ignored outside local/development/demo/test environments, never applies in production, records a `demo_zoho_non_gst_bypass` audit event, is labelled in the preview/response, and posts GST as a non-tax demo line so the bill total still matches the invoice.
- **OAuth:** the dashboard starts a single-use state-protected authorization flow. The callback exchanges the code, fetches the Zoho organizations, stores encrypted access and refresh tokens, and redirects back to Settings. Tokens are never returned to the browser or written to logs/audit. Refresh happens only when the access token is close to expiry; a failed refresh marks the connection **needs reauth**.
- **Mapping:** select the Zoho Books organization, company GSTIN, purchase account, optional freight / other-charges / CESS accounts, and a Zoho tax/tax-group ID for each GST rate used by invoices. Zoho chart of accounts and taxes are loaded live from Zoho. Missing mappings block the push with a specific reason instead of posting a wrong tax entry.
- **One-click push:** after approval, the invoice detail shows a **Zoho Books** card with a preview (organization, vendor, bill number, date, line count, tax, total). The button creates a purchase **Bill** through `POST /books/v3/bills`. Line items carry description, quantity, rate, HSN and mapped GST tax ID. Trade discount is pro-rated before tax, freight/other/CESS become separate mapped lines, a round-off up to ₹1 becomes a header adjustment, and RCM or non-INR invoices are blocked. Missing vendor contacts are created automatically; ambiguous matches are blocked.
- **No duplicate bills:** a successful push is unique per run and organization in LedgerFlow, and the push preflights Zoho bills by bill number and vendor. Repeating the action shows the existing Zoho bill instead of creating another; a retry after a timeout reconciles an existing bill when found. Failed attempts are recorded and can be retried.
- **Audit:** connection, disconnection, mapping changes, contact creation, and every bill push (created or failed) are written to the hash-chained audit trail. The push history appears on the invoice card.

## Vendor Payables

**Dashboard → Payables** tracks what the business owes suppliers, separate from incoming customer receipts in Payments.

- **Payments made:** cash, bank, UPI, cheque, or other; optional reference and narration. Payments are allocated to one or more posted bills, with any remainder kept as **On Account**.
- **Due dates:** vendor credit terms (default 30 days) drive due dates; an individual invoice's due date can be overridden. Credit terms are saved per vendor.
- **Aged payables:** not due, 1–30, 31–60, 61–90, and 90+ days overdue, with per-vendor outstanding and oldest-due figures.
- **Open bills:** unpaid/part-paid bills show invoice date, due date, paid/balance, and a **Record payment** action.
- **WhatsApp:** type `mark INV-1042 paid 5000 by UPI` (or `paid INV-1042 cash`, `mark paid` with an invoice in focus). The agent parses the invoice, amount, mode, and optional reference, asks for YES/NO confirmation, then records the payment and allocation.
- **Guided chat flow:** type `Record payment` (or `pay vendor`, `payment record karo`) with no invoice to walk through it: pick a vendor from open bills, pick a bill or reply `ACCOUNT` for an on-account payment, enter amount/mode/reference (or `FULL` for the balance), then confirm YES/NO. The simulator also has a **Record payment** quick prompt.
- **TallyPrime:** each payment can be exported as a Payment voucher (`GET/POST /vendor-payments/{id}/tally-export`). Cash payments use the **Cash** ledger; bank/UPI/cheque use the **Bank** ledger. Supplier is debited, funding ledger credited, and each bill gets an `Agst Ref` allocation.
- **Reports:** the vendor report response includes a `payables` block (totals, ageing, bills, vendors, credit terms), and the Reports page shows a payables summary card.

## Vendor Reports

The owner can see vendor-wise activity for the current week, month, or Indian financial year, in **Dashboard → Reports** or by asking on WhatsApp: *weekly report*, *monthly report*, *yearly report* (Hinglish and Hindi phrases work too). Reports are deterministic and built only from posted invoices and matched payments.

- **Periods:** this week (Monday–today), this month (1st–today), this FY (1 April–today), evaluated in IST. `as_of=YYYY-MM-DD` overrides the end date for testing.
- **Contents:** purchases and posted invoice count, payments matched, outstanding and overdue, GST split (CGST/SGST vs IGST by supplier state), CESS, and ageing buckets (0–30, 31–60, 61–90, 90+ days).
- **Outstanding** is `total − matched/partial/overpaid payments` across all posted invoices as of the report date. Payments are attributed to the matched invoice's supplier where possible; unmatched receipts fall back to the payer name.
- **Access:** WhatsApp reports are owner-only (`WHATSAPP_ADMIN_NUMBERS`). The simulator and dashboard are available to the local operator. Vendors cannot request the global report.
- **API:** `GET /reports/summary?period=weekly|monthly|yearly&as_of=YYYY-MM-DD`.
- **Not scheduled:** this slice is on-demand only. A later scheduler can reuse the same report engine and response shape.

## Privacy and Integrity

LedgerFlow applies a local-first privacy layer before optional Superlinked models, encrypts media and free-text/email sidecars at rest, and makes approvals, Tally exports, and the audit trail tamper-evident. See [PRIVACY.md](./PRIVACY.md) for the data-flow map, retention defaults, model usage, key management, and verification commands. The dashboard Settings page shows the active privacy mode, retention windows, encryption status, and audit-chain result.

- **PII handling:** local regex plus `superlinked/pii-redact`/GLiNER detection; redacted message/audit/log copies; tokenized model prompts for translation and replies.
- **Encryption:** AES-GCM for media and message/email sidecars, with HKDF-derived subkeys and key-version tracking.
- **Retention:** configurable media (30d), chat text (180d), and audit (7y) windows; `scripts/privacy_maintenance.py` applies them.
- **Integrity:** HMAC hash-chained audit events, candidate-bound approvals, signed Tally exports, and `GET /audit-events/verify`.
- **Outbound DLP:** a message to one vendor cannot include another party's phone, email, GSTIN, or account number.
- **Access:** optional dashboard HTTP Basic auth, fail-closed backend API key outside local, trusted-host/security headers, and redacted logs.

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
  → privacy: local redaction → encrypted media/text → HMAC audit chain
  → reports: weekly / monthly / FY vendor purchases, GST, ageing and outstanding
  → dashboard + WhatsApp reply (Qwen phrasing → number check → Qwen3Guard)

Payment CSV → parse → match (regex + GLiNER2 references + bge-m3 payer similarity)
  → partial / overpaid / unmatched → reminder draft (template or MADLAD) → approval

"Send payment reminder" in chat → resolve invoice (chat context or number)
  → outstanding = total − received (paid invoices get no reminder)
  → one pending draft per invoice → approval card → send → audit trail
```

### Tech stack

| Layer | Technology |
|---|---|
| AI models | Superlinked Intelligence Engine, `sie-sdk` (11 models above) |
| API | Python 3.14, FastAPI, Pydantic v2 |
| Workflow | LangGraph with a PostgreSQL checkpointer for durable approval pauses |
| Data | PostgreSQL with pgvector; SQL migrations in `db/migrations` |
| Privacy | Local PII redaction, AES-GCM media/text encryption, HMAC audit chain, outbound DLP |
| Documents and audio | PyMuPDF (PDF rendering), ffmpeg (voice notes) |
| Messaging | Meta WhatsApp Cloud API, Twilio, Evolution API, and WAHA adapters, with signature checks |
| Frontend | Next.js 15, React 19, TypeScript; no UI libraries |
| Testing | pytest (373 tests, fake SIE clients, no network), TypeScript checks, Next.js production build |

## Demo

The demo runs inside the **LedgerFlow WhatsApp Simulator** in the dashboard, which uses the real backend:

1. Upload an invoice PDF. Watch the stages: reading, extracting, running checks.
2. See the extracted invoice card, the checks that passed, and an approval request.
3. Approve from the chat. The invoice is posted to the ledger and the audit trail.
4. Send a part-payment CSV, or use **Simulate UPI payment**. LedgerFlow shows the remaining balance.
5. Ask *"Iska payment pending hai kya?"*. The answer comes in Hinglish, built from database rows.
6. Approve the reminder. Open the Audit Trail to see every decision with its reason.
7. Open **Reports** to switch between this week, this month, and this FY; inspect GST, ageing, and vendor rows.
8. Open **Settings → Privacy and integrity** to see encryption, retention, DLP, and the audit-chain result. Ask *"monthly report"* in the simulator for the WhatsApp version.
9. Open **Payables** to see unpaid bills, aged buckets, and record a part payment. In the simulator, type `record payment`, pick a vendor and bill, enter `500 UPI UTR123`, reply `yes`, then export the vendor Payment voucher. The one-shot `mark INV-1042 paid 5000 by UPI` still works too.

**Collection reminders without a payment.** After an invoice is posted, type *"Send payment reminder"* (or *"Send payment reminder for INV-1205001"*). LedgerFlow works out the outstanding amount from the database: the full total if nothing was received, the total minus receipts after a part payment, and no reminder if the invoice is paid. It replies:

> I can prepare a reminder for Sharma Traders & Co. for ₹11,800 against invoice INV-1205001. Shall I send it?

with **Approve reminder** and **Cancel** buttons (replying "yes" or "no" also works). On approval:

> Reminder approved for Sharma Traders & Co. The ₹11,800 payment reminder has been sent.

The draft, the approval, and the delivery are each written to the audit trail. Only one pending reminder can exist per invoice, a repeat request reuses it, and a reminder for the same amount sent in the last 24 hours is not drafted again. Delivery goes through WhatsApp only when `WHATSAPP_SEND_ENABLED` is on and the payer is a known WhatsApp contact; otherwise the reminder is delivered to the WhatsApp Simulator and the audit trail records the channel as `simulator`. Pending collection reminders also appear in the Approval Queue.

Held invoices show exactly which rule failed. They can be rejected, or overridden with a reason that is redacted and recorded.

## Run locally

**1. Database.** Start PostgreSQL with pgvector, then apply every migration in order:

```powershell
Get-ChildItem db/migrations/*.sql | Sort-Object Name | ForEach-Object {
  Get-Content $_.FullName | docker exec -i infer-postgres psql -U infer -d infer
}
$env:PYTHONPATH = "src"; .\.venv\Scripts\python.exe -m infer.seed
```

**2. Configuration.** Copy `.env.example` to `.env` and set `SIE_API_KEY`. For anything beyond local demos, also set a 32-byte `PRIVACY_MASTER_KEY` (`openssl rand -base64 32`), `PRIVACY_ENCRYPTION_ENABLED=true`, and `API_KEY`. Never commit `.env`. For Zoho Books, also set `ZOHO_CLIENT_ID`, `ZOHO_CLIENT_SECRET`, `ZOHO_REDIRECT_URI`, and optionally `ZOHO_DATA_CENTER` (default `in`). For a local demo of a new supplier, set `DEMO_ALLOW_NEW_SUPPLIERS=true`; the bypass is demo-only, audited, and ignored in production.

**2b. Protect existing data (one-off).** If you are upgrading an existing database, encrypt its media and redact old message rows:

```powershell
$env:PYTHONPATH = "src"
.\.venv\Scripts\python.exe scripts\privacy_migrate_media.py --apply
.\.venv\Scripts\python.exe scripts\privacy_redact_history.py --apply
.\.venv\Scripts\python.exe scripts\privacy_maintenance.py   # dry-run retention report
```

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

The dashboard simulator and WhatsApp workflow keep durable conversation context
in `chat_sessions`: the last supplier, invoice, run, and language are reused for
follow-up questions. Apply the migrations before testing this behavior, then
upload one invoice and ask a follow-up such as `Iska payment pending hai?` after
refreshing the dashboard.

Approved collection reminders can also be delivered by email. Add the
recipient's email when registering a contact, configure the optional SMTP
variables in `.env`, and set `EMAIL_SEND_ENABLED=true`. Approval remains the
single gate: one approved reminder is attempted on WhatsApp and email, and the
response reports `sent`, `partial`, or `delivery_failed` per channel.

```powershell
cd frontend; npm install; npm run dev
```

**6. Demo files.** Create a fresh invoice (₹11,800) and a matching ₹5,000 part payment. Each run uses a new invoice number, so the duplicate check doesn't hold rehearsals:

```powershell
.\.venv\Scripts\python.exe scripts\create_demo_scenario.py
```

## Verification

```powershell
$env:PYTHONPATH = "src"; .\.venv\Scripts\python.exe -m pytest -q   # backend: 373 tests
cd frontend; npm run lint; npm run build                            # types and production build
```

The tests replace SIE and Zoho with fake clients, so they run offline. They cover upload checks, extraction parsing, every validation rule, OCR evidence, HSN search and rerank, vendor and payment matching, reminders and translation checks, guardrail parsing, PII redaction, encryption/DLP, audit-chain and export integrity, vendor reports, TallyPrime vouchers/batches, Zoho Books OAuth/mapping/bill push, WhatsApp onboarding including Tally/Zoho setup, and the approval routes.

## Evaluation

Real customer invoices were not available, so extraction accuracy is measured on the synthetic [`Divya52/indian-gst-invoices`](https://huggingface.co/datasets/Divya52/indian-gst-invoices) dataset (2,000 synthetic Indian GST invoices with exact ground-truth JSON, CC BY 4.0). The harness is documented in [`evals/README.md`](evals/README.md) and run with [`scripts/eval_dataset.py`](scripts/eval_dataset.py):

```powershell
$env:PYTHONPATH = "src"
.\.venv\Scripts\python.exe scripts\eval_dataset.py fetch --split test --limit 20
.\.venv\Scripts\python.exe scripts\eval_dataset.py eval --report evals\report.json
```

Measured on the fixed `test` split, deterministic 20-invoice sample (7 clean, 7 photo, 6 scan; `Qwen/Qwen3.8-27B-FP8`; full report in [`evals/report.json`](evals/report.json)):

| Metric | Result |
|---|---|
| Extraction completed | 19/20 (95%); one clean thermal invoice failed validation (`quantity = "4 REAM"`) |
| Header all-correct (every scored header field) | 63.2% (12/19) |
| Header field accuracy | `invoice_number`, `supplier_name` (fuzzy 100%), `invoice_date`, `place_of_supply`, `reverse_charge`, `currency`, `subtotal`, `total_amount`: 100% (19/19); `supplier_gstin`: 73.7% (14/19); `tax_amount`: 78.9% (15/19) |
| Line items | 78/78 matched, precision 1.000, recall 1.000, F1 1.000, exact count 100%; description, quantity, tax rate, HSN exact 100%; unit price 98.7% (77/78) |
| Confidence calibration | mean predicted 0.982 vs header accuracy 0.632, ECE 0.350 (overconfident); confidence rule pass 100% |
| Totals rule pass rate | 5.3% (1/19), because 94.7% of dataset invoices carry a printed `round_off` (mean ₹0.23) and LedgerFlow has no round-off field; the extracted subtotal, tax, and total amounts themselves matched exactly when read |

The inaccurate header values were single-character OCR near-misses (GSTIN `O`/`0`, transposed or dropped characters, an inserted space; tax amounts off by one digit or one dropped digit).

Limitations: the dataset is synthetic (25 products, 4 layouts) and the sample is small (20 invoices), so these numbers are directional and not production accuracy. Buyer name/GSTIN, supplier state code, supply type, and the CGST/SGST/IGST split are not in `InvoiceCandidate` and are not scored; HSN top-3 is not computed because extraction returns one HSN code per item. The sample is deterministic on the dataset's fixed test split.

## Key API routes

| Route | Purpose |
|---|---|
| `POST /inputs/invoice/submit` | Upload an invoice image or PDF; returns the extracted candidate, rule results, and approval status |
| `POST /inputs/payments/submit` | Upload a payment CSV; returns matches and reminder drafts |
| `POST /runs/{id}/approve` · `/reject` · `/override` | Decide on an invoice; override needs a reason |
| `POST /reminders/{id}/approve` · `/reject` | Decide on a payment reminder; collection reminders are delivered on approval |
| `POST /reminders/collection`, `GET /invoices/{number}/reminders` | Draft a collection reminder for a posted invoice; list an invoice's reminders |
| `GET /runs`, `/runs/{id}`, `/invoices`, `/payments`, `/audit-events` | Data for the dashboard |
| `GET /reports/summary` | Owner vendor report: purchases, payments, GST, outstanding, ageing, and payables for week/month/FY |
| `GET /audit-events/verify`, `GET /privacy/status` | Verify the audit chain; read privacy mode, retention, encryption, and DLP status |
| `GET /payables` | Vendor payables report: totals, ageing buckets, open bills, vendors, credit terms |
| `GET` / `POST /vendor-payments` | List or record payments made to suppliers with invoice allocations |
| `PUT /payables/credit-terms`, `PUT /payables/invoices/{id}/due-date` | Set vendor credit days or an invoice-level due date |
| `GET` / `POST /vendor-payments/{id}/tally-export` | Preview or export a vendor Payment voucher |
| `GET` / `POST /runs/{id}/zoho-bill` | Preview eligibility and payload, or push an approved invoice to Zoho Books as a Bill |
| `GET /zoho/status`, `GET /zoho/masters` | Zoho connection/mapping status; load Zoho accounts and taxes |
| `GET /zoho/oauth/start`, `GET /zoho/oauth/callback` | Start the Zoho OAuth flow; public state-protected callback |
| `PUT /zoho/settings`, `POST /zoho/disconnect` | Save organization/account/tax mapping; revoke and clear the connection |
| `GET` / `POST /runs/{id}/tally-export` | Check eligibility and preview, or generate and store a TallyPrime voucher |
| `GET` / `POST /runs/{id}/tally-debit-note` | Preview or create a Debit Note that reverses an approved invoice |
| `GET` / `POST /payments/{id}/tally-export` | Preview or create a Payment voucher for a matched payment |
| `GET /runs/{id}/tally-masters` | Companion `All Masters` XML that creates the ledgers/stock items the voucher needs |
| `POST /tally-exports/batch`, `GET /tally-exports/batch` | Build/list one multi-voucher import file (date range or run IDs) |
| `GET /tally-exports/batch/{id}/download` | Download a stored batch import file |
| `GET` / `PUT /tally/stock-items` | List or map supplier line descriptions to Tally stock items (inventory vouchers) |
| `GET /tally-exports/{id}/download`, `GET` / `PUT /tally/settings` | Download an export file; read or set the ledger mapping |
| `POST /dev/chat/simulate`, `/dev/chat/simulate/upload` | WhatsApp Simulator |
| `POST /webhook/whatsapp`, `/webhook/twilio/whatsapp` | Live WhatsApp providers |

## Project structure

```text
src/infer/adapters/   SIE models, file upload, PDF, voice, WhatsApp and Twilio
src/infer/privacy/    PII redaction, tokenization, encryption, DLP, retention
src/infer/rules/      Validation, matching, reminder, and reply rules
src/infer/tally/      Vouchers, exports, masters, stock mappings, payments, debit notes
src/infer/reports.py  Weekly/monthly/FY vendor report engine
src/infer/payables.py Vendor payments, due dates, allocations, and aged payables
src/infer/zoho/       Zoho Books OAuth, mapping, bill builder, and idempotent push
src/infer/onboarding.py WhatsApp/simulator onboarding and bookkeeping setup flow
src/infer/graph/      LangGraph approval workflow
src/infer/evals/      Dataset adapter, scoring metrics, and evaluation runner
src/infer/api.py      FastAPI routes
db/migrations/        PostgreSQL schema
evals/                Evaluation docs and generated report
frontend/             Next.js dashboard, payables, reports, and WhatsApp Simulator
scripts/              Demo data, SIE warm-up, dataset evaluation, privacy maintenance, audit verification
tests/                pytest suite
```

## Limitations

- The HSN catalogue is a starter list of common headings, not the full CBIC master, and the mock GSTR-2B check uses a fixed list of GSTINs. For local demos, `DEMO_ALLOW_NEW_SUPPLIERS=true` accepts a valid new-supplier GSTIN not in that list with a clear demo reason, onboards the supplier to vendor records, and records a demo-only audit event; malformed GSTINs still hold and the flag is ignored outside local/development/demo/test environments.
- Marathi reminder translations currently fail the number check, so they are sent in English.
- Reverse-charge (RCM) purchases are detected but deliberately blocked from automatic export; the owner must review and enter them in TallyPrime (or Zoho Books) manually.
- Zoho Books v1 pushes approved purchase invoices as **Bills** only; vendor payments and debit notes are not pushed yet. Live use needs a Zoho API client, encryption enabled, and configured account/tax mappings.
- Application-level encryption covers media, WhatsApp message bodies, and email. Structured business fields (invoice numbers, amounts, GSTIN) stay queryable for rules/Tally and rely on database/disk encryption and access control.
- Vendor reports are on-demand only; there is no scheduler for automatic weekly/monthly pushes yet.
- Dashboard access is optional HTTP Basic auth (`DASHBOARD_USERNAME`/`DASHBOARD_PASSWORD`). Add real user accounts before exposing it beyond a trusted operator.
- Legacy audit/export rows created before migration 024 have no HMAC and are reported as `legacy` by the verifier.

## License

[MIT](LICENSE). Superlinked has permission to republish this project as an example.
