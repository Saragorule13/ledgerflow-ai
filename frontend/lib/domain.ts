/**
 * Pure derivations over backend data. Nothing here invents records: every
 * value is computed from rows returned by the API.
 */
import type {
  ApprovalRun,
  AuditEvent,
  InboxMessage,
  InvoiceCandidate,
  LedgerInvoice,
  Payment,
  ReminderApproval,
  RuleResult,
  RunStatus,
} from "./api";
import { fromPaise, toNumber, toPaise } from "./format";

export type Tone = "success" | "warning" | "danger" | "info" | "neutral" | "primary";

export type StatusMeta = { label: string; tone: Tone; hint?: string };

// ---------------------------------------------------------------------------
// Status vocabulary
// ---------------------------------------------------------------------------

const STATUS_META: Record<string, StatusMeta> = {
  needs_approval: { label: "Needs approval", tone: "warning" },
  held: { label: "Held", tone: "warning", hint: "Blocked by validation rules" },
  posted: { label: "Posted", tone: "success" },
  rejected: { label: "Rejected", tone: "danger" },
  archived: { label: "Archived", tone: "neutral" },
  duplicate: { label: "Duplicate", tone: "neutral" },
  matched: { label: "Matched", tone: "success" },
  partial: { label: "Partial", tone: "warning" },
  overpaid: { label: "Overpaid", tone: "warning", hint: "Needs reconciliation" },
  unmatched: { label: "Unmatched", tone: "neutral" },
  needs_clarification: { label: "Needs clarification", tone: "info" },
  reminder_pending: { label: "Reminder pending", tone: "warning" },
  sent: { label: "Sent", tone: "success" },
  delivery_failed: { label: "Delivery failed", tone: "danger" },
  superseded: { label: "Superseded", tone: "neutral" },
  approved: { label: "Approved", tone: "success" },
  queued: { label: "Queued", tone: "info" },
  processed: { label: "Processed", tone: "success" },
  replied: { label: "Replied", tone: "success" },
  onboarding: { label: "Onboarding", tone: "info" },
  onboarded: { label: "Onboarded", tone: "success" },
  held_unknown_sender: { label: "Unknown sender", tone: "warning" },
  waiting_for_access_token: { label: "Waiting for token", tone: "warning" },
  failed: { label: "Failed", tone: "danger" },
  pass: { label: "Passed", tone: "success" },
  hold: { label: "Needs review", tone: "warning" },
  not_found: { label: "Not found", tone: "warning" },
};

export function statusMeta(status: string | null | undefined): StatusMeta {
  if (!status) return { label: "Unknown", tone: "neutral" };
  return STATUS_META[status] ?? { label: status.replace(/_/g, " "), tone: "neutral" };
}

// ---------------------------------------------------------------------------
// Invoice candidates
// ---------------------------------------------------------------------------

export function supplierName(candidate: InvoiceCandidate | null | undefined): string {
  return candidate?.supplier_name || candidate?.supplier || "Unknown supplier";
}

export function supplierGstin(candidate: InvoiceCandidate | null | undefined): string | null {
  return candidate?.supplier_gstin || candidate?.gstin || null;
}

export function sourceLabel(candidate: InvoiceCandidate | null | undefined): string {
  switch (candidate?.source) {
    case "sie":
      return "SIE extraction";
    case "fake_fixture":
      return "Demo fixture";
    case "manual":
      return "Manual entry";
    default:
      return candidate?.source ? String(candidate.source) : "Unknown source";
  }
}

export function channelLabel(run: Pick<ApprovalRun, "sender_id">): string {
  return run.sender_id ? "WhatsApp" : "Dashboard upload";
}

// ---------------------------------------------------------------------------
// Rules
// ---------------------------------------------------------------------------

export type RuleGroupKey = "totals" | "gst" | "hsn" | "confidence" | "duplicate" | "vendor";

