"use client";

import Link from "next/link";
import { useData } from "../../lib/data";
import { invoiceBalance, type PaymentView } from "../../lib/domain";
import { formatDate, formatDateTime, formatINR } from "../../lib/format";
import { StatusBadge } from "../ui/Badges";
import { Icon } from "../ui/Icon";
import { KeyValue } from "../ui/Layout";
import { ReminderActions } from "./ApprovalActions";
import { PaymentBalance, PaymentStateBadge } from "./Tables";
import { PaymentTallyExportPanel } from "./TallyExport";

export function PaymentDetail({ payment }: { payment: PaymentView }) {
  const { reminders, paymentViews, runs } = useData();
  const reminder = payment.reminder_id ? reminders.find((item) => item.reminder_id === payment.reminder_id) : undefined;
  const balance = payment.matched_invoice_number ? invoiceBalance(payment.matched_invoice_number, payment.invoice_total, paymentViews) : null;
  const related = payment.matched_invoice_number
    ? paymentViews.filter((item) => item.matched_invoice_number?.toUpperCase() === payment.matched_invoice_number!.toUpperCase())
    : [];
  const run = payment.matched_invoice_number
    ? (runs.data ?? []).find((item) => item.status === "posted" && item.candidate?.invoice_number?.toUpperCase() === payment.matched_invoice_number!.toUpperCase())
    : undefined;

  return (
    <div className="payment-detail">
      <div className="invoice-detail-head">
        <div>
          <PaymentStateBadge payment={payment} />
          <h3>{formatINR(payment.amount)}</h3>
          <p className="muted">
            from {payment.payer_name} · {formatDate(payment.transaction_date)}
          </p>
        </div>
        <div className="invoice-detail-total">
          <span>Balance</span>
          <PaymentBalance payment={payment} />
        </div>
      </div>

      {payment.state === "partial" && (
        <div className="callout callout-warning">
          <Icon name="clock" size={16} />
          <div>
            <strong>{formatINR(payment.remaining)} remaining</strong> on {payment.matched_invoice_number}. A reminder needs approval before it is sent.
          </div>
        </div>
      )}
      {payment.state === "overpaid" && (
        <div className="callout callout-warning">
          <Icon name="alert" size={16} />
          <div>
            <strong>Needs reconciliation.</strong> {formatINR(payment.excess)} more than the invoice balance was received. The invoice is not treated as settled until the excess is refunded or applied.
          </div>
        </div>
      )}
      {(payment.state === "unmatched" || payment.state === "needs_clarification") && (
        <div className="callout callout-info">
          <Icon name="info" size={16} />
          <div>
            <strong>{payment.state === "unmatched" ? "No open invoice matched." : "More than one invoice could match."}</strong> {payment.match_reason}
          </div>
        </div>
      )}

      <dl className="kv-grid panel">
        <KeyValue label="UTR / reference" mono>{payment.utr}</KeyValue>
        <KeyValue label="Payer">{payment.payer_name}</KeyValue>
        <KeyValue label="Matched invoice" mono>
          {run ? <Link className="text-link" href={`/invoices/${encodeURIComponent(run.run_id)}`}>{payment.matched_invoice_number}</Link> : payment.matched_invoice_number ?? "—"}
        </KeyValue>
        <KeyValue label="Invoice total">{formatINR(payment.invoice_total)}</KeyValue>
        <KeyValue label="Narration">{payment.narration || "—"}</KeyValue>
        <KeyValue label="Recorded">{formatDateTime(payment.created_at)}</KeyValue>
        <KeyValue label="Matcher reason">{payment.match_reason}</KeyValue>
      </dl>

      {balance && (
        <section className="panel">
          <h4 className="panel-title">Invoice balance</h4>
          <dl className="totals">
            <div><dt>Invoice total</dt><dd>{formatINR(balance.total)}</dd></div>
            <div><dt>Received ({related.length} payment{related.length === 1 ? "" : "s"})</dt><dd>{formatINR(balance.paid)}</dd></div>
            {balance.excess > 0 ? (
              <div className="totals-total excess"><dt>Excess to reconcile</dt><dd>+{formatINR(balance.excess)}</dd></div>
            ) : (
              <div className="totals-total"><dt>Remaining</dt><dd>{formatINR(balance.due)}</dd></div>
            )}
          </dl>
        </section>
      )}

      {payment.reminder_id && (
        <section className="panel">
          <div className="panel-title-row">
            <h4 className="panel-title">Payment reminder</h4>
            <StatusBadge status={payment.reminder_status === "needs_approval" ? "reminder_pending" : payment.reminder_status} size="sm" />
          </div>
          {reminder ? (
            <>
              <blockquote className="reminder-preview">
                <Icon name="chat" size={14} />
                <p>{reminder.message}</p>
              </blockquote>
              <ReminderActions reminderId={reminder.reminder_id} message={reminder.message} payer={payment.payer_name} amountDue={payment.remaining ?? payment.amount_due} />
            </>
          ) : (
            <p className="muted small">This reminder was {payment.reminder_status ?? "decided"}. The decision is in the audit trail.</p>
          )}
        </section>
      )}

      {(payment.state === "matched" || payment.state === "partial" || payment.state === "overpaid") && (
        <PaymentTallyExportPanel paymentId={payment.payment_id} />
      )}
    </div>
  );
}
