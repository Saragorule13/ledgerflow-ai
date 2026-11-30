# Infer-a-Thon: 7-Day Build and Demo Plan

**Owner:** Sara Gorule  
**Build window:** 30 Nov–6 Dec 2026  
**Submission/demo target:** 7 Dec 2026  
**Track:** Track 1, using SIE  
**Product:** A WhatsApp-style invoice and payment agent for a small trader

## 1. Outcome

By 7 Dec, deliver a runnable vertical slice that accepts an invoice photo, PDF, voice note, or UPI/bank CSV; converts it into a typed candidate transaction; checks HSN/GST/ITC and payment-matching rules; pauses for approval when needed; and emits a guarded reply plus an auditable decision record.

The demo should make one thing obvious: the system is useful because it knows when to automate and when to ask a person.

### Definition of done

- `docker compose up` starts the local dependencies and the API/UI services.
- A seeded demo dataset produces five repeatable cases from the demo checklist.
- Every case ends in one of `approved`, `rejected`, `held`, or `needs_clarification`.
- No transaction is posted to the ledger without an approval event.
- Every model/tool/rule decision has a trace ID, latency, input/output summary, and reason.
- PII is redacted from logs; secrets and raw media are not committed.
- `pytest` and `make eval` run from a clean checkout and report pass/fail metrics.
- The README documents setup, architecture, model names, known limitations, and a recorded-demo fallback.

## 2. Product boundary

### In scope

1. Invoice photo extraction.
2. PDF invoice extraction.
3. Hindi/Hinglish and English voice-note extraction; Marathi is optional and must not be a demo dependency.
4. UPI/bank CSV parsing and partial/full payment matching.
5. BERT-based HSN prediction compared with SIE Search/Rerank.
6. Party-name matching with a clarification branch for ambiguous matches.
7. GSTIN validity, GST-rate/HSN consistency, mock GSTR-2B presence, and blocked-category checks.
8. Approval queue with candidate JSON, reasons, and approve/reject controls.
9. Sender-language reply generation followed by SIE Guardrails.
10. Redacted audit log and Langfuse trace link.

### Explicitly out of scope

Real WhatsApp production onboarding, three-way PO/GRN matching, Tally export, a polished dashboard, a third language, autonomous posting, and multi-agent orchestration.

## 3. Architecture and invariants

```text
Input adapter -> normalize -> route -> extract -> validate
                                      |             |
                               HSN/party/payment  Python rules
                                      \\             /
                                  decision state
                                      |
                           clarify / approve / hold
                                      |
                         guarded reply + audit trace
```

### Components

- **FastAPI:** webhook and local upload endpoint. Return `200` quickly after validating the event and enqueueing/backgrounding the run.
- **LangGraph:** one graph per transaction, with a Postgres checkpointer. Use an explicit state schema and interrupt/resume for clarification and approval.
- **FastMCP:** HSN search, ledger lookup, GSTIN check, and mock-2B lookup. Give every tool a typed input/output schema and timeout.
- **SIE:** all available specialist-model steps: extraction, search/rerank, decide, translation, guardrails, and redaction. Record exact model/capability names in the README after checking the console.
- **Reasoning LLM:** only for orchestration, normalization of fuzzy text, clarification wording, and reply drafting. It must not make the final money or ITC decision.
- **PostgreSQL + pgvector:** ledger, parties, invoices, line items, payments, audit events, HSN vectors, and LangGraph checkpoints.
- **Langfuse:** one trace per run; attach SIE calls, LLM calls, tool calls, rule results, approval events, and errors.
- **Next.js/shadcn UI:** one queue page with status, candidate JSON, decision reasons, trace link, and approve/reject/choose-party actions.
- **ffmpeg:** normalize supported voice-note audio when required.

### Non-negotiable invariants

- Model output is a proposal; Python rules and explicit approval control posting.
- All amounts use integer minor units or `Decimal`, never binary floating point.
- Every external event has an idempotency key.
- A low-confidence or conflicting result is held or clarified, never silently guessed.
- Approval is bound to a transaction version so stale approvals cannot post changed data.
- Raw media has a retention policy and is excluded from ordinary logs.

