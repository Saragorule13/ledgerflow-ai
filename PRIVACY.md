# Privacy and Integrity

This document is the operator-facing data-flow map for LedgerFlow. The defaults are suitable for a single-trader workspace; production deployment still needs database/disk encryption, access control, and backups under the operator's control.

## Modes

| `PRIVACY_MODE` | Behavior |
|---|---|
| `balanced` (default) | Local regex redaction always runs. Superlinked PII/guard/entity models may see minimized text. Optional enrichments remain enabled. |
| `strict` | Optional SIE enrichments are disabled (`SIE_ENRICHMENTS=false`). Local redaction, encryption, DLP, and integrity checks still run. Core invoice extraction/OCR remain the documented cloud exception. |
| `off` | Demo escape hatch. Encryption and DLP can still be enabled independently. |

## Data flow

| Data | Where it goes | Protection |
|---|---|---|
| Invoice image/PDF | Core SIE extraction/OCR | Encrypted at rest in `data/media`; short retention; never logged |
| OCR/transcript text | Optional SIE OCR/speech | Redacted before storage; raw media encrypted |
| Chat text | Optional SIE PII/translation/reply | Redacted on storage; model calls use tokenized placeholders where possible |
| Vendor/customer names, phones, GSTIN, email | Business records and matching | Phone/email redacted in logs; message bodies and email at rest encrypted; phone remains the routing key |
| Approval candidate | Rules, approval UI, Tally export | HMAC-bound to the queued candidate; stale approvals are refused |
| Tally files | Downloaded by the operator | HMAC-signed; a changed file is refused on download |
| Business onboarding profile | Business name, GSTIN, bookkeeping preference, owner phone | Owner phone is stored in `business_profiles` to gate restarting onboarding/settings; business name and GSTIN prefill Tally/Zoho setup; chat-stored values follow the existing encrypted/redacted storage rules |
| Zoho Books (optional) | Approved invoice pushed as a Zoho Bill when the operator clicks push: supplier name/GSTIN, bill number/date, line descriptions/HSN, quantities/rates, mapped tax IDs, totals | Explicit one-click only; OAuth access/refresh tokens stored AES-GCM encrypted and never displayed/logged; audit records connection and bill push; disconnect clears tokens |
| Audit events | Dashboard/audit trail | PII-redacted, hash-chained, HMAC-signed |

## Superlinked models

- `superlinked/pii-redact` — primary PII span detection for storage, logs, and model prompts.
- `fastino/gliner2-large-v1` — second-opinion person/company/address/phone/email spans.
- `Qwen/Qwen3Guard-Gen-4B` — inbound/generated reply safety and prompt-injection categories.
- `knowledgator/gliclass-instruct-large-v1.0` — sensitive-document classification.
- `BAAI/bge-m3` — semantic matching and near-duplicate checks; disabled in strict mode.
- `google/madlad400-3b-mt` — translation of tokenized text; numbers are checked before restore.
- `Qwen/Qwen3.8-27B-FP8` — extraction/reply; reply facts are tokenized and number-checked.
- `docling` / `docling:ocr` — OCR; raw files are encrypted and short-lived.
- `openai/whisper-large-v3-turbo` — speech; transcripts are redacted before storage/prompts.

`PRIVACY_MODE=strict` disables optional models; the rare-language translation path may return English. `SIE_BASE_URL` can point at a self-hosted endpoint.

## Retention

Configured by env, defaults:

- Media: **30 days**
- WhatsApp/chat text: **180 days**
- Audit events: **7 years** (reported, not deleted automatically)

Run:

```powershell
$env:PYTHONPATH="src"
.\.venv\Scripts\python.exe scripts/privacy_maintenance.py            # dry-run
.\.venv\Scripts\python.exe scripts/privacy_maintenance.py --apply    # delete/redact expired media/text
.\.venv\Scripts\python.exe scripts/privacy_migrate_media.py --apply  # encrypt existing media
.\.venv\Scripts\python.exe scripts/privacy_redact_history.py --apply # redact old message rows
```

Audit rows are intentionally not deleted by the maintenance command. Archive them before an explicit purge; deleting rows changes what the hash chain can verify.

## Integrity

- `GET /audit-events/verify` and `scripts/verify_audit_chain.py` check the HMAC hash chain.
- Approval candidates store both a content hash and an HMAC. The approve route refuses a stale/tampered candidate.
- Tally export/batch downloads verify the stored content HMAC.
- `privacy_dlp_blocked` audit events record when outgoing text contained another party's identifiers.
- `GET /privacy/status` powers the Settings → Privacy and integrity card.

Legacy rows created before migration 024 are reported as `legacy` and are not treated as tampering.

## Key management

Generate one 32-byte key:

```bash
openssl rand -base64 32
```

Set `PRIVACY_MASTER_KEY` and `PRIVACY_ENCRYPTION_ENABLED=true` outside local/test. Subkeys are derived with HKDF for media, messages, email, audit HMAC, approval HMAC, and export HMAC. The `key_version` columns are present for a future rotation runbook; do not rotate the key without re-encrypting the affected rows and re-signing the audit chain.

Local/test uses a fixed development HMAC key when none is configured, so tests remain offline. Production configuration validation fails if `API_KEY`, encryption, or the master key is missing.