const RULE_INFO: Record<string, { label: string; group: RuleGroupKey }> = {
  invoice_totals: { label: "Invoice totals", group: "totals" },
  gstin_format: { label: "GSTIN format", group: "gst" },
  gstr_2b_presence: { label: "GSTR-2B presence", group: "gst" },
  blocked_category: { label: "Blocked ITC category", group: "gst" },
  hsn_validation: { label: "HSN and tax rate", group: "hsn" },
  hsn_prediction: { label: "HSN description match", group: "hsn" },
  extraction_confidence: { label: "Extraction confidence", group: "confidence" },
  duplicate_invoice: { label: "Duplicate detection", group: "duplicate" },
  ocr_evidence: { label: "Document evidence (OCR)", group: "confidence" },
};

export const RULE_GROUPS: { key: RuleGroupKey; label: string; description: string }[] = [
  { key: "totals", label: "Invoice totals", description: "Line items, tax, and total reconcile" },
  { key: "gst", label: "GST validation", description: "GSTIN, GSTR-2B, and ITC category" },
  { key: "hsn", label: "HSN match", description: "HSN codes and tax rates" },
  { key: "confidence", label: "Extraction confidence", description: "Model confidence and OCR evidence" },
  { key: "duplicate", label: "Duplicate detection", description: "Same supplier and invoice number" },
  { key: "vendor", label: "Vendor match", description: "Supplier matched to a known party" },
];

export function isRulePassing(rule: RuleResult): boolean {
  return rule.status === "pass" || rule.status === "matched";
}

export function ruleLabel(rule: RuleResult): string {
  if (!rule.rule_name) return "Vendor match";
  return RULE_INFO[rule.rule_name]?.label ?? rule.rule_name.replace(/_/g, " ");
}

export function ruleGroup(rule: RuleResult): RuleGroupKey {
  if (!rule.rule_name) return "vendor";
  return RULE_INFO[rule.rule_name]?.group ?? "gst";
}

export type RuleGroupSummary = {
  key: RuleGroupKey;
  label: string;
  description: string;
  state: "pass" | "hold" | "not_run";
  rules: RuleResult[];
};

export function summarizeRules(rules: RuleResult[] | null | undefined): RuleGroupSummary[] {
  const list = rules ?? [];
  return RULE_GROUPS.map((group) => {
    const members = list.filter((rule) => ruleGroup(rule) === group.key);
    const state: RuleGroupSummary["state"] =
      members.length === 0 ? "not_run" : members.every(isRulePassing) ? "pass" : "hold";
    return { ...group, state, rules: members };
  });
}

export function ruleCounts(rules: RuleResult[] | null | undefined): { passed: number; total: number } {
  const list = rules ?? [];
  return { passed: list.filter(isRulePassing).length, total: list.length };
}

export function failedRules(rules: RuleResult[] | null | undefined): RuleResult[] {
  return (rules ?? []).filter((rule) => !isRulePassing(rule));
}

// ---------------------------------------------------------------------------
// Payments
// ---------------------------------------------------------------------------

export type PaymentState = "matched" | "partial" | "overpaid" | "unmatched" | "needs_clarification";

export type PaymentView = Payment & {
  state: PaymentState;
  /** Paid against the invoice up to and including this payment. */
  paidToDate: number;
  remaining: number | null;
  excess: number;
};

const SETTLING_STATES = new Set(["matched", "partial", "overpaid"]);

/**
 * Recompute each payment's position against its invoice in time order.
 * Older backend rows labelled an overpayment as "matched"; the cumulative
 * calculation surfaces those as overpaid instead of "fully settled".
 */