## 4. Core schemas

Create these first and use them at every boundary:

- `NormalizedInput`: `run_id`, `source_type`, `sender_id`, `language_hint`, `media_ref`, `received_at`, `idempotency_key`.
- `InvoiceCandidate`: supplier, GSTIN, invoice number/date, currency, subtotal, tax, total, line items, confidence, extraction evidence.
- `LineItem`: description, quantity, unit price, tax rate, predicted HSN, BERT score, SIE score, final HSN, confidence.
- `PaymentCandidate`: payer, UTR/reference, amount, payment date, narration, linked invoice candidates, confidence.
- `Decision`: `status`, `reasons[]`, `rule_results[]`, `matched_party`, `matched_invoice`, `itc_status`, `confidence`, `requires_approval`.
- `ApprovalEvent`: actor, action, transaction version, timestamp, comment.
- `Reply`: language, text, guardrail status, blocked reasons, delivery status.

Keep the public JSON stable even if internal providers change. Version it as `schema_version: "1"`.

## 5. Seven-day execution plan

### Day 1 — Thin vertical slice and foundations

**Build:** repository layout, `uv` environment, pinned dependencies, Docker Compose, environment template, Pydantic schemas, database migrations, seed data, health endpoint, and a fake input adapter.

**Decide:** supported SIE capabilities, exact model names, rate/credit limits, LangGraph/Langfuse versions, and the minimum LLM provider. Capture these decisions in `README.md`.

**Acceptance gate:** a fake invoice enters the graph, reaches `needs_approval`, persists a checkpoint, resumes after approval, and writes an audit event. `docker compose up` and the first test pass.

### Day 2 — Inputs and extraction

Implement photo, PDF, voice, and CSV adapters behind one interface. Normalize MIME types, size limits, encoding, timestamps, and sender metadata. Add extraction prompts and strict structured-output parsing. Cache deterministic SIE development responses by content hash.

**Acceptance gate:** one fixture per input type produces valid candidate JSON, malformed input returns a useful error, and repeated webhook delivery does not create a duplicate run.

### Day 3 — Matching and confidence branches

Implement BERT HSN predictions, SIE Search/Rerank comparison, party lookup, payment lookup, and confidence thresholds. Add the clarification branch for ambiguous parties and HSN disagreement. Store top-3 candidates and evidence, not just the winner.

**Acceptance gate:** the graph asks which party to use for two similar parties; it never posts when confidence is below threshold; a known clean fixture reaches the approval queue.

### Day 4 — Rules and ITC safety

Implement pure functions for GSTIN validity, HSN/rate consistency, missing mock-2B, blocked categories, duplicate invoice detection, total reconciliation, and payment over/under-match. Each function returns `pass`, `hold`, or `fail` plus a human-readable reason.

Verify tax-rule assumptions against current official CBIC/GST material before freezing demo fixtures. Clearly label mock-2B data and simplified assumptions.

**Acceptance gate:** the missing-2B supplier invoice is held with a visible reason; arithmetic mismatches are held; rule tests cover pass, fail, and missing-data paths.

### Day 5 — Approval UI, replies, and observability

Build the single-page approval queue. Add approve, reject, choose-party, and resume actions. Generate English/Hinglish replies, run every outgoing reply through Guardrails, redact logs, and connect the trace link.

**Acceptance gate:** an operator can understand and resolve a case without opening the database; a blocked reply is held; every demo case shows its JSON and trace.

### Day 6 — Evaluation, hardening, and recording

Freeze fixtures and run the full evaluation. Measure extraction field accuracy, HSN top-1/top-3 accuracy, party-match accuracy, payment-match accuracy, rule accuracy, clarification precision, guardrail pass rate, median latency, and cost per run. Fix only high-impact failures. Record the demo as a fallback.

**Acceptance gate:** all five demo cases are repeatable from seed data, the README has measured numbers, and a recorded path exists if live services fail.

### Day 7 — Release rehearsal and submission package

