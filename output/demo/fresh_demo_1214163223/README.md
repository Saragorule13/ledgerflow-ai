# LedgerFlow fresh demo pack (1214163223)

Synthetic fixtures only. Every number below is new, so the duplicate rule will not fire.

| File | Format | Number / UTR | Party | Total |
|---|---|---|---|---|
| 1_English_Invoice.pdf | PDF | PPM-12141632231 | Patil Paper Mart | INR 11,800.00 |
| 2_Hinglish_Invoice_Photo.png | Photo | PPM-12141632232 | Patil Paper Mart | INR 10,620.00 |
| 3_Messy_Payment_Matched.csv | CSV | UPI/41121416322301 | "PATIL PAPR MART" | INR 5,000.00 |
| 4_Unclear_Payment_Ask.csv | CSV | UPI/41121416322302 | Patil Paper Mart | INR 4,000.00 |
| 5_Rule_Hold_Invoice.pdf | PDF | JP-12141632233 | Joshi Packaging | INR 3,776.00 |

Run these in order in the WhatsApp Simulator. The order matters: case 4 needs both Patil invoices open.

1. **Clean English invoice.** Upload `1_English_Invoice.pdf`. All checks pass and it waits for approval.
   Ask: `What is the total and is it safe to approve?` Then approve it.
2. **Photo invoice, Hinglish.** Upload `2_Hinglish_Invoice_Photo.png`. Approve it.
   Ask: `Iska payment pending hai kya?` The reply is in Hinglish.
3. **Messy reference matched.** Upload `3_Messy_Payment_Matched.csv`. The payer is misspelt and the
   reference is lowercase inside `pymt agnst bill no.ppm-12141632231 /part thx`, yet it matches
   PPM-12141632231 exactly as a partial payment: INR 6,800.00 remaining.
4. **Unclear, so it asks.** Upload `4_Unclear_Payment_Ask.csv`. No reference, and two Patil invoices
   are open, so the agent marks it *needs clarification* and asks which invoice it pays.
5. **Held by a rule.** Upload `5_Rule_Hold_Invoice.pdf`. Joshi Packaging is a known vendor with a valid
   GSTIN, but the GSTIN is not in the mock GSTR-2B list, so `gstr_2b_presence` holds it.
   Ask: `Yeh invoice kyun roka gaya hai?`

**Final output and messages.**
- Type `Send payment reminder for PPM-12141632231` and approve: reminder for INR 6,800.00.
- Type `Export to TallyPrime` for PPM-12141632231: the purchase voucher file arrives in the chat.
- Open **Audit Trail** to show every decision with its reason.