export function derivePayments(payments: Payment[]): PaymentView[] {
  const ordered = [...payments].sort(
    (a, b) => new Date(a.created_at).getTime() - new Date(b.created_at).getTime() || a.payment_id - b.payment_id,
  );
  const paidByInvoice = new Map<string, number>();
  const views = new Map<number, PaymentView>();

  for (const payment of ordered) {
    const invoiceKey = payment.matched_invoice_number?.toUpperCase();
    const totalPaise = payment.invoice_total === null ? null : toPaise(payment.invoice_total);
    if (!invoiceKey || !SETTLING_STATES.has(payment.match_status) || totalPaise === null) {
      const state = (payment.match_status === "needs_clarification" ? "needs_clarification" : "unmatched") as PaymentState;
      views.set(payment.payment_id, { ...payment, state, paidToDate: 0, remaining: null, excess: 0 });
      continue;
    }
    const before = paidByInvoice.get(invoiceKey) ?? 0;
    const after = before + toPaise(payment.amount);
    paidByInvoice.set(invoiceKey, after);
    const excessPaise = Math.max(after - totalPaise, 0) - Math.max(before - totalPaise, 0);
    const remainingPaise = Math.max(totalPaise - after, 0);
    const state: PaymentState = excessPaise > 0 ? "overpaid" : remainingPaise > 0 ? "partial" : "matched";
    views.set(payment.payment_id, {
      ...payment,
      state,
      paidToDate: fromPaise(after),
      remaining: fromPaise(remainingPaise),
      excess: fromPaise(excessPaise),
    });
  }

  return payments.map((payment) => views.get(payment.payment_id)!);
}

export type InvoiceBalance = { total: number; paid: number; due: number; excess: number };

export function invoiceBalance(invoiceNumber: string, total: unknown, payments: PaymentView[]): InvoiceBalance {
  const key = invoiceNumber.toUpperCase();
  const totalPaise = toPaise(total);
  const paidPaise = payments
    .filter((payment) => payment.matched_invoice_number?.toUpperCase() === key && SETTLING_STATES.has(payment.state))
    .reduce((sum, payment) => sum + toPaise(payment.amount), 0);
  return {
    total: fromPaise(totalPaise),
    paid: fromPaise(paidPaise),
    due: fromPaise(Math.max(totalPaise - paidPaise, 0)),
    excess: fromPaise(Math.max(paidPaise - totalPaise, 0)),
  };
}

/** Outstanding on posted ledger invoices, net of matched payments. */
export function outstandingAmount(invoices: LedgerInvoice[], payments: PaymentView[]): number {
  return invoices
    .filter((invoice) => invoice.status === "posted" && invoice.invoice_number)
    .reduce((sum, invoice) => sum + invoiceBalance(invoice.invoice_number!, invoice.total_amount, payments).due, 0);
}

// ---------------------------------------------------------------------------
// Approval queue
// ---------------------------------------------------------------------------

export type QueueTab = "all" | "needs_approval" | "held" | "partial" | "overpaid" | "rejected" | "posted";

export type QueueItem =
  | {
      key: string;
      kind: "invoice";
      status: RunStatus;
      vendor: string;
      reference: string;
      amount: number | null;
      confidence: number | null;
      rules: { passed: number; total: number };
      source: string;
      channel: string;
      receivedAt: string;
      search: string;
      run: ApprovalRun;
      /** Pending collection reminder for this posted invoice (no payment yet). */
      reminder: ReminderApproval | null;
    }
  | {
      key: string;
      kind: "payment";
      status: PaymentState;
      vendor: string;
      reference: string;
      amount: number | null;
      confidence: null;
      rules: null;
      source: string;
      channel: string;
      receivedAt: string;
      search: string;
      payment: PaymentView;
      reminder: ReminderApproval | null;
    };

