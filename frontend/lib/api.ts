/**
 * Single API client for the LedgerFlow backend.
 *
 * Every request goes through the Next.js `/backend` rewrite (see
 * next.config.ts), so no backend host or credential lives in browser code.
 * Errors are normalised into ApiError so screens can tell "backend down"
 * apart from "request rejected".
 */

export const API_BASE = "/backend";

// ---------------------------------------------------------------------------
// Domain types (mirror the FastAPI response shapes in src/infer)
// ---------------------------------------------------------------------------

export type RunStatus = "needs_approval" | "held" | "posted" | "rejected" | "archived";

export type LineItem = {
  description: string;
  quantity: string;
  unit_price: string;
  tax_rate: string;
  hsn_code?: string | null;
  confidence: number;
};

/** Extracted invoice. Older fixture runs use `supplier` and omit line items. */
export type InvoiceCandidate = {
  supplier_name?: string;
  supplier?: string;
  supplier_gstin?: string | null;
  gstin?: string | null;
  invoice_number?: string;
  invoice_date?: string | null;
  currency?: string;
  subtotal?: string;
  discount_amount?: string;
  freight_amount?: string;
  other_charges_amount?: string;
  cess_amount?: string;
  tax_amount?: string;
  total_amount?: string;
  place_of_supply?: string | null;
  reverse_charge?: boolean;
  line_items?: LineItem[];
  confidence?: number;
  source?: "sie" | "fake_fixture" | "manual" | string;
};

export type HsnCandidate = { code: string; description: string; score: number; source?: string };
export type PartyCandidate = { name: string; score: number };

/** Rule output. The party-match result has no `rule_name`. */
export type RuleResult = {
  rule_name?: string;
  status: string;
  reason: string;
  matches?: HsnCandidate[];
  matched_party?: string | null;
  candidates?: PartyCandidate[];
};

export type ApprovalRun = {
  run_id: string;
  status: RunStatus;
  candidate: InvoiceCandidate;
  rule_results: RuleResult[];
  sender_id: string | null;
  created_at: string;
  approved_at?: string | null;
};

/** Result of TALLY_AUTO_EXPORT on approval: a file, a skip, or blockers. */
export type AutoExportResult = {
  status?: "skipped" | "blocked";
  reason?: string;
  blockers?: string[];
  exports?: TallyExport[];
  export_id?: number;
  file_name?: string;
  size_bytes?: number;
  sha256?: string;
};

export type ApproveRunResult = {
  run_id: string;
  status: string;
  candidate?: InvoiceCandidate;
  auto_export: AutoExportResult | null;
};

export type AuditEvent = {
  id: number;
  run_id: string;
  event_type: string;
  payload: Record<string, unknown>;
  created_at: string;
};

export type LedgerEntry = {
  invoice_id: number;
  invoice_number: string | null;
  total_amount: string | null;
  status: string;
  created_at: string;
};

export type RunDetail = ApprovalRun & {
  ledger_entry: LedgerEntry | null;
  audit_events: AuditEvent[];
};

export type LedgerInvoice = {
  invoice_id: number;
  run_id: string | null;
  invoice_number: string | null;
  invoice_date: string | null;
  total_amount: string | null;
  status: string;
  supplier_name: string | null;
  supplier_gstin: string | null;
  currency: string;
  created_at: string;
};

export type PaymentMatchStatus = "matched" | "partial" | "overpaid" | "unmatched" | "needs_clarification";

export type Payment = {
  payment_id: number;
  transaction_date: string;
  utr: string;
  payer_name: string;
  amount: string;
  narration: string;
  match_status: PaymentMatchStatus | string;
  matched_invoice_number: string | null;
  invoice_total: string | null;
  amount_due: string | null;
  match_reason: string;
  created_at: string;
  reminder_id: number | null;
  reminder_status: string | null;
};

export type InvoiceApproval = ApprovalRun & { kind: "invoice"; next_action: string };

