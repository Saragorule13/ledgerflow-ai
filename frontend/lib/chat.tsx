"use client";

/**
 * WhatsApp simulator session.
 *
 * Lives in the root layout so the conversation survives navigation, and is
 * mirrored to sessionStorage so it survives a reload of the tab. Every live
 * message goes to the real backend. Demo messages are flagged `demo: true`,
 * rendered with a "Demo data" marker, and never trigger API calls.
 */
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import {
  api,
  ApiError,
  errorMessage,
  tallyDownloadUrl,
  type ChatLanguage,
  type InvoiceCandidate,
  type PaymentMatchStatus,
  type RuleResult,
  type RunStatus,
  type TallyFormat,
} from "./api";
import { useApprovalActions } from "./actions";
import { useData } from "./data";
import { buildDemoConversation } from "./demoConversation";
import { failedRules, ruleCounts, ruleLabel, supplierName } from "./domain";
import { formatINR } from "./format";
import { usePreviews, type FilePreview } from "./previews";

// ---------------------------------------------------------------------------
// Message model
// ---------------------------------------------------------------------------

export type Delivery = "sending" | "sent" | "delivered" | "read" | "failed";
export type FileKind = "image" | "pdf" | "voice" | "csv";

type Base = { id: string; at: string; demo?: boolean };

export type InvoiceSummary = {
  runId: string | null;
  supplier: string;
  invoiceNumber: string;
  total: string | null;
  tax: string | null;
  confidence: number | null;
  status: RunStatus;
  checks: { passed: number; total: number };
};

export type PaymentRowSummary = {
  utr: string;
  payer: string;
  amount: string;
  status: PaymentMatchStatus;
  invoiceNumber: string | null;
  invoiceTotal: string | null;
  amountDue: string | null;
  reason: string;
};

export type RetryAction = { type: "text"; text: string } | { type: "file"; fileId: string };

/** A file LedgerFlow sends into the conversation, e.g. a TallyPrime voucher. */
export type DocumentAttachmentMessage = {
  id: string;
  at: string;
  demo?: boolean;
  from: "agent";
  kind: "document";
  fileName: string;
  fileType: "application/xml" | "application/json";
  fileSize: number;
  downloadUrl: string;
  invoiceNumber?: string;
  exportId?: number;
  createdAt: string;
};

export type ChatMessage =
  | (Base & { from: "vendor"; kind: "text"; text: string; delivery: Delivery })
  | (Base & { from: "vendor"; kind: "attachment"; fileKind: FileKind; name: string; size: number; fileId: string | null; delivery: Delivery; caption?: string })
  | (Base & { from: "agent"; kind: "text"; text: string; language?: ChatLanguage })
  | (Base & { from: "agent"; kind: "progress"; stages: string[]; state: "running" | "done" | "failed"; startedAt: number; finishedAt?: number })
  | (Base & { from: "agent"; kind: "invoice"; invoice: InvoiceSummary; fileId: string | null })
  | (Base & { from: "agent"; kind: "approval"; invoice: InvoiceSummary; reply: string; failures: { rule: string; reason: string }[]; language?: ChatLanguage })
  | (Base & { from: "agent"; kind: "payment"; title: string; rows: PaymentRowSummary[]; balance?: { invoiceNumber: string; total: string | null; paid: string; due: string | null; excess: string } })
  | (Base & { from: "agent"; kind: "reminder"; reminderId: number | null; payer: string; invoiceNumber: string | null; amountDue: string | null; message?: string })
  | (Base & { from: "agent"; kind: "error"; text: string; retry: RetryAction | null; unavailable: boolean })
  | DocumentAttachmentMessage
  | (Base & { from: "system"; kind: "divider"; text: string; tone: "demo" | "live" });

const STORAGE_KEY = "ledgerflow.simulator.v1";