export function buildQueueItems(
  runs: ApprovalRun[],
  payments: PaymentView[],
  reminders: ReminderApproval[],
  options: { includeArchived?: boolean } = {},
): QueueItem[] {
  const collectionByInvoice = new Map(
    reminders
      .filter((reminder) => reminder.payment_id === null && reminder.invoice_number && reminder.status === "needs_approval")
      .map((reminder) => [reminder.invoice_number!.toUpperCase(), reminder]),
  );
  const invoiceItems: QueueItem[] = runs
    .filter((run) => options.includeArchived || run.status !== "archived")
    .map((run) => {
      const candidate = run.candidate ?? {};
      const vendor = supplierName(candidate);
      const reference = candidate.invoice_number ?? "No invoice number";
      const collection =
        run.status === "posted" && candidate.invoice_number ? collectionByInvoice.get(candidate.invoice_number.toUpperCase()) ?? null : null;
      return {
        key: `run:${run.run_id}`,
        kind: "invoice" as const,
        status: run.status,
        vendor,
        reference,
        amount: toNumber(candidate.total_amount),
        confidence: typeof candidate.confidence === "number" ? candidate.confidence : null,
        rules: ruleCounts(run.rule_results),
        source: sourceLabel(candidate),
        channel: channelLabel(run),
        receivedAt: run.created_at,
        search: [vendor, reference, supplierGstin(candidate), run.run_id].filter(Boolean).join(" ").toLowerCase(),
        run,
        reminder: collection,
      };
    });

  const reminderByPayment = new Map(
    reminders.filter((reminder) => reminder.payment_id !== null).map((reminder) => [reminder.payment_id, reminder]),
  );
  const paymentItems: QueueItem[] = payments
    .filter((payment) => payment.state === "partial" || payment.state === "overpaid")
    .map((payment) => ({
      key: `payment:${payment.payment_id}`,
      kind: "payment" as const,
      status: payment.state,
      vendor: payment.payer_name,
      reference: payment.matched_invoice_number ?? payment.utr,
      amount: toNumber(payment.amount),
      confidence: null,
      rules: null,
      source: "Payment CSV",
      channel: payment.utr,
      receivedAt: payment.created_at,
      search: [payment.payer_name, payment.utr, payment.matched_invoice_number].filter(Boolean).join(" ").toLowerCase(),
      payment,
      reminder: reminderByPayment.get(payment.payment_id) ?? null,
    }));

  return [...invoiceItems, ...paymentItems];
}

export function matchesTab(item: QueueItem, tab: QueueTab): boolean {
  switch (tab) {
    case "all":
      return true;
    case "needs_approval":
      return item.status === "needs_approval" || item.reminder?.status === "needs_approval";
    case "held":
      return item.kind === "invoice" && item.status === "held";
    case "partial":
      return item.kind === "payment" && item.status === "partial";
    case "overpaid":
      return item.kind === "payment" && item.status === "overpaid";
    case "rejected":
      return item.kind === "invoice" && item.status === "rejected";
    case "posted":
      return item.kind === "invoice" && item.status === "posted";
  }
}

/** Lower number = needs attention sooner. Used for the "status" sort. */
export function statusPriority(item: QueueItem): number {
  const order: Record<string, number> = {
    held: 0,
    needs_approval: 1,
    overpaid: 2,
    partial: 3,
    rejected: 5,
    posted: 6,
  };
  if (item.reminder?.status === "needs_approval") return 1;
  return order[item.status] ?? 4;
}

// ---------------------------------------------------------------------------
// Vendors
// ---------------------------------------------------------------------------

export type VendorSummary = {
  name: string;
  gstin: string | null;
  invoices: number;
  pending: number;
  held: number;
  posted: number;
  postedTotal: number;
  paid: number;
  lastActivity: string;
  whatsapp: string | null;
};