export type ReminderApproval = {
  kind: "payment_reminder";
  reminder_id: number;
  /** Null for collection reminders drafted before any payment arrived. */
  payment_id: number | null;
  invoice_number: string | null;
  message: string;
  status: string;
  created_at: string;
  next_action: string;
  payer_name?: string;
  amount_received?: string;
  amount_due?: string | null;
  invoice_total?: string | null;
  utr?: string | null;
  reminder_type?: "partial_payment" | "collection";
  run_id?: string | null;
  delivery_channel?: string | null;
  delivery_status?: string | null;
  sent_at?: string | null;
};

export type ReminderDelivery = {
  status: "sent" | "partial" | "delivery_failed";
  channel?: "whatsapp" | "simulator";
  channels?: { channel: "whatsapp" | "email"; recipient: string; provider_message_id?: string | null }[];
  recipient?: string | null;
  error?: string;
  failures?: { channel: string; recipient: string; error: string }[];
};

export type ReminderDecision = { status: string; message?: string; invoice_number?: string | null; delivery?: ReminderDelivery; payer_name?: string; amount_due?: string | null };

export type Approval = InvoiceApproval | ReminderApproval;

export type InboxMessage = {
  message_id: string;
  sender_id: string;
  message_type: string;
  media_id?: string | null;
  filename?: string | null;
  text?: string | null;
  route?: string;
  processing_status?: string;
  processing_error?: string | null;
  response_text?: string | null;
  run_id?: string | null;
  received_at: string;
};

export type WhatsAppContact = {
  phone_number: string;
  party_name: string | null;
  gstin: string | null;
  status: string;
};

export type Health = { status: string; database: string };

export type SubmitInvoiceResult = {
  run_id: string;
  status: RunStatus;
  rule_results: RuleResult[];
  party_match?: RuleResult;
  candidate: InvoiceCandidate;
  input?: { filename: string; mime_type: string; source_type: string };
  next_action: string;
};

export type PaymentSubmitRow = {
  payment_id: number;
  payment: { transaction_date: string; utr: string; payer_name: string; amount: string; narration: string };
  match: {
    utr: string;
    status: PaymentMatchStatus;
    invoice_number: string | null;
    invoice_total: string | null;
    amount_received: string;
    amount_due: string | null;
    reason: string;
  };
  reminder_id: number | null;
  next_action: string | null;
};

export type PaymentSubmitResult = { payments: PaymentSubmitRow[] };

export type ChatLanguage = "english" | "hinglish" | "hindi";

export type ChatIntent = "tally_setup" | "onboarding" | "payment_reminder" | "vendor_report" | "period_report" | "mark_paid" | "unmatched_payments" | "payment_status" | "explain_invoice" | "today_activity" | "supplier_context" | "vendor_registration";

export type ChatReply = {
  user_message: string;
  reply: string;
  language: ChatLanguage;
  intent?: ChatIntent;
  data?: Record<string, unknown>;
};

export type SimulatedUploadResult = {
  filename: string;
  message: string;
  reply: string;
  language: ChatLanguage;
  type: "invoice" | "voice";
  result?: SubmitInvoiceResult;
};

// --- TallyPrime Export ------------------------------------------------------

export type TallyFormat = "xml" | "json";

export type MappedValue = { value: string | null; source: "supplier" | "company" | "default" | "missing"; is_default: boolean };

export type TallyMapping = Record<
  | "company_name"
  | "company_gstin"
  | "supplier_ledger"
  | "voucher_type"
  | "purchase_ledger"
  | "cgst_ledger"
  | "sgst_ledger"
  | "igst_ledger"
  | "round_off_ledger"
  | "bank_ledger"
  | "cash_ledger"
  | "discount_ledger"
  | "freight_ledger"
  | "other_charges_ledger"
  | "cess_ledger",
  MappedValue
>;