const STAGES: Record<FileKind, string[]> = {
  pdf: ["Uploading", "Reading invoice", "Extracting details", "Running checks", "Waiting for approval"],
  image: ["Uploading", "Reading invoice", "Extracting details", "Running checks", "Waiting for approval"],
  csv: ["Uploading", "Parsing payments", "Matching invoices", "Preparing reminders"],
  voice: ["Uploading", "Converting audio", "Transcribing", "Preparing reply"],
};

export function fileKindOf(file: File): FileKind | null {
  const name = file.name.toLowerCase();
  if (name.endsWith(".pdf")) return "pdf";
  if (/\.(jpe?g|png)$/.test(name)) return "image";
  if (name.endsWith(".csv")) return "csv";
  if (/\.(wav|mp3|m4a|ogg|opus)$/.test(name)) return "voice";
  return null;
}

// ---------------------------------------------------------------------------
// Language-aware confirmations for actions the operator takes in the chat.
// Amounts come from the API response, never from a model.
// ---------------------------------------------------------------------------

function say(language: ChatLanguage, english: string, hinglish: string, hindi: string): string {
  return language === "hindi" ? hindi : language === "hinglish" ? hinglish : english;
}

let counter = 0;
const newId = () => `m${Date.now().toString(36)}${(counter++).toString(36)}`;
const nowIso = () => new Date().toISOString();

function summarize(runId: string | null, status: RunStatus, candidate: InvoiceCandidate, rules: RuleResult[]): InvoiceSummary {
  return {
    runId,
    supplier: supplierName(candidate),
    invoiceNumber: candidate.invoice_number ?? "Unknown",
    total: candidate.total_amount ?? null,
    tax: candidate.tax_amount ?? null,
    confidence: typeof candidate.confidence === "number" ? candidate.confidence : null,
    status,
    checks: ruleCounts(rules),
  };
}

// ---------------------------------------------------------------------------
// Context
// ---------------------------------------------------------------------------

export type InvoiceFocus = { runId: string; invoiceNumber: string; total: string | null } | null;

type ChatContextValue = {
  messages: ChatMessage[];
  busy: boolean;
  typing: boolean;
  unread: number;
  language: ChatLanguage;
  focus: InvoiceFocus;
  hasDemo: boolean;
  setFocus: (focus: InvoiceFocus) => void;
  sendText: (text: string) => Promise<void>;
  sendFile: (file: File, caption?: string) => Promise<void>;
  simulatePayment: (input: { payer: string; amount: string; invoiceNumber: string }) => Promise<void>;
  approveInvoice: (invoice: InvoiceSummary, overrideReason?: string) => Promise<void>;
  rejectInvoice: (invoice: InvoiceSummary) => Promise<void>;
  approveReminder: (reminderId: number, payer: string) => Promise<void>;
  exportToTally: (invoice: InvoiceSummary, format?: TallyFormat) => Promise<void>;
  retry: (messageId: string) => Promise<void>;
  loadDemo: () => void;
  reset: () => void;
  setViewing: (viewing: boolean) => void;
  getFilePreview: (fileId: string | null) => FilePreview | null;
  isActionPending: (key: string) => boolean;
};

const ChatContext = createContext<ChatContextValue | null>(null);