export function buildVendors(
  runs: ApprovalRun[],
  payments: PaymentView[],
  contacts: { phone_number: string; party_name: string | null; gstin: string | null }[],
): VendorSummary[] {
  const vendors = new Map<string, VendorSummary>();
  const keyOf = (name: string) => name.trim().toLowerCase();
  const ensure = (name: string, at: string): VendorSummary => {
    const key = keyOf(name);
    let vendor = vendors.get(key);
    if (!vendor) {
      vendor = { name, gstin: null, invoices: 0, pending: 0, held: 0, posted: 0, postedTotal: 0, paid: 0, lastActivity: at, whatsapp: null };
      vendors.set(key, vendor);
    }
    if (new Date(at) > new Date(vendor.lastActivity)) vendor.lastActivity = at;
    return vendor;
  };

  for (const run of runs) {
    if (run.status === "archived") continue;
    const vendor = ensure(supplierName(run.candidate), run.created_at);
    vendor.invoices += 1;
    vendor.gstin = vendor.gstin ?? supplierGstin(run.candidate);
    if (run.status === "needs_approval") vendor.pending += 1;
    if (run.status === "held") vendor.held += 1;
    if (run.status === "posted") {
      vendor.posted += 1;
      vendor.postedTotal += toNumber(run.candidate?.total_amount) ?? 0;
    }
  }
  for (const payment of payments) {
    if (!SETTLING_STATES.has(payment.state)) continue;
    const vendor = ensure(payment.payer_name, payment.created_at);
    vendor.paid += toNumber(payment.amount) ?? 0;
  }
  for (const contact of contacts) {
    if (!contact.party_name) continue;
    const vendor = vendors.get(keyOf(contact.party_name));
    if (vendor) {
      vendor.whatsapp = contact.phone_number;
      vendor.gstin = vendor.gstin ?? contact.gstin;
    }
  }
  return [...vendors.values()].sort((a, b) => new Date(b.lastActivity).getTime() - new Date(a.lastActivity).getTime());
}

// ---------------------------------------------------------------------------
// Activity feed (merged from audit events, runs, payments, and messages)
// ---------------------------------------------------------------------------

export type ActivityCategory = "invoice" | "payment" | "whatsapp" | "approval" | "rejection" | "posting";

export type ActivityItem = {
  id: string;
  at: string;
  title: string;
  detail: string;
  category: ActivityCategory;
  tone: Tone;
  /** Where the record comes from, so derived rows are never mistaken for audit rows. */
  origin: "audit_events" | "approval_runs" | "payments" | "whatsapp_messages";
  actor: string;
  status: string;
  runId: string | null;
  href: string | null;
  payload: Record<string, unknown> | null;
};

const AUDIT_EVENT_META: Record<string, { title: string; category: ActivityCategory; tone: Tone; status: string }> = {
  invoice_posted: { title: "Invoice posted to ledger", category: "posting", tone: "success", status: "posted" },
  invoice_rejected: { title: "Invoice rejected", category: "rejection", tone: "danger", status: "rejected" },
  invoice_archived: { title: "Demo invoice archived", category: "invoice", tone: "neutral", status: "archived" },
  invoice_hold_overridden: { title: "Hold overridden", category: "approval", tone: "warning", status: "needs_approval" },
  reminder_approved: { title: "Reminder approved", category: "approval", tone: "success", status: "approved" },
  reminder_rejected: { title: "Reminder rejected", category: "rejection", tone: "danger", status: "rejected" },
  tally_export_created: { title: "Exported to TallyPrime", category: "posting", tone: "success", status: "processed" },
  reminder_drafted: { title: "Payment reminder drafted", category: "payment", tone: "info", status: "needs_approval" },
  reminder_sent: { title: "Payment reminder sent", category: "payment", tone: "success", status: "sent" },
  reminder_delivery_failed: { title: "Reminder delivery failed", category: "payment", tone: "danger", status: "failed" },
  reminder_superseded: { title: "Reminder replaced by a newer amount", category: "payment", tone: "neutral", status: "superseded" },
  tally_settings_updated: { title: "TallyPrime mapping updated", category: "approval", tone: "info", status: "processed" },
};

function runHref(runId: string): string | null {
  if (runId.startsWith("reminder-")) return "/payments";
  if (runId.startsWith("payment-")) return "/payments";
  if (runId === "tally-settings") return "/settings#tally";
  return `/invoices/${encodeURIComponent(runId)}`;
}