export type TallyExportSummary = {
  run_id: string;
  invoice_number: string;
  invoice_date: string;
  supplier_name: string;
  supplier_gstin: string | null;
  currency: string;
  subtotal: string;
  discount_amount?: string;
  freight_amount?: string;
  other_charges_amount?: string;
  cess_amount?: string;
  tax_amount: string;
  total_amount: string;
  place_of_supply?: string;
  reverse_charge?: boolean;
  voucher_type: string;
  tax_mode: "intra_state" | "inter_state";
  company_name: string | null;
  inventory_mode?: boolean;
  inventory_items?: { description: string; stock_item_name: string; unit: string; godown: string; quantity: string; amount: string }[];
  unmapped_items?: string[];
  ledger_entries: { ledger: string; role: string; debit: string | null; credit: string | null }[];
  line_items: { description: string; hsn_code: string | null; quantity: string; unit_price: string; tax_rate: string; amount: string }[];
  mapping: TallyMapping;
  defaults_used: string[];
  experimental: boolean;
  debit_note?: boolean;
  reason?: string;
  reversal_of?: string;
  payment_id?: number;
  utr?: string;
  payer_name?: string;
  payment_date?: string;
  amount?: string;
  match_status?: string;
  matched_invoice_number?: string | null;
  bank_ledger?: string;
  party_ledger?: string;
  bill_type?: string;
};

export type TallyExport = {
  export_id: number;
  /** Null for Payment and Debit Note exports, which are not approval runs. */
  run_id: string | null;
  invoice_number: string;
  format: TallyFormat;
  file_name: string;
  mime_type: "application/xml" | "application/json";
  size_bytes: number;
  sha256: string;
  summary: TallyExportSummary;
  created_by: string;
  created_at: string;
  download_url: string;
  source_type?: "invoice" | "payment" | "debit_note";
  source_id?: string;
  warnings?: string[];
};

export type TallyPreview = {
  run_id: string;
  format: TallyFormat;
  eligible: boolean;
  blockers: string[];
  warnings: string[];
  mapping: TallyMapping;
  preview: { file_name: string; size_bytes: number; summary: TallyExportSummary } | null;
  exports: TallyExport[];
};

export type TallyPaymentPreview = {
  payment_id: number;
  format: TallyFormat;
  eligible: boolean;
  blockers: string[];
  warnings: string[];
  mapping: TallyMapping;
  preview: { file_name: string; size_bytes: number; sha256: string; summary: TallyExportSummary } | null;
};

export type TallyDebitNotePreview = {
  run_id: string;
  format: TallyFormat;
  eligible: boolean;
  blockers: string[];
  warnings: string[];
  mapping: TallyMapping;
  preview: { file_name: string; size_bytes: number; sha256: string; summary: TallyExportSummary } | null;
};

export type TallyBatchExport = {
  batch_export_id: number;
  format: TallyFormat;
  file_name: string;
  mime_type: string;
  size_bytes: number;
  sha256: string;
  run_ids: string[];
  summary: Record<string, unknown> & { vouchers?: number; skipped?: unknown[] };
  created_at: string;
  download_url: string;
};

export type TallyBatchCreateResult = TallyBatchExport & {
  exported: { run_id: string; invoice_number: string; total_amount: string; voucher_type: string; inventory_mode: boolean; warnings: string[] }[];
  skipped: { run_id: string; invoice_number?: string; reason: string; export_id?: number; batch_export_id?: number }[];
  warnings: string[];
};

export type TallyStockItem = {
  id: number;
  supplier_key: string;
  item_key: string;
  description: string | null;
  stock_item_name: string;
  unit: string;
  godown: string;
  hsn_code: string | null;
};

export type TallySettings = {
  company_name: string | null;
  company_gstin: string | null;
  voucher_type: string | null;
  purchase_ledger: string | null;
  cgst_ledger: string | null;
  sgst_ledger: string | null;
  igst_ledger: string | null;
  round_off_ledger: string | null;
  bank_ledger: string | null;
  cash_ledger: string | null;
  discount_ledger: string | null;
  freight_ledger: string | null;
  other_charges_ledger: string | null;
  cess_ledger: string | null;
  updated_at: string | null;
};

export type TallySupplierLedger = { supplier_key: string; supplier_name: string; supplier_ledger: string; purchase_ledger: string | null; updated_at: string };

// --- Vendor reports --------------------------------------------------------

export type ReportPeriod = "weekly" | "monthly" | "yearly";