export function ChatProvider({ children }: { children: ReactNode }) {
  const { refresh } = useData();
  const previews = usePreviews();
  const actions = useApprovalActions();
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [busy, setBusy] = useState(false);
  const [typing, setTyping] = useState(false);
  const [unread, setUnread] = useState(0);
  const [language, setLanguage] = useState<ChatLanguage>("english");
  const [focus, setFocus] = useState<InvoiceFocus>(null);
  const files = useRef(new Map<string, File>());
  const inFlightExports = useRef(new Set<string>());
  const filePreviews = useRef(new Map<string, FilePreview>());
  const viewing = useRef(false);
  const hydrated = useRef(false);

  // Restore the session after mount (sessionStorage is not available on the server).
  useEffect(() => {
    try {
      const raw = window.sessionStorage.getItem(STORAGE_KEY);
      if (raw) {
        const saved = JSON.parse(raw) as { messages: ChatMessage[]; focus: InvoiceFocus; language: ChatLanguage };
        // Requests cannot resume after a reload; mark anything in flight as interrupted.
        setMessages(
          saved.messages.map((message) =>
            message.kind === "progress" && message.state === "running"
              ? { ...message, state: "failed" }
              : message.from === "vendor" && message.delivery === "sending"
                ? { ...message, delivery: "failed" }
                : message,
          ),
        );
        setFocus(saved.focus);
        setLanguage(saved.language ?? "english");
      }
    } catch {
      window.sessionStorage.removeItem(STORAGE_KEY);
    }
    hydrated.current = true;
  }, []);

  useEffect(() => {
    if (!hydrated.current) return;
    window.sessionStorage.setItem(STORAGE_KEY, JSON.stringify({ messages, focus, language }));
  }, [messages, focus, language]);

  const append = useCallback((...next: ChatMessage[]) => {
    setMessages((current) => [...current, ...next]);
    const incoming = next.filter((message) => message.from === "agent").length;
    if (incoming && !viewing.current) setUnread((value) => value + incoming);
  }, []);

  const update = useCallback((id: string, patch: Partial<ChatMessage>) => {
    setMessages((current) => current.map((message) => (message.id === id ? ({ ...message, ...patch } as ChatMessage) : message)));
  }, []);

  const setViewing = useCallback((value: boolean) => {
    viewing.current = value;
    if (value) setUnread(0);
  }, []);

  const failure = useCallback(
    (error: unknown, retry: RetryAction | null): ChatMessage => {
      const unavailable = error instanceof ApiError && error.backendUnavailable;
      return {
        id: newId(),
        at: nowIso(),
        from: "agent",
        kind: "error",
        text: unavailable ? "Backend unavailable. Start the FastAPI server on port 8000, then retry." : errorMessage(error),
        retry,
        unavailable,
      };
    },
    [],
  );

  // ---------------------------------------------------------------- text
  const runText = useCallback(
    async (text: string, vendorMessageId: string) => {
      setBusy(true);
      setTyping(true);
      try {
        const reply = await api.simulateChat(text, focus ? { run_id: focus.runId, invoice_number: focus.invoiceNumber, invoice_total: focus.total ?? undefined } : undefined);
        update(vendorMessageId, { delivery: "read" });
        setLanguage(reply.language);
        const next: ChatMessage[] = [{ id: newId(), at: nowIso(), from: "agent", kind: "text", text: reply.reply, language: reply.language }];
        const data = reply.data ?? {};
        if (reply.intent === "payment_status" && typeof data.invoice_number === "string") {
          const rows = (Array.isArray(data.payments) ? data.payments : []) as Record<string, unknown>[];
          next.push({
            id: newId(),
            at: nowIso(),
            from: "agent",
            kind: "payment",
            title: `Payments against ${data.invoice_number}`,
            rows: rows.map((row) => ({
              utr: String(row.utr ?? ""),
              payer: String(row.payer_name ?? ""),
              amount: String(row.amount ?? "0"),
              status: String(row.match_status ?? "matched") as PaymentMatchStatus,
              invoiceNumber: (row.matched_invoice_number as string | null) ?? null,
              invoiceTotal: (row.invoice_total as string | null) ?? null,
              amountDue: (row.amount_due as string | null) ?? null,
              reason: String(row.match_reason ?? ""),
            })),
            balance: {
              invoiceNumber: data.invoice_number,
              total: (data.invoice_total as string | null) ?? null,
              paid: String(data.amount_paid ?? "0"),
              due: (data.amount_due as string | null) ?? null,
              excess: String(data.excess ?? "0"),
            },
          });
          const reminder = data.reminder as Record<string, unknown> | null | undefined;
          if (reminder && typeof reminder.reminder_id === "number") {
            next.push({
              id: newId(),
              at: nowIso(),
              from: "agent",
              kind: "reminder",
              reminderId: reminder.reminder_id,
              payer: String(reminder.payer_name ?? rows[0]?.payer_name ?? "the payer"),
              invoiceNumber: data.invoice_number,
              amountDue: (data.amount_due as string | null) ?? null,
              message: typeof reminder.message === "string" ? reminder.message : undefined,
            });
          }
        }
        if (reply.intent === "unmatched_payments") {
          const rows = (Array.isArray(data.payments) ? data.payments : []) as Record<string, unknown>[];
          if (rows.length) {
            next.push({
              id: newId(),
              at: nowIso(),
              from: "agent",
              kind: "payment",
              title: "Payments that need a match",
              rows: rows.map((row) => ({
                utr: String(row.utr ?? ""),
                payer: String(row.payer_name ?? ""),
                amount: String(row.amount ?? "0"),
                status: String(row.match_status ?? "unmatched") as PaymentMatchStatus,
                invoiceNumber: null,
                invoiceTotal: null,
                amountDue: null,
                reason: String(row.match_reason ?? ""),
              })),
            });
          }
        }
        if (reply.intent === "explain_invoice" && typeof data.run_id === "string") {
          const status = String(data.status) as RunStatus;
          const failures = (Array.isArray(data.failed_rules) ? data.failed_rules : []) as { rule: string; reason: string }[];
          if (status === "held" || status === "needs_approval") {
            next.push({
              id: newId(),
              at: nowIso(),
              from: "agent",
              kind: "approval",
              invoice: {
                runId: data.run_id,
                supplier: String(data.supplier_name ?? "Unknown supplier"),
                invoiceNumber: String(data.invoice_number ?? "Unknown"),
                total: (data.total_amount as string | null) ?? null,
                tax: null,
                confidence: null,
                status,
                checks: { passed: 0, total: 0 },
              },
              reply: status === "held" ? "This invoice needs a decision before it can be posted." : "This invoice is ready for your approval.",
              failures,
              language: reply.language,
            });
          }
        }
        append(...next);
      } catch (error) {
        update(vendorMessageId, { delivery: "failed" });
        append(failure(error, { type: "text", text }));
      } finally {
        setTyping(false);
        setBusy(false);
      }
    },
    [append, failure, focus, update],
  );

  // ---------------------------------------------------------------- TallyPrime
  const exportToTally = useCallback(
    async (invoice: InvoiceSummary, format: TallyFormat = "xml") => {
      if (!invoice.runId) return;
      const key = `tally:${invoice.runId}`;
      if (inFlightExports.current.has(key)) return;
      inFlightExports.current.add(key);
      setBusy(true);
      setTyping(true);
      try {
        const record = await api.createTallyExport(invoice.runId, format);
        const summary = record.summary;
        const defaultsNote = summary.defaults_used.length
          ? `\nDefault ledger names are used for ${summary.defaults_used.map((name) => name.replace(/_/g, " ")).join(", ")}; check they exist in TallyPrime.`
          : "";
        append(
          {
            id: newId(),
            at: nowIso(),
            from: "agent",
            kind: "text",
            language,
            text:
              say(
                language,
                "Your approved invoice has been converted into a TallyPrime purchase voucher.",
                "Aapka approved invoice TallyPrime purchase voucher mein convert ho gaya hai.",
                "आपका स्वीकृत इनवॉइस TallyPrime खरीद वाउचर में बदल दिया गया है।",
              ) +
              `\nInvoice: ${summary.invoice_number}\nSupplier: ${summary.supplier_name}\nAmount: ${formatINR(summary.total_amount)}\nFormat: TallyPrime ${format === "xml" ? "XML" : "JSON (7.0+)"}` +
              "\nImport it in TallyPrime with Alt+O > Transactions." +
              defaultsNote,
          },
          {
            id: newId(),
            at: nowIso(),
            from: "agent",
            kind: "document",
            fileName: record.file_name,
            fileType: record.mime_type,
            fileSize: record.size_bytes,
            downloadUrl: tallyDownloadUrl(record.export_id),
            invoiceNumber: record.invoice_number,
            exportId: record.export_id,
            createdAt: record.created_at,
          },
        );
        void refresh(["audit"]);
      } catch (error) {
        const blockers = error instanceof ApiError ? error.blockers : [];
        if (blockers.length) {
          append({
            id: newId(),
            at: nowIso(),
            from: "agent",
            kind: "text",
            language,
            text:
              say(
                language,
                `I can't export ${invoice.invoiceNumber} to TallyPrime yet:`,
                `${invoice.invoiceNumber} abhi TallyPrime mein export nahi ho sakta:`,
                `${invoice.invoiceNumber} अभी TallyPrime में निर्यात नहीं हो सकता:`,
              ) +
              "\n" +
              blockers.map((blocker) => `• ${blocker}`).join("\n"),
          });
        } else {
          append(failure(error, null));
        }
      } finally {
        inFlightExports.current.delete(key);
        setTyping(false);
        setBusy(false);
      }
    },
    [append, failure, language, refresh],
  );

  const sendText = useCallback(
    async (raw: string) => {
      const text = raw.trim();
      if (!text || busy) return;
      const id = newId();
      append({ id, at: nowIso(), from: "vendor", kind: "text", text, delivery: "sent" });
      // "Export to Tally" is handled here: it acts on the invoice in focus.
      if (/\btally\b/i.test(text)) {
        update(id, { delivery: "read" });
        if (!focus) {
          append({
            id: newId(),
            at: nowIso(),
            from: "agent",
            kind: "text",
            language,
            text: say(
              language,
              "Send and approve an invoice first, then ask me to export it to TallyPrime.",
              "Pehle invoice bhejo aur approve karo, phir TallyPrime export ke liye bolo.",
              "पहले इनवॉइस भेजें और स्वीकृत करें, फिर TallyPrime निर्यात के लिए कहें।",
            ),
          });
          return;
        }
        await exportToTally(
          { runId: focus.runId, invoiceNumber: focus.invoiceNumber, total: focus.total, supplier: "", tax: null, confidence: null, status: "posted", checks: { passed: 0, total: 0 } },
          /\bjson\b/i.test(text) ? "json" : "xml",
        );
        return;
      }
      await runText(text, id);
    },
    [append, busy, exportToTally, focus, language, runText, update],
  );

  // ---------------------------------------------------------------- files
  const runFile = useCallback(
    async (file: File, fileId: string, vendorMessageId: string) => {
      const fileKind = fileKindOf(file)!;
      const progressId = newId();
      setBusy(true);
      append({ id: progressId, at: nowIso(), from: "agent", kind: "progress", stages: STAGES[fileKind], state: "running", startedAt: Date.now() });
      let acknowledged = false;
      const acknowledge = () => {
        if (acknowledged) return;
        acknowledged = true;
        update(vendorMessageId, { delivery: "delivered" });
        if (fileKind === "pdf" || fileKind === "image") {
          append({
            id: newId(),
            at: nowIso(),
            from: "agent",
            kind: "text",
            text: say(
              language,
              "Invoice received. I'm extracting the details and checking them against your existing records.",
              "Invoice mil gaya. Main details nikaal raha hoon aur aapke records se check kar raha hoon.",
              "इनवॉइस मिल गया। मैं विवरण निकाल रहा हूँ और आपके रिकॉर्ड से जाँच रहा हूँ।",
            ),
            language,
          });
        }
      };
      const onProgress = (fraction: number) => {
        if (fraction >= 1) acknowledge();
      };

      try {
        if (fileKind === "pdf" || fileKind === "image") {
          const body = await api.simulateUpload(file, onProgress);
          acknowledge();
          const result = body.result;
          if (!result) throw new Error("The backend did not return an invoice result.");
          previews.register(result.run_id, file);
          setLanguage(body.language);
          const invoice = summarize(result.run_id, result.status, result.candidate, result.rule_results);
          update(vendorMessageId, { delivery: "read" });
          update(progressId, { state: "done", finishedAt: Date.now() });
          setFocus({ runId: result.run_id, invoiceNumber: invoice.invoiceNumber, total: invoice.total });
          append(
            { id: newId(), at: nowIso(), from: "agent", kind: "invoice", invoice, fileId },
            {
              id: newId(),
              at: nowIso(),
              from: "agent",
              kind: "approval",
              invoice,
              reply: body.reply,
              failures: failedRules(result.rule_results).map((rule) => ({ rule: ruleLabel(rule), reason: rule.reason })),
              language: body.language,
            },
          );
        } else if (fileKind === "csv") {
          const body = await api.submitPayments(file, onProgress);
          acknowledge();
          update(vendorMessageId, { delivery: "read" });
          update(progressId, { state: "done", finishedAt: Date.now() });
          const rows: PaymentRowSummary[] = body.payments.map((row) => ({
            utr: row.payment.utr,
            payer: row.payment.payer_name,
            amount: row.payment.amount,
            status: row.match.status,
            invoiceNumber: row.match.invoice_number,
            invoiceTotal: row.match.invoice_total,
            amountDue: row.match.amount_due,
            reason: row.match.reason,
          }));
          const next: ChatMessage[] = [{ id: newId(), at: nowIso(), from: "agent", kind: "payment", title: "Payment matching result", rows }];
          for (const row of body.payments) {
            if (row.match.status === "overpaid") {
              const paid = Number(row.match.amount_received);
              const total = Number(row.match.invoice_total ?? 0);
              next.push({
                id: newId(),
                at: nowIso(),
                from: "agent",
                kind: "text",
                language,
                text: say(
                  language,
                  `⚠️ ${row.payment.payer_name} paid more than the balance on ${row.match.invoice_number} (invoice total ${formatINR(total)}, this payment ${formatINR(paid)}). This needs reconciliation; I have not marked it as settled.`,
                  `⚠️ ${row.payment.payer_name} ne ${row.match.invoice_number} ke balance se zyada pay kiya hai (invoice ${formatINR(total)}, payment ${formatINR(paid)}). Isko reconcile karna padega.`,
                  `⚠️ ${row.payment.payer_name} ने ${row.match.invoice_number} की बकाया राशि से ज़्यादा भुगतान किया है। इसका मिलान करना होगा।`,
                ),
              });
            }
            if (row.reminder_id) {
              next.push({
                id: newId(),
                at: nowIso(),
                from: "agent",
                kind: "text",
                language,
                text: say(
                  language,
                  `${formatINR(row.payment.amount)} from ${row.payment.payer_name} was matched against ${row.match.invoice_number}. ${formatINR(row.match.amount_due)} is still due.\nA reminder can be prepared, but I need your approval before sending it.`,
                  `${formatINR(row.payment.amount)} ka payment match hua hai against ${row.match.invoice_number}. ${formatINR(row.match.amount_due)} remaining hai.\nReminder ready kar sakta hoon, lekin bhejne se pehle aapka approval chahiye.`,
                  `${row.match.invoice_number} के लिए ${formatINR(row.payment.amount)} का भुगतान मिला है। ${formatINR(row.match.amount_due)} बाकी है।\nरिमाइंडर भेजने से पहले आपकी मंज़ूरी चाहिए।`,
                ),
              });
              next.push({
                id: newId(),
                at: nowIso(),
                from: "agent",
                kind: "reminder",
                reminderId: row.reminder_id,
                payer: row.payment.payer_name,
                invoiceNumber: row.match.invoice_number,
                amountDue: row.match.amount_due,
              });
            }
          }
          append(...next);
        } else {
          const body = await api.simulateUpload(file, onProgress);
          acknowledge();
          update(vendorMessageId, { delivery: "read" });
          update(progressId, { state: "done", finishedAt: Date.now() });
          setLanguage(body.language);
          append(
            { id: newId(), at: nowIso(), from: "agent", kind: "text", text: `🎙️ “${body.message}”`, language: body.language },
            { id: newId(), at: nowIso(), from: "agent", kind: "text", text: body.reply, language: body.language },
          );
        }
        await refresh();
      } catch (error) {
        update(progressId, { state: "failed", finishedAt: Date.now() });
        update(vendorMessageId, { delivery: "failed" });
        append(failure(error, { type: "file", fileId }));
      } finally {
        setBusy(false);
      }
    },
    [append, failure, language, previews, refresh, update],
  );

  const sendFile = useCallback(
    async (file: File, caption?: string) => {
      if (busy) return;
      const fileKind = fileKindOf(file);
      if (!fileKind) {
        append(failure(new Error(`“${file.name}” is not supported. Send a PDF, JPG, PNG, CSV, or audio file.`), null));
        return;
      }
      const fileId = newId();
      files.current.set(fileId, file);
      filePreviews.current.set(fileId, previews.createPreview(file));
      const id = newId();
      append({ id, at: nowIso(), from: "vendor", kind: "attachment", fileKind, name: file.name, size: file.size, fileId, delivery: "sending", caption });
      await runFile(file, fileId, id);
    },
    [append, busy, failure, previews, runFile],
  );

  const simulatePayment = useCallback(
    async ({ payer, amount, invoiceNumber }: { payer: string; amount: string; invoiceNumber: string }) => {
      const utr = `SIM-${Date.now().toString().slice(-8)}`;
      const today = new Date().toISOString().slice(0, 10);
      const escape = (value: string) => `"${value.replace(/"/g, '""')}"`;
      const csv = [
        "transaction_date,utr,payer_name,amount,narration",
        [today, utr, escape(payer), amount, escape(`Simulated UPI payment for invoice ${invoiceNumber}`)].join(","),
      ].join("\n");
      await sendFile(new File([csv], `upi_payment_${utr}.csv`, { type: "text/csv" }), `Simulated UPI payment · ${formatINR(amount)}`);
    },
    [sendFile],
  );

  // ---------------------------------------------------------------- actions
  const approveInvoice = useCallback(
    async (invoice: InvoiceSummary, overrideReason?: string) => {
      if (!invoice.runId) return;
      const label = `${invoice.invoiceNumber} from ${invoice.supplier}`;
      try {
        if (overrideReason) await actions.overrideRun(invoice.runId, label, overrideReason, true);
        else await actions.approveRun(invoice.runId, label);
        append({
          id: newId(),
          at: nowIso(),
          from: "agent",
          kind: "text",
          language,
          text: say(
            language,
            `✅ Approved. ${invoice.invoiceNumber} from ${invoice.supplier} (${formatINR(invoice.total)}) is posted to the ledger and recorded in the audit trail.`,
            `✅ Approve ho gaya. ${invoice.supplier} ka ${invoice.invoiceNumber} (${formatINR(invoice.total)}) ledger mein post ho gaya hai.`,
            `✅ मंज़ूर। ${invoice.supplier} का ${invoice.invoiceNumber} (${formatINR(invoice.total)}) लेजर में दर्ज हो गया है।`,
          ),
        });
      } catch (error) {
        append(failure(error, null));
        throw error;
      }
    },
    [actions, append, failure, language],
  );

  const rejectInvoice = useCallback(
    async (invoice: InvoiceSummary) => {
      if (!invoice.runId) return;
      await actions.rejectRun(invoice.runId, `${invoice.invoiceNumber} from ${invoice.supplier}`);
      append({
        id: newId(),
        at: nowIso(),
        from: "agent",
        kind: "text",
        language,
        text: say(
          language,
          `Rejected. ${invoice.invoiceNumber} will not be posted. The decision is in the audit trail.`,
          `Reject kar diya. ${invoice.invoiceNumber} post nahi hoga.`,
          `अस्वीकार किया गया। ${invoice.invoiceNumber} दर्ज नहीं होगा।`,
        ),
      });
    },
    [actions, append, language],
  );

  const approveReminder = useCallback(
    async (reminderId: number, payer: string) => {
      try {
        await actions.decideReminder(reminderId, "approve");
        append({
          id: newId(),
          at: nowIso(),
          from: "agent",
          kind: "text",
          language,
          text: say(
            language,
            `✅ Reminder approved for ${payer} and recorded in the audit trail. Delivery to the customer is not connected in this simulator.`,
            `✅ ${payer} ke liye reminder approve ho gaya aur audit trail mein record hua. Simulator se customer ko message nahi jaata.`,
            `✅ ${payer} के लिए रिमाइंडर मंज़ूर हुआ और ऑडिट में दर्ज हुआ। सिम्युलेटर से ग्राहक को संदेश नहीं भेजा जाता।`,
          ),
        });
      } catch (error) {
        append(failure(error, null));
      }
    },
    [actions, append, failure, language],
  );

  const retry = useCallback(
    async (messageId: string) => {
      const message = messages.find((item) => item.id === messageId);
      if (!message || message.kind !== "error" || !message.retry || busy) return;
      setMessages((current) => current.filter((item) => item.id !== messageId));
      if (message.retry.type === "text") {
        const id = newId();
        append({ id, at: nowIso(), from: "vendor", kind: "text", text: message.retry.text, delivery: "sent" });
        await runText(message.retry.text, id);
        return;
      }
      const file = files.current.get(message.retry.fileId);
      if (!file) {
        append(failure(new Error("The original file is no longer in memory. Attach it again."), null));
        return;
      }
      const id = newId();
      append({ id, at: nowIso(), from: "vendor", kind: "attachment", fileKind: fileKindOf(file)!, name: file.name, size: file.size, fileId: message.retry.fileId, delivery: "sending" });
      await runFile(file, message.retry.fileId, id);
    },
    [append, busy, failure, messages, runFile, runText],
  );

  const loadDemo = useCallback(() => {
    setMessages((current) => [...current.filter((message) => !message.demo), ...buildDemoConversation()]);
  }, []);

  const reset = useCallback(() => {
    setMessages([]);
    setFocus(null);
    setLanguage("english");
    setUnread(0);
    files.current.clear();
    filePreviews.current.clear();
    window.sessionStorage.removeItem(STORAGE_KEY);
  }, []);

  const getFilePreview = useCallback((fileId: string | null) => (fileId ? filePreviews.current.get(fileId) ?? null : null), []);

  const value = useMemo<ChatContextValue>(
    () => ({
      messages,
      busy,
      typing,
      unread,
      language,
      focus,
      hasDemo: messages.some((message) => message.demo),
      setFocus,
      sendText,
      sendFile,
      simulatePayment,
      approveInvoice,
      rejectInvoice,
      approveReminder,
      exportToTally,
      retry,
      loadDemo,
      reset,
      setViewing,
      getFilePreview,
      isActionPending: actions.isPending,
    }),
    [messages, busy, typing, unread, language, focus, sendText, sendFile, simulatePayment, approveInvoice, rejectInvoice, approveReminder, exportToTally, retry, loadDemo, reset, setViewing, getFilePreview, actions.isPending],
  );

  return <ChatContext.Provider value={value}>{children}</ChatContext.Provider>;
}

export function useChat(): ChatContextValue {
  const context = useContext(ChatContext);
  if (!context) throw new Error("useChat must be used inside ChatProvider");
  return context;
}
