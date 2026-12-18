"use client";

import { useCallback, useEffect, useState } from "react";
import { DataTable, type Column } from "../../components/ui/DataTable";
import { ConfirmationDialog } from "../../components/ui/Dialogs";
import { EmptyState, ErrorState, InlineNotice, LoadingSkeleton } from "../../components/ui/Feedback";
import { Icon } from "../../components/ui/Icon";
import { Card, KeyValue, MetricCard, PageHeader } from "../../components/ui/Layout";
import { useToast } from "../../components/ui/Toast";
import {
  api,
  ApiError,
  errorMessage,
  tallyDownloadUrl,
  type PayableBill,
  type PayablesReport,
  type VendorPayment,
} from "../../lib/api";
import { formatDate, formatDateTime, formatINR, toNumber } from "../../lib/format";

type PaymentDraft = {
  supplier_name: string;
  invoice_number: string;
  invoice_id?: number;
  amount: string;
  payment_date: string;
  mode: "cash" | "bank" | "upi" | "cheque" | "other";
  reference: string;
  narration: string;
};

const AGEING_ROWS: { key: keyof PayablesReport["ageing"]; label: string }[] = [
  { key: "not_due", label: "Not due" },
  { key: "days_1_30", label: "1–30 days overdue" },
  { key: "days_31_60", label: "31–60 days overdue" },
  { key: "days_61_90", label: "61–90 days overdue" },
  { key: "days_90_plus", label: "90+ days overdue" },
];

function todayIso() {
  return new Date().toISOString().slice(0, 10);
}

function emptyDraft(): PaymentDraft {
  return {
    supplier_name: "",
    invoice_number: "",
    amount: "",
    payment_date: todayIso(),
    mode: "bank",
    reference: "",
    narration: "",
  };
}