export type VendorReportPeriod = {
  key: ReportPeriod;
  label: string;
  start: string;
  end: string;
  fy: string | null;
};

export type VendorReportTotals = {
  invoice_count: number;
  purchase_total: string;
  taxable_value: string;
  tax_amount: string;
  cess_amount: string;
  payments_received: string;
  payment_count: number;
  unmatched_payments: number;
  unmatched_amount: string;
  outstanding: string;
  open_invoices: number;
  overdue_amount: string;
  overdue_invoices: number;
  held: number;
  pending: number;
};

export type VendorReportGst = {
  cgst: string;
  sgst: string;
  igst: string;
  unclassified: string;
};

export type VendorReportAgeing = {
  current_0_30: string;
  days_31_60: string;
  days_61_90: string;
  days_90_plus: string;
};

export type VendorReportRow = {
  key: string;
  name: string;
  gstin: string | null;
  invoice_count: number;
  purchase_total: string;
  taxable_value: string;
  tax_amount: string;
  cess_amount: string;
  payments_received: string;
  payment_count: number;
  unmatched_payments: number;
  outstanding: string;
  due_invoices: number;
  oldest_due_days: number;
  held: number;
  pending: number;
  pending_value: string;
  last_activity: string | null;
};

export type VendorReport = {
  period: VendorReportPeriod;
  as_of: string;
  generated_at: string;
  totals: VendorReportTotals;
  gst: VendorReportGst;
  ageing: VendorReportAgeing;
  vendors: VendorReportRow[];
  warnings: string[];
  payables?: PayablesReport;
};

export type PayableBill = {
  invoice_id: number;
  invoice_number: string;
  supplier_key: string;
  supplier_name: string;
  supplier_gstin: string | null;
  invoice_date: string;
  due_date: string;
  credit_days: number;
  total_amount: string;
  amount_paid: string;
  balance: string;
  status: "unpaid" | "partial" | "paid";
  days_overdue: number;
  overdue: boolean;
};

export type PayableVendor = {
  key: string;
  name: string;
  gstin: string | null;
  invoice_count: number;
  billed: string;
  paid: string;
  outstanding: string;
  overdue_amount: string;
  open_invoices: number;
  oldest_due_days: number;
  next_due_date: string | null;
};

export type PayablesReport = {
  as_of: string;
  generated_at: string;
  totals: {
    invoice_count: number;
    billed: string;
    paid: string;
    outstanding: string;
    overdue_amount: string;
    overdue_invoices: number;
    open_invoices: number;
    not_due: string;
  };
  ageing: {
    not_due: string;
    days_1_30: string;
    days_31_60: string;
    days_61_90: string;
    days_90_plus: string;
  };
  vendors: PayableVendor[];
  bills: PayableBill[];
  credit_terms: { supplier_key: string; supplier_name: string; credit_days: number; updated_at: string }[];
};

export type VendorPayment = {
  vendor_payment_id: number;
  payment_date: string;
  supplier_key: string;
  supplier_name: string;
  amount: string;
  mode: "cash" | "bank" | "upi" | "cheque" | "other";
  reference: string | null;
  narration: string;
  source: string;
  created_by: string;
  created_at: string;
  allocations: { invoice_id: number; invoice_number: string | null; amount: string }[];
  allocated: string;
  on_account: string;
};

export type VendorPaymentPreview = {
  vendor_payment_id: number;
  format: TallyFormat;
  eligible: boolean;
  blockers: string[];
  warnings: string[];
  mapping: TallyMapping;
  preview: { file_name: string; size_bytes: number; sha256: string; summary: TallyExportSummary } | null;
};

export type PrivacyStatus = {
  mode: "balanced" | "strict" | "off";
  encryption_enabled: boolean;
  key_version: string;
  media_retention_days: number;
  message_retention_days: number;
  audit_retention_days: number;
  dlp_enabled: boolean;
  audit_chain: {
    valid: boolean;
    checked?: number;
    legacy?: number;
    first_invalid?: number | null;
    error?: string;
  };
};