Start from a clean checkout. Run setup, migrations, seed, tests, eval, and the demo script. Check that no credentials, raw customer data, or accidental debug output is present. Rehearse the two-minute story: input, uncertainty, human decision, guarded reply, and audit trail.

**Acceptance gate:** a fresh-machine checklist is complete, the live demo and recording both work, and the submission contains the repository, README, architecture diagram, evaluation report, and known-limitations list.

## 6. Demo cases

| # | Fixture | Expected result | Evidence shown |
|---|---|---|---|
| 1 | Clean printed English invoice photo | Candidate approved, then posted after approval | JSON, final reply, audit event |
| 2 | Hinglish voice note: “Sharma Trd” | Matched to Sharma Traders & Co. | top candidates, selected match, reply |
| 3 | Hindi voice note with two similar parties | Clarification question; no posting | question in Hindi, paused graph |
| 4 | English PDF supplier invoice absent from mock 2B | ITC held | rule result, reason, trace |
| 5 | Hinglish UPI CSV with partial payment | Payment matched; reminder awaits approval | amount balance, reminder, approval state |

Show one complete case end-to-end and briefly show the other four. Display the guardrail result, structured JSON, and evaluation metrics on the same approval page.

## 7. Evaluation harness

Create `evals/fixtures/` with source files, gold JSON, expected status, expected matched IDs, and expected rule outcomes. `make eval` should emit a small table and a machine-readable JSON report.

Minimum checks:

- Required-field extraction and numeric reconciliation.
- HSN exact/top-3 accuracy and BERT-vs-SIE disagreement rate.
- Party and invoice match accuracy, including ambiguity detection.
- Payment match accuracy for full, partial, duplicate, and overpayment cases.
- Rule accuracy and reason presence.
- No-posting safety for low confidence, missing 2B, blocked category, and stale approval.
- Reply language correctness and Guardrails pass/hold rate.

Use a small, hand-verified fixture set for the demo and label metrics as directional, not production performance.

## 8. Reliability, security, and cost controls

- Validate upload size, MIME type, and CSV structure before invoking models.
- Use idempotency keys for webhooks and a unique constraint for external message IDs.
- Add timeouts, bounded retries, exponential backoff, and a visible `failed_retryable` state.
- Make graph nodes resumable and side effects idempotent.
- Redact GSTINs, phone numbers, UTRs, and tokens in logs; encrypt or delete raw media according to the chosen retention window.
- Keep provider keys in `.env`/secret storage; commit only `.env.example`.
- Cache SIE outputs during development and run the expensive full evaluation once on Day 6.
- Add a fallback mode using recorded fixtures when SIE, WhatsApp, or the tunnel is unavailable.

## 9. Risk-based cut order

If time is lost, cut in this order:

1. Live WhatsApp integration: use the local upload/webhook simulator.
2. UPI reconciliation: retain invoice extraction, approval, and ITC hold.
3. Marathi: keep English and Hindi/Hinglish only.
4. Optional deployment: submit a reproducible local demo plus recording.

Never cut approval gates, audit events, rule explanations, fixture-based evaluation, or the recorded demo.

## 10. Suggested repository layout

```text
apps/
  api/                 # FastAPI webhook and graph runner
  web/                 # approval queue
src/infer/
  graph/               # state, nodes, routing, interrupts
  adapters/            # photo, PDF, voice, CSV, WhatsApp simulator
  tools/               # FastMCP tools
  rules/               # pure GST/ITC/payment rules
  schemas/             # Pydantic v2 models
  observability/       # Langfuse, redaction, audit events
db/migrations/
evals/fixtures/
tests/
docker-compose.yml
Makefile
README.md
```

## 11. Submission checklist

- [ ] Clean setup works with documented commands.
- [ ] Five seeded demo cases pass.
- [ ] Approval is required before ledger posting.
- [ ] Clarification branch is demonstrated.
- [ ] ITC hold and partial-payment reminder are demonstrated.
- [ ] SIE model/capability names are documented.
- [ ] Trace links, redaction, and guardrail result are visible.
- [ ] Evaluation numbers include dataset size and limitations.
- [ ] No secrets or personal data are committed.
- [ ] Live demo, recording, architecture diagram, and README are ready.