export default function PayablesPage() {
  const toast = useToast();
  const [report, setReport] = useState<PayablesReport | null>(null);
  const [payments, setPayments] = useState<VendorPayment[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [draft, setDraft] = useState<PaymentDraft | null>(null);
  const [creditDraft, setCreditDraft] = useState({ supplier_name: "", credit_days: "30" });
  const [savingTerm, setSavingTerm] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [summary, history] = await Promise.all([api.payables(), api.vendorPayments()]);
      setReport(summary);
      setPayments(history);
      setError(null);
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  function openPayment(bill?: PayableBill) {
    if (bill) {
      setDraft({
        supplier_name: bill.supplier_name,
        invoice_number: bill.invoice_number,
        invoice_id: bill.invoice_id,
        amount: bill.balance,
        payment_date: todayIso(),
        mode: "bank",
        reference: "",
        narration: `Payment for ${bill.invoice_number}`,
      });
    } else {
      setDraft(emptyDraft());
    }
  }

  async function savePayment() {
    if (!draft) return;
    if (!draft.supplier_name.trim() || !(Number(draft.amount) > 0)) {
      throw new Error("Enter a supplier and an amount above zero.");
    }
    try {
      await api.createVendorPayment({
        supplier_name: draft.supplier_name.trim(),
        invoice_number: draft.invoice_number.trim() || undefined,
        invoice_id: draft.invoice_id,
        amount: draft.amount,
        payment_date: draft.payment_date,
        mode: draft.mode,
        reference: draft.reference.trim() || null,
        narration: draft.narration.trim(),
      });
      toast.success("Vendor payment recorded", `${formatINR(draft.amount)} to ${draft.supplier_name}.`);
      setDraft(null);
      await load();
    } catch (caught) {
      const blockers = caught instanceof ApiError ? caught.blockers : [];
      toast.error("Could not record payment", blockers[0] ?? errorMessage(caught));
      throw caught;
    }
  }

  async function saveCreditTerm() {
    if (!creditDraft.supplier_name.trim() || savingTerm) return;
    setSavingTerm(true);
    try {
      await api.updateVendorCreditTerm(creditDraft.supplier_name.trim(), Number(creditDraft.credit_days));
      toast.success("Credit term saved", `${creditDraft.supplier_name.trim()}: ${creditDraft.credit_days} days`);
      setCreditDraft({ supplier_name: "", credit_days: "30" });
      await load();
    } catch (caught) {
      toast.error("Could not save credit term", errorMessage(caught));
    } finally {
      setSavingTerm(false);
    }
  }

  async function saveDueDate(bill: PayableBill, value: string) {
    try {
      await api.updateInvoiceDueDate(bill.invoice_id, value || null);
      await load();
    } catch (caught) {
      toast.error("Could not update due date", errorMessage(caught));
    }
  }

  async function exportPayment(payment: VendorPayment) {
    if (busy) return;
    setBusy(true);
    try {
      const record = await api.createVendorPaymentTallyExport(payment.vendor_payment_id);
      toast.success("Payment voucher ready", record.file_name);
      window.location.assign(tallyDownloadUrl(record.export_id));
      await load();
    } catch (caught) {
      const blockers = caught instanceof ApiError ? caught.blockers : [];
      toast.error("Payment export blocked", blockers[0] ?? errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  const columns: Column<PayableBill>[] = [
    {
      key: "invoice",
      header: "Bill",
      render: (bill) => (
        <div>
          <span className="strong mono">{bill.invoice_number}</span>
          <span className="muted small">{bill.supplier_name}</span>
        </div>
      ),
      sortValue: (bill) => bill.invoice_number,
    },
    {
      key: "invoice_date",
      header: "Invoice date",
      render: (bill) => formatDate(bill.invoice_date),
      sortValue: (bill) => bill.invoice_date,
      hideOnMobile: true,
    },
    {
      key: "due_date",
      header: "Due date",
      render: (bill) => (
        <input
          type="date"
          className="input input-xs"
          value={bill.due_date}
          aria-label={`Due date for ${bill.invoice_number}`}
          onChange={(event) => void saveDueDate(bill, event.target.value)}
        />
      ),
      sortValue: (bill) => bill.due_date,
    },
    {
      key: "balance",
      header: "Balance",
      align: "right",
      render: (bill) => (
        <div>
          <span className="strong">{formatINR(bill.balance)}</span>
          {toNumber(bill.amount_paid) !== null && toNumber(bill.amount_paid)! > 0 && (
            <span className="muted small">of {formatINR(bill.total_amount)} · paid {formatINR(bill.amount_paid)}</span>
          )}
        </div>
      ),
      sortValue: (bill) => toNumber(bill.balance),
    },
    {
      key: "status",
      header: "Status",
      render: (bill) => (
        <span className={`tag ${bill.overdue ? "tag-danger" : bill.status === "partial" ? "tag-warning" : "tag-neutral"}`}>
          {bill.overdue ? `${bill.days_overdue}d overdue` : bill.status === "partial" ? "Part paid" : "Unpaid"}
        </span>
      ),
      sortValue: (bill) => (bill.overdue ? -bill.days_overdue : 0),
    },
    {
      key: "actions",
      header: "",
      render: (bill) => (
        <button type="button" className="btn btn-secondary btn-sm" onClick={() => openPayment(bill)}>
          <Icon name="rupee" size={13} /> Record payment
        </button>
      ),
    },
  ];

  return (
    <div className="page">
      <PageHeader
        eyebrow="Payables"
        title="What you owe vendors"
        description="Track bills, due dates, part payments, and payments made to suppliers."
        actions={
          <div className="action-group">
            <button type="button" className="btn btn-primary btn-sm" onClick={() => openPayment()}>
              <Icon name="rupee" size={14} /> Record payment
            </button>
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => void load()} disabled={loading}>
              <Icon name="refresh" size={14} /> Refresh
            </button>
          </div>
        }
      />

      {error && !report && <ErrorState message={error} onRetry={() => void load()} />}
      {error && report && <InlineNotice>Showing the last loaded payables. {error}</InlineNotice>}
      {loading && !report && <LoadingSkeleton rows={6} />}

      {report && (
        <>
          <section className="metrics-grid compact" aria-label="Payables totals">
            <MetricCard
              label="Outstanding payable"
              icon="rupee"
              tone="warning"
              value={formatINR(report.totals.outstanding)}
              detail={`${report.totals.open_invoices} open bill${report.totals.open_invoices === 1 ? "" : "s"}`}
            />
            <MetricCard
              label="Overdue"
              icon="alert"
              tone="warning"
              value={formatINR(report.totals.overdue_amount)}
              detail={`${report.totals.overdue_invoices} bill${report.totals.overdue_invoices === 1 ? "" : "s"} past due`}
            />
            <MetricCard
              label="Not due yet"
              icon="clock"
              tone="info"
              value={formatINR(report.totals.not_due)}
              detail={`As of ${formatDate(report.as_of)}`}
            />
            <MetricCard
              label="Paid to vendors"
              icon="checkCircle"
              tone="success"
              value={formatINR(report.totals.paid)}
              detail={`${report.totals.invoice_count} posted bill${report.totals.invoice_count === 1 ? "" : "s"}`}
            />
          </section>

          <div className="grid-2">
            <Card title="Aged payables" subtitle="Outstanding balance by due date">
              <dl className="kv-grid">
                {AGEING_ROWS.map((row) => (
                  <KeyValue key={row.key} label={row.label}>
                    {formatINR(report.ageing[row.key])}
                  </KeyValue>
                ))}
              </dl>
            </Card>

            <Card title="Credit terms" subtitle="Default is 30 days when no vendor term is set">
              <ul className="export-history">
                {report.credit_terms.length === 0 ? (
                  <li><span className="muted small">No vendor-specific terms yet.</span></li>
                ) : (
                  report.credit_terms.map((term) => (
                    <li key={term.supplier_key}>
                      <strong className="small">{term.supplier_name}</strong>
                      <span className="muted small">{term.credit_days} days</span>
                    </li>
                  ))
                )}
              </ul>
              <div className="supplier-form">
                <input
                  className="input"
                  placeholder="Vendor name"
                  value={creditDraft.supplier_name}
                  onChange={(event) => setCreditDraft({ ...creditDraft, supplier_name: event.target.value })}
                  aria-label="Vendor name for credit term"
                />
                <input
                  className="input"
                  type="number"
                  min={0}
                  max={365}
                  value={creditDraft.credit_days}
                  onChange={(event) => setCreditDraft({ ...creditDraft, credit_days: event.target.value })}
                  aria-label="Credit days"
                />
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={() => void saveCreditTerm()}
                  disabled={!creditDraft.supplier_name.trim() || savingTerm}
                >
                  {savingTerm ? "Saving…" : "Save term"}
                </button>
              </div>
            </Card>
          </div>

          <Card title="Open bills" subtitle="Unpaid and part-paid supplier invoices">
            <DataTable
              caption="Open vendor bills"
              columns={columns}
              rows={report.bills}
              rowKey={(bill) => String(bill.invoice_id)}
              initialSort={{ key: "due_date", direction: "asc" }}
              empty={
                <EmptyState
                  icon="checkCircle"
                  title="No open bills"
                  message="Every posted supplier invoice has been paid in full."
                />
              }
            />
          </Card>

          <Card title="Payment history" subtitle="Payments made to suppliers, with TallyPrime voucher export">
            {payments.length === 0 ? (
              <EmptyState compact icon="payments" title="No vendor payments yet" message="Record a payment against an open bill above." />
            ) : (
              <ul className="export-history">
                {payments.slice(0, 30).map((payment) => (
                  <li key={payment.vendor_payment_id}>
                    <div>
                      <strong className="small">{payment.supplier_name}</strong>
                      <span className="muted small">
                        {formatDate(payment.payment_date)} · {payment.mode.toUpperCase()}
                        {payment.reference ? ` · ${payment.reference}` : ""}
                        {payment.allocations.length > 0
                          ? ` · ${payment.allocations.map((item) => item.invoice_number).join(", ")}`
                          : " · On account"}
                      </span>
                    </div>
                    <strong>{formatINR(payment.amount)}</strong>
                    <span className="muted small">{formatDateTime(payment.created_at)}</span>
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm"
                      disabled={busy}
                      onClick={() => void exportPayment(payment)}
                    >
                      <Icon name="download" size={13} /> Tally voucher
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </>
      )}

      <ConfirmationDialog
        open={draft !== null}
        title={draft?.invoice_number ? `Record payment for ${draft.invoice_number}` : "Record vendor payment"}
        description="This records money paid to a supplier. It does not change the TallyPrime export until you export the voucher."
        confirmLabel="Record payment"
        onClose={() => setDraft(null)}
        onConfirm={savePayment}
      >
        {draft && (
          <div className="form-grid">
            <label className="field-label">
              Supplier
              <input
                className="input"
                value={draft.supplier_name}
                readOnly={Boolean(draft.invoice_id)}
                onChange={(event) => setDraft({ ...draft, supplier_name: event.target.value })}
                required
              />
            </label>
            <label className="field-label">
              Invoice number
              <input
                className="input mono"
                value={draft.invoice_number}
                readOnly={Boolean(draft.invoice_id)}
                onChange={(event) => setDraft({ ...draft, invoice_number: event.target.value })}
                placeholder="Optional — blank records on account"
              />
              <span className="field-hint">When present, the payment is allocated to this bill.</span>
            </label>
            <label className="field-label">
              Amount (₹)
              <input
                className="input"
                inputMode="decimal"
                value={draft.amount}
                onChange={(event) => setDraft({ ...draft, amount: event.target.value.replace(/[^0-9.]/g, "") })}
                required
              />
            </label>
            <label className="field-label">
              Payment date
              <input
                className="input"
                type="date"
                value={draft.payment_date}
                max={todayIso()}
                onChange={(event) => setDraft({ ...draft, payment_date: event.target.value })}
              />
            </label>
            <label className="field-label">
              Mode
              <select
                className="input"
                value={draft.mode}
                onChange={(event) => setDraft({ ...draft, mode: event.target.value as PaymentDraft["mode"] })}
              >
                <option value="bank">Bank transfer</option>
                <option value="upi">UPI</option>
                <option value="cash">Cash</option>
                <option value="cheque">Cheque</option>
                <option value="other">Other</option>
              </select>
            </label>
            <label className="field-label">
              Reference
              <input
                className="input mono"
                value={draft.reference}
                onChange={(event) => setDraft({ ...draft, reference: event.target.value })}
                placeholder="UPI / cheque / bank reference"
              />
            </label>
            <label className="field-label">
              Narration
              <input
                className="input"
                value={draft.narration}
                onChange={(event) => setDraft({ ...draft, narration: event.target.value })}
                placeholder="Optional note"
              />
            </label>
          </div>
        )}
      </ConfirmationDialog>
    </div>
  );
}