/** Browser URL for a stored export file (through the /backend proxy). */
export function tallyDownloadUrl(exportId: number): string {
  return `${API_BASE}/tally-exports/${exportId}/download`;
}

/** Browser URL for a stored multi-voucher batch file. */
export function tallyBatchDownloadUrl(batchId: number): string {
  return `${API_BASE}/tally-exports/batch/${batchId}/download`;
}

// ---------------------------------------------------------------------------
// Errors
// ---------------------------------------------------------------------------

export class ApiError extends Error {
  /** `network` means the backend could not be reached at all. */
  readonly kind: "network" | "http";
  readonly status: number;
  /** Structured `detail` from FastAPI, e.g. export blockers. */
  readonly detail: unknown;

  constructor(kind: "network" | "http", status: number, message: string, detail: unknown = null) {
    super(message);
    this.name = "ApiError";
    this.kind = kind;
    this.status = status;
    this.detail = detail;
  }

  /** Reasons the backend refused a TallyPrime export (HTTP 409). */
  get blockers(): string[] {
    const detail = this.detail as { blockers?: unknown } | null;
    return Array.isArray(detail?.blockers) ? detail!.blockers.map(String) : [];
  }

  get backendUnavailable(): boolean {
    // The Next.js proxy answers 500/502/504 when FastAPI is not running.
    return this.kind === "network" || (this.status >= 502 && this.status <= 504);
  }
}

export const BACKEND_UNAVAILABLE = "Backend unavailable. Start the FastAPI server on port 8000 and try again.";

function rawDetail(body: unknown): unknown {
  return body && typeof body === "object" && "detail" in body ? (body as { detail: unknown }).detail : null;
}

function detailFrom(body: unknown, fallback: string): string {
  if (body && typeof body === "object" && "detail" in body) {
    const detail = (body as { detail: unknown }).detail;
    if (typeof detail === "string") return detail;
    if (detail && typeof detail === "object" && "message" in detail) return String((detail as { message: unknown }).message);
    if (Array.isArray(detail)) {
      return detail
        .map((item) => (item && typeof item === "object" && "msg" in item ? String((item as { msg: unknown }).msg) : String(item)))
        .join("; ");
    }
  }
  return fallback;
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.backendUnavailable ? BACKEND_UNAVAILABLE : error.message;
  if (error instanceof Error) return error.message;
  return "Something went wrong.";
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, { cache: "no-store", ...init });
  } catch {
    throw new ApiError("network", 0, BACKEND_UNAVAILABLE);
  }
  const text = await response.text();
  let body: unknown = null;
  if (text) {
    try {
      body = JSON.parse(text);
    } catch {
      body = null;
    }
  }
  if (!response.ok) {
    const fallback = response.status >= 500 ? `Server error (HTTP ${response.status}).` : `Request failed (HTTP ${response.status}).`;
    throw new ApiError("http", response.status, detailFrom(body, fallback), rawDetail(body));
  }
  return body as T;
}

const putJson = <T>(path: string, payload: unknown) =>
  request<T>(path, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });

const postJson = <T>(path: string, payload?: unknown) =>
  request<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: payload === undefined ? undefined : JSON.stringify(payload),
  });

/**
 * Multipart upload with progress. fetch() cannot report upload progress,
 * so this uses XMLHttpRequest and resolves with the parsed JSON body.
 */
