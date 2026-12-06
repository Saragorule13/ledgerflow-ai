# LedgerFlow five-case demo pack

These synthetic fixtures are for local demonstration only.

## Case 1 — Clean English PDF

File: `INV-1206001.pdf`

Upload the PDF in the WhatsApp Simulator and ask:

> What is the total and is this invoice safe to approve?

Expected result: structured extraction, validation results, and an approval request.

## Case 2 — Image input and Hinglish question

File: `INV-1206001.png`

Upload the image and ask:

> Iska payment pending hai kya?

Expected result: a Hindi/Hinglish response based on the invoice and payment records.

## Case 3 — Messy reference matched correctly

File: `case_3_messy_payment.csv`

Upload the CSV after Case 1 is approved. The narration uses lowercase and extra wording:

`part payment for invoice inv-1206001`

Ask:

> Why did you match this payment to INV-1206001?

Expected result: the payment is matched to the invoice, shown as partial, and the remaining balance is calculated.

## Case 4 — Unclear payment asks instead of guessing

Files: `INV-1206001.pdf`, `INV-1206002.pdf`, and `case_4_ambiguous_payment.csv`

Create or upload both invoices for the same payer before uploading the CSV. The payment has no invoice reference.

Ask:

> Apply this payment to the right invoice.

Expected result: LedgerFlow reports multiple possible invoices and asks the user to choose. It must not guess.

## Case 5 — Rule-held invoice

File: `missing_2b_invoice.pdf`

Upload the invoice and ask:

> Why is this invoice on hold?

Expected result: LedgerFlow explains the failed GSTR-2B/vendor rule and prevents posting until a person resolves or overrides it.

## Final output to show judges

Show the conversation, structured JSON, rule results, approval action, payment match, clarification response, held status, audit trail, and TallyPrime export document bubble.