export function buildActivity(input: {
  audit: AuditEvent[];
  runs: ApprovalRun[];
  payments: PaymentView[];
  inbox: InboxMessage[];
}): ActivityItem[] {
  const runById = new Map(input.runs.map((run) => [run.run_id, run]));
  const items: ActivityItem[] = [];

  for (const event of input.audit) {
    const meta = AUDIT_EVENT_META[event.event_type] ?? {
      title: event.event_type.replace(/_/g, " "),
      category: "invoice" as const,
      tone: "neutral" as const,
      status: "recorded",
    };
    const run = runById.get(event.run_id);
    const reference = run ? `${supplierName(run.candidate)} · ${run.candidate?.invoice_number ?? "—"}` : event.run_id;
    const actor = typeof event.payload?.actor === "string" ? event.payload.actor : "system";
    items.push({
      id: `audit:${event.id}`,
      at: event.created_at,
      title: meta.title,
      detail: reference,
      category: meta.category,
      tone: meta.tone,
      origin: "audit_events",
      actor: actor.replace(/_/g, " "),
      status: meta.status,
      runId: event.run_id,
      href: runHref(event.run_id),
      payload: event.payload,
    });
  }

  for (const run of input.runs) {
    if (run.status === "archived") continue;
    items.push({
      id: `run:${run.run_id}`,
      at: run.created_at,
      title: run.status === "held" ? "Invoice received and held" : "Invoice received",
      detail: `${supplierName(run.candidate)} · ${run.candidate?.invoice_number ?? "—"}`,
      category: "invoice",
      tone: run.status === "held" ? "warning" : "info",
      origin: "approval_runs",
      actor: run.sender_id ? "whatsapp" : "dashboard upload",
      status: run.status,
      runId: run.run_id,
      href: runHref(run.run_id),
      payload: null,
    });
  }

  for (const payment of input.payments) {
    const meta = statusMeta(payment.state);
    items.push({
      id: `payment:${payment.payment_id}`,
      at: payment.created_at,
      title: `Payment ${meta.label.toLowerCase()}`,
      detail: `${payment.payer_name} · ${payment.matched_invoice_number ?? payment.utr}`,
      category: "payment",
      tone: meta.tone,
      origin: "payments",
      actor: "payment csv",
      status: payment.state,
      runId: payment.reminder_id ? `reminder-${payment.reminder_id}` : null,
      href: "/payments",
      payload: null,
    });
  }

  for (const message of input.inbox) {
    const meta = statusMeta(message.processing_status);
    items.push({
      id: `wa:${message.message_id}`,
      at: message.received_at,
      title: `WhatsApp ${message.message_type} received`,
      detail: meta.label,
      category: "whatsapp",
      tone: meta.tone,
      origin: "whatsapp_messages",
      actor: "whatsapp",
      status: message.processing_status ?? "received",
      runId: message.run_id ?? null,
      href: "/inbox",
      payload: null,
    });
  }

  return items.sort((a, b) => new Date(b.at).getTime() - new Date(a.at).getTime());
}

// ---------------------------------------------------------------------------
// Charts
// ---------------------------------------------------------------------------

export type DayBucket = { date: string; label: string; posted: number; pending: number; held: number; rejected: number };

export function runsByDay(runs: ApprovalRun[], days = 14, now = new Date()): DayBucket[] {
  const buckets: DayBucket[] = [];
  const start = new Date(now);
  start.setHours(0, 0, 0, 0);
  start.setDate(start.getDate() - (days - 1));
  const index = new Map<string, DayBucket>();
  for (let offset = 0; offset < days; offset += 1) {
    const day = new Date(start);
    day.setDate(start.getDate() + offset);
    const key = day.toDateString();
    const bucket = {
      date: day.toISOString(),
      label: day.toLocaleDateString("en-IN", { day: "numeric", month: "short" }),
      posted: 0,
      pending: 0,
      held: 0,
      rejected: 0,
    };
    buckets.push(bucket);
    index.set(key, bucket);
  }
  for (const run of runs) {
    if (run.status === "archived") continue;
    const bucket = index.get(new Date(run.created_at).toDateString());
    if (!bucket) continue;
    if (run.status === "posted") bucket.posted += 1;
    else if (run.status === "held") bucket.held += 1;
    else if (run.status === "rejected") bucket.rejected += 1;
    else bucket.pending += 1;
  }
  return buckets;
}