export function uploadFile<T>(
  path: string,
  file: File,
  onProgress?: (fraction: number) => void,
  signal?: AbortSignal,
): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${API_BASE}${path}`);
    xhr.responseType = "text";
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable && onProgress) onProgress(event.loaded / event.total);
    };
    xhr.upload.onload = () => onProgress?.(1);
    xhr.onerror = () => reject(new ApiError("network", 0, BACKEND_UNAVAILABLE));
    xhr.onabort = () => reject(new ApiError("network", 0, "Upload cancelled."));
    xhr.onload = () => {
      let body: unknown = null;
      try {
        body = xhr.responseText ? JSON.parse(xhr.responseText) : null;
      } catch {
        body = null;
      }
      if (xhr.status >= 200 && xhr.status < 300) {
        resolve(body as T);
        return;
      }
      const fallback = xhr.status >= 500 ? `Server error (HTTP ${xhr.status}).` : `Upload failed (HTTP ${xhr.status}).`;
      reject(new ApiError("http", xhr.status, detailFrom(body, fallback), rawDetail(body)));
    };
    signal?.addEventListener("abort", () => xhr.abort());
    const form = new FormData();
    form.append("file", file);
    xhr.send(form);
  });
}

// ---------------------------------------------------------------------------
// Endpoints
// ---------------------------------------------------------------------------

export type ZohoMappingSettings = {
  purchase_account_id: string | null;
  purchase_account_name: string | null;
  freight_account_id: string | null;
  other_charges_account_id: string | null;
  cess_account_id: string | null;
  tax_map: Record<string, { tax_id: string; name?: string | null }>;
  company_gstin: string | null;
  updated_at: string | null;
};

export type ZohoOrganization = {
  organization_id: string;
  organization_name: string;
};

export type ZohoStatus = {
  configured: boolean;
  encryption_ready: boolean;
  connected: boolean;
  connection_status: "connected" | "needs_reauth" | "disconnected";
  data_center: string;
  missing_env: string[];
  config_error: string | null;
  organization_id: string | null;
  organization_name: string | null;
  organizations: ZohoOrganization[];
  token_expires_at: string | null;
  last_error: string | null;
  scopes: string[];
  settings: ZohoMappingSettings;
};

export type ZohoAccount = {
  account_id: string;
  account_name: string;
  account_type: string;
  is_active: boolean;
};

export type ZohoTax = {
  tax_id: string;
  tax_name: string;
  tax_percentage: number | null;
  tax_type: string;
};

export type ZohoMasters = { accounts: ZohoAccount[]; taxes: ZohoTax[] };

export type ZohoVendorCandidate = {
  contact_id: string;
  contact_name: string;
  gst_no: string | null;
};

export type ZohoVendorInfo = {
  status: "linked" | "existing" | "new" | "created" | "ambiguous" | string;
  contact_id: string | null;
  contact_name: string | null;
  supplier_name: string;
  gst_no: string | null;
  candidates?: ZohoVendorCandidate[];
};

export type ZohoBillPreviewSummary = {
  bill_number: string;
  reference_number: string;
  date: string;
  due_date: string | null;
  vendor_id: string | null;
  vendor_name: string | null;
  vendor_status: string | null;
  place_of_supply: string;
  line_count: number;
  subtotal: string;
  discount: string;
  freight: string;
  other_charges: string;
  cess: string;
  tax_total: string;
  round_off: string;
  total: string;
  tax_rate_keys: string[];
  demo_non_gst?: boolean;
};

export type ZohoPush = {
  push_id: number;
  run_id: string;
  organization_id: string;
  zoho_bill_id: string | null;
  bill_number: string | null;
  status: "created" | "failed";
  error: string | null;
  request_summary: Record<string, unknown>;
  response_summary: Record<string, unknown>;
  created_by: string;
  created_at: string;
  bill_url?: string | null;
  duplicate?: boolean;
};

export type ZohoBillPreview = {
  run_id: string;
  configured: boolean;
  encryption_ready: boolean;
  connected: boolean;
  organization_id: string | null;
  organization_name: string | null;
  data_center: string | null;
  eligible: boolean;
  blockers: string[];
  warnings: string[];
  preview: ZohoBillPreviewSummary | null;
  vendor: ZohoVendorInfo | null;
  existing_push: ZohoPush | null;
  pushes: ZohoPush[];
};

export type ZohoPushResult = {
  run_id: string;
  status: "created";
  reconciled?: boolean;
  demo_mode?: boolean;
  demo_non_gst?: boolean;
  push: ZohoPush;
  bill_url: string | null;
  preview: ZohoBillPreviewSummary;
};

export const api = {
  health: () => request<Health>("/health"),
  pendingApprovals: () => request<{ approvals: Approval[] }>("/approvals/pending").then((body) => body.approvals ?? []),
  runs: (limit = 500) => request<{ runs: ApprovalRun[] }>(`/runs?limit=${limit}`).then((body) => body.runs ?? []),
  run: (runId: string) => request<RunDetail>(`/runs/${encodeURIComponent(runId)}`),
  invoices: () => request<{ invoices: LedgerInvoice[] }>("/invoices").then((body) => body.invoices ?? []),
  payments: () => request<{ payments: Payment[] }>("/payments").then((body) => body.payments ?? []),
  auditEvents: () => request<{ events: AuditEvent[] }>("/audit-events").then((body) => body.events ?? []),
  inbox: () => request<{ messages: InboxMessage[] }>("/dev/whatsapp/inbox").then((body) => body.messages ?? []),
  contacts: () => request<{ contacts: WhatsAppContact[] }>("/dev/whatsapp/contacts").then((body) => body.contacts ?? []),

  approveRun: (runId: string) => postJson<ApproveRunResult>(`/runs/${encodeURIComponent(runId)}/approve`),
  rejectRun: (runId: string) => postJson<{ run_id: string; status: string }>(`/runs/${encodeURIComponent(runId)}/reject`),
  overrideRun: (runId: string, reason: string) =>
    postJson<{ run_id: string; status: string }>(`/runs/${encodeURIComponent(runId)}/override`, { reason }),
  approveReminder: (reminderId: number) => postJson<ReminderDecision>(`/reminders/${reminderId}/approve`),
  rejectReminder: (reminderId: number) => postJson<ReminderDecision>(`/reminders/${reminderId}/reject`),
  archiveDemoRuns: () => postJson<{ archived_count: number; message: string }>("/dev/approvals/archive-demo"),

  submitInvoice: (file: File, onProgress?: (fraction: number) => void) =>
    uploadFile<SubmitInvoiceResult>("/inputs/invoice/submit", file, onProgress),
  submitPayments: (file: File, onProgress?: (fraction: number) => void) =>
    uploadFile<PaymentSubmitResult>("/inputs/payments/submit", file, onProgress),

  simulateChat: (message: string, context?: { conversation_id?: string; language?: ChatLanguage; run_id?: string; invoice_number?: string; invoice_total?: string }) =>
    postJson<ChatReply>("/dev/chat/simulate", { message, ...context }),
  simulateUpload: (file: File, onProgress?: (fraction: number) => void, conversationId = "default") =>
    uploadFile<SimulatedUploadResult>(`/dev/chat/simulate/upload?conversation_id=${encodeURIComponent(conversationId)}`, file, onProgress),

  tallyPreview: (runId: string, format: TallyFormat = "xml") =>
    request<TallyPreview>(`/runs/${encodeURIComponent(runId)}/tally-export?format=${format}`),
  createTallyExport: (runId: string, format: TallyFormat = "xml") =>
    postJson<TallyExport>(`/runs/${encodeURIComponent(runId)}/tally-export`, { format }),
  tallyExport: (exportId: number) => request<TallyExport>(`/tally-exports/${exportId}`),
  tallySettings: () =>
    request<{ settings: TallySettings; defaults: Record<string, string>; suppliers: TallySupplierLedger[]; stock_items: TallyStockItem[] }>("/tally/settings"),
  saveTallySettings: (settings: Partial<TallySettings>) =>
    putJson<{ settings: TallySettings; defaults: Record<string, string> }>("/tally/settings", settings),
  saveTallySupplier: (supplier: { supplier_name: string; supplier_ledger: string; purchase_ledger?: string | null }) =>
    putJson<{ suppliers: TallySupplierLedger[] }>("/tally/suppliers", supplier),
  saveTallyStockItem: (item: { item_description: string; stock_item_name: string; supplier_name?: string; unit?: string; godown?: string; hsn_code?: string | null }) =>
    putJson<{ stock_item: TallyStockItem; stock_items: TallyStockItem[] }>("/tally/stock-items", item),
  paymentTallyPreview: (paymentId: number, format: TallyFormat = "xml") =>
    request<TallyPaymentPreview>(`/payments/${paymentId}/tally-export?format=${format}`),
  createPaymentTallyExport: (paymentId: number, format: TallyFormat = "xml") =>
    postJson<TallyExport>(`/payments/${paymentId}/tally-export`, { format }),
  debitNotePreview: (runId: string, format: TallyFormat = "xml") =>
    request<TallyDebitNotePreview>(`/runs/${encodeURIComponent(runId)}/tally-debit-note?format=${format}`),
  createDebitNote: (runId: string, reason: string, format: TallyFormat = "xml") =>
    postJson<TallyExport>(`/runs/${encodeURIComponent(runId)}/tally-debit-note`, { reason, format }),
  tallyBatches: (limit = 100) => request<{ batch_exports: TallyBatchExport[] }>(`/tally-exports/batch?limit=${limit}`),
  createTallyBatch: (payload: { since?: string | null; until?: string | null; format?: TallyFormat; limit?: number; force?: boolean }) =>
    postJson<TallyBatchCreateResult>("/tally-exports/batch", payload),
  tallyBatchDownloadUrl: (batchId: number) => tallyBatchDownloadUrl(batchId),
  reportSummary: (period: ReportPeriod, asOf?: string) =>
    request<VendorReport>(
      `/reports/summary?period=${period}${asOf ? `&as_of=${asOf}` : ""}`,
    ),
  privacyStatus: () => request<PrivacyStatus>("/privacy/status"),
  payables: (asOf?: string) =>
    request<PayablesReport>(`/payables${asOf ? `?as_of=${asOf}` : ""}`),
  vendorPayments: () => request<{ payments: VendorPayment[] }>("/vendor-payments").then((body) => body.payments ?? []),
  createVendorPayment: (payload: {
    supplier_name?: string;
    amount: string;
    payment_date?: string;
    mode?: string;
    reference?: string | null;
    narration?: string;
    invoice_id?: number;
    invoice_number?: string;
    allocations?: { invoice_id: number; amount: string }[];
  }) =>
    postJson<{ payment: VendorPayment; payables: PayablesReport }>("/vendor-payments", payload),
  updateVendorCreditTerm: (supplierName: string, creditDays: number) =>
    putJson<{ credit_terms: PayablesReport["credit_terms"] }>("/payables/credit-terms", {
      supplier_name: supplierName,
      credit_days: creditDays,
    }),
  updateInvoiceDueDate: (invoiceId: number, dueDate: string | null) =>
    putJson<{ invoice: unknown }>(`/payables/invoices/${invoiceId}/due-date`, { due_date: dueDate }),
  vendorPaymentTallyPreview: (vendorPaymentId: number, format: TallyFormat = "xml") =>
    request<VendorPaymentPreview>(`/vendor-payments/${vendorPaymentId}/tally-export?format=${format}`),
  createVendorPaymentTallyExport: (vendorPaymentId: number, format: TallyFormat = "xml") =>
    postJson<TallyExport>(`/vendor-payments/${vendorPaymentId}/tally-export`, { format }),
  zohoStatus: () => request<ZohoStatus>("/zoho/status"),
  zohoStart: () => request<{ authorize_url: string; data_center: string }>("/zoho/oauth/start"),
  zohoDisconnect: () => postJson<{ status: ZohoStatus }>("/zoho/disconnect", {}),
  zohoMasters: () => request<ZohoMasters>("/zoho/masters"),
  saveZohoMapping: (payload: {
    organization_id?: string | null;
    purchase_account_id?: string | null;
    purchase_account_name?: string | null;
    freight_account_id?: string | null;
    other_charges_account_id?: string | null;
    cess_account_id?: string | null;
    tax_map?: Record<string, { tax_id: string; name?: string | null }>;
    company_gstin?: string | null;
  }) => putJson<{ settings: ZohoMappingSettings; status: ZohoStatus }>("/zoho/settings", payload),
  zohoBillPreview: (runId: string) =>
    request<ZohoBillPreview>(`/runs/${encodeURIComponent(runId)}/zoho-bill`),
  pushZohoBill: (runId: string) =>
    postJson<ZohoPushResult>(`/runs/${encodeURIComponent(runId)}/zoho-bill`, {}),
};
