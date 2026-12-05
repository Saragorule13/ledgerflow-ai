/**
 * Scripted sample conversation for the WhatsApp simulator.
 *
 * DEMO DATA ONLY. Every message is flagged `demo: true`, carries no run or
 * reminder ID, and is rendered with a "Demo data" marker. Its buttons are
 * disabled, so it can never touch the database. It exists only to show the
 * conversation shape before a live upload.
 */
import type { ChatMessage } from "./chat";

export function buildDemoConversation(now: Date = new Date()): ChatMessage[] {
  const at = (minutesAgo: number) => new Date(now.getTime() - minutesAgo * 60_000).toISOString();
  const id = (suffix: string) => `demo-${suffix}`;
  const invoice = {
    runId: null,
    supplier: "Sharma Electronics",
    invoiceNumber: "INV-1042",
    total: "11800.00",
    tax: "1800.00",
    confidence: 0.96,
    status: "needs_approval" as const,
    checks: { passed: 8, total: 9 },
  };

  return [
    { id: id("divider"), at: at(12), demo: true, from: "system", kind: "divider", tone: "demo", text: "Demo conversation · sample data, not from your database" },
    { id: id("doc"), at: at(12), demo: true, from: "vendor", kind: "attachment", fileKind: "pdf", name: "Invoice from Sharma Electronics.pdf", size: 240 * 1024, fileId: null, delivery: "read" },
    {
      id: id("ack"),
      at: at(12),
      demo: true,
      from: "agent",
      kind: "text",
      language: "english",
      text: "Invoice received. I'm extracting the details and checking them against your existing records.",
    },
    { id: id("invoice"), at: at(11), demo: true, from: "agent", kind: "invoice", invoice, fileId: null },
    {
      id: id("approval"),
      at: at(11),
      demo: true,
      from: "agent",
      kind: "approval",
      invoice,
      reply: "This invoice needs your approval because the HSN code needs review.",
      failures: [{ rule: "HSN description match", reason: "Extracted HSN 8517 differs from the top description match 8471." }],
      language: "english",
    },
    { id: id("export-ask"), at: at(9), demo: true, from: "vendor", kind: "text", text: "Approved. Export to TallyPrime", delivery: "read" },
    {
      id: id("export-note"),
      at: at(9),
      demo: true,
      from: "agent",
      kind: "text",
      language: "english",
      text: "Your approved invoice has been converted into a TallyPrime purchase voucher.\nInvoice: INV-1042\nSupplier: Sharma Electronics\nAmount: ₹11,800.00\nFormat: TallyPrime XML",
    },
    {
      id: id("export-file"),
      at: at(9),
      demo: true,
      from: "agent",
      kind: "document",
      fileName: "ledgerflow_INV-1042.xml",
      fileType: "application/xml",
      fileSize: 3 * 1024,
      downloadUrl: "",
      invoiceNumber: "INV-1042",
      createdAt: at(9),
    },
    { id: id("question"), at: at(6), demo: true, from: "vendor", kind: "text", text: "Iska payment pending hai kya?", delivery: "read" },
    {
      id: id("answer"),
      at: at(6),
      demo: true,
      from: "agent",
      kind: "text",
      language: "hinglish",
      text: "Haan. ₹5,000.00 ka payment match hua hai against this invoice. ₹6,800.00 remaining hai.\nA reminder can be prepared, but I need your approval before sending it.",
    },
    {
      id: id("reminder"),
      at: at(6),
      demo: true,
      from: "agent",
      kind: "reminder",
      reminderId: null,
      payer: "Sharma Electronics",
      invoiceNumber: "INV-1042",
      amountDue: "6800.00",
      message: "Hello Sharma Electronics, we received INR 5000.00 against invoice INV-1042. The remaining balance is INR 6800.00. Please arrange the balance payment.",
    },
    { id: id("live"), at: at(0), demo: true, from: "system", kind: "divider", tone: "live", text: "Live session · messages below use the real backend" },
  ];
}
