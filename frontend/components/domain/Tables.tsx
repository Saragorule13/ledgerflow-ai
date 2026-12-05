"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import type { LedgerInvoice } from "../../lib/api";
import { statusMeta, type PaymentView, type QueueItem } from "../../lib/domain";
import { formatDate, formatDateTime, formatINR, formatRelative, shortId, toNumber } from "../../lib/format";
import { ConfidenceBadge, StatusBadge } from "../ui/Badges";
import { DataTable, type Column } from "../ui/DataTable";
import { Icon } from "../ui/Icon";
import { Avatar } from "../ui/Layout";

// ---------------------------------------------------------------------------
// Payments
// ---------------------------------------------------------------------------

export function PaymentStateBadge({ payment }: { payment: PaymentView }) {
  if (payment.state === "overpaid") return <StatusBadge status="overpaid" label="Overpaid · needs reconciliation" />;
  return <StatusBadge status={payment.state} />;
}

/** Balance column: remaining for partial, excess for overpaid. Never "settled" when overpaid. */
export function PaymentBalance({ payment }: { payment: PaymentView }) {
  if (payment.state === "partial") {
    return (
      <span className="balance balance-due">
        {formatINR(payment.remaining)} <small>remaining</small>
      </span>
    );
  }
  if (payment.state === "overpaid") {
    return (
      <span className="balance balance-excess">
        +{formatINR(payment.excess)} <small>excess</small>
      </span>
    );
  }
  if (payment.state === "matched") return <span className="balance balance-clear">{formatINR(0)}</span>;
  return <span className="muted">—</span>;
}

export function PaymentTable({
  payments,
  onSelect,
  selectedId,
  empty,
}: {
  payments: PaymentView[];
  onSelect?: (payment: PaymentView) => void;
  selectedId?: number | null;
  empty?: ReactNode;
}) {
  const columns: Column<PaymentView>[] = [
    { key: "date", header: "Date", render: (row) => formatDate(row.transaction_date), sortValue: (row) => row.transaction_date, hideOnMobile: true },
    { key: "utr", header: "UTR / reference", render: (row) => <span className="mono">{row.utr}</span>, sortValue: (row) => row.utr },
    { key: "payer", header: "Payer", render: (row) => <span className="strong">{row.payer_name}</span>, sortValue: (row) => row.payer_name.toLowerCase() },
    { key: "amount", header: "Received", align: "right", render: (row) => <span className="strong">{formatINR(row.amount)}</span>, sortValue: (row) => toNumber(row.amount) },
    {
      key: "invoice",
      header: "Matched invoice",
      render: (row) => (row.matched_invoice_number ? <span className="mono">{row.matched_invoice_number}</span> : <span className="muted">Not matched</span>),
      sortValue: (row) => row.matched_invoice_number ?? "",
    },
    { key: "total", header: "Invoice total", align: "right", render: (row) => formatINR(row.invoice_total), sortValue: (row) => toNumber(row.invoice_total), hideOnMobile: true },
    { key: "due", header: "Balance", align: "right", render: (row) => <PaymentBalance payment={row} />, sortValue: (row) => row.remaining ?? -row.excess },
    {
      key: "status",
      header: "Status",
      render: (row) => (
        <div className="cell-stack">
          <PaymentStateBadge payment={row} />
          {row.reminder_status && (
            <StatusBadge
              size="sm"
              status={row.reminder_status === "needs_approval" ? "reminder_pending" : row.reminder_status}
              label={row.reminder_status === "needs_approval" ? "Reminder pending" : `Reminder ${statusMeta(row.reminder_status).label.toLowerCase()}`}
            />
          )}
        </div>
      ),
      sortValue: (row) => row.state,
    },
  ];
  return (
    <DataTable
      caption="Recorded payments"
      columns={columns}
      rows={payments}
      rowKey={(row) => String(row.payment_id)}
      onRowClick={onSelect}
      selectedKey={selectedId === null || selectedId === undefined ? null : String(selectedId)}
      initialSort={{ key: "date", direction: "desc" }}
      empty={empty}
    />
  );
}

// ---------------------------------------------------------------------------
// Invoices (approval runs)
// ---------------------------------------------------------------------------

export function InvoiceTable({
  items,
  onSelect,
  selectedKey,
  empty,
}: {
  items: Extract<QueueItem, { kind: "invoice" }>[];
  onSelect?: (item: Extract<QueueItem, { kind: "invoice" }>) => void;
  selectedKey?: string | null;
  empty?: ReactNode;
}) {
  const columns: Column<Extract<QueueItem, { kind: "invoice" }>>[] = [
    {
      key: "vendor",
      header: "Vendor",
      render: (row) => (
        <div className="cell-vendor">
          <Avatar name={row.vendor} size={30} />
          <div>
            <span className="strong">{row.vendor}</span>
            <span className="muted small mono">{row.reference}</span>
          </div>
        </div>
      ),
      sortValue: (row) => row.vendor.toLowerCase(),
    },
    { key: "amount", header: "Amount", align: "right", render: (row) => <span className="strong">{formatINR(row.amount)}</span>, sortValue: (row) => row.amount },
    { key: "confidence", header: "Confidence", render: (row) => <ConfidenceBadge value={row.confidence} compact />, sortValue: (row) => row.confidence },
    {
      key: "rules",
      header: "Checks",
      render: (row) =>
        row.rules.total === 0 ? (
          <span className="muted small">Not run</span>
        ) : (
          <span className={`checks ${row.rules.passed === row.rules.total ? "pass" : "hold"}`}>
            <Icon name={row.rules.passed === row.rules.total ? "check" : "alert"} size={12} strokeWidth={2.4} />
            {row.rules.passed}/{row.rules.total}
          </span>
        ),
      sortValue: (row) => (row.rules.total ? row.rules.passed / row.rules.total : -1),
    },
    { key: "status", header: "Status", render: (row) => <StatusBadge status={row.status} />, sortValue: (row) => row.status },
    { key: "source", header: "Source", render: (row) => <span className="small">{row.source}<br /><span className="muted">{row.channel}</span></span>, hideOnMobile: true },
    {
      key: "received",
      header: "Received",
      render: (row) => <time dateTime={row.receivedAt} title={formatDateTime(row.receivedAt)}>{formatRelative(row.receivedAt)}</time>,
      sortValue: (row) => row.receivedAt,
    },
  ];
  return (
    <DataTable
      caption="Invoices"
      columns={columns}
      rows={items}
      rowKey={(row) => row.key}
      onRowClick={onSelect}
      selectedKey={selectedKey}
      initialSort={{ key: "received", direction: "desc" }}
      empty={empty}
    />
  );
}

export function LedgerTable({ invoices }: { invoices: LedgerInvoice[] }) {
  const columns: Column<LedgerInvoice>[] = [
    { key: "id", header: "Entry", render: (row) => <span className="mono">#{row.invoice_id}</span>, sortValue: (row) => row.invoice_id },
    { key: "number", header: "Invoice", render: (row) => <span className="mono strong">{row.invoice_number ?? "—"}</span>, sortValue: (row) => row.invoice_number ?? "" },
    { key: "supplier", header: "Supplier", render: (row) => row.supplier_name ?? <span className="muted">Not recorded</span>, hideOnMobile: true },
    { key: "total", header: "Total", align: "right", render: (row) => formatINR(row.total_amount), sortValue: (row) => toNumber(row.total_amount) },
    { key: "status", header: "Status", render: (row) => <StatusBadge status={row.status} /> },
    { key: "posted", header: "Posted", render: (row) => formatDateTime(row.created_at), sortValue: (row) => row.created_at },
    {
      key: "run",
      header: "Run",
      render: (row) =>
        row.run_id ? (
          <Link className="text-link mono" href={`/invoices/${encodeURIComponent(row.run_id)}`} onClick={(event) => event.stopPropagation()}>
            {shortId(row.run_id)}
          </Link>
        ) : (
          "—"
        ),
      hideOnMobile: true,
    },
  ];
  return <DataTable caption="Ledger entries" columns={columns} rows={invoices} rowKey={(row) => String(row.invoice_id)} initialSort={{ key: "posted", direction: "desc" }} />;
}

// ---------------------------------------------------------------------------
// Compact approval card (overview, notifications)
// ---------------------------------------------------------------------------

export function ApprovalCard({ item, href }: { item: QueueItem; href: string }) {
  const isInvoice = item.kind === "invoice";
  return (
    <Link href={href} className="approval-card">
      <span className={`approval-card-icon ${isInvoice ? "invoice" : "payment"}`} aria-hidden="true">
        <Icon name={isInvoice ? "invoice" : "rupee"} size={16} />
      </span>
      <div className="approval-card-body">
        <div className="approval-card-title">
          <span className="strong">{item.vendor}</span>
          <span className="mono muted small">{item.reference}</span>
        </div>
        <div className="approval-card-meta">
          {isInvoice ? (
            <>
              <StatusBadge status={item.status} size="sm" />
              {item.reminder?.status === "needs_approval" && <StatusBadge size="sm" status="reminder_pending" />}
              {item.rules.total > 0 && (
                <span className="muted small">
                  {item.rules.passed}/{item.rules.total} checks
                </span>
              )}
            </>
          ) : (
            <>
              <PaymentStateBadge payment={item.payment} />
              {item.reminder?.status === "needs_approval" && <StatusBadge size="sm" status="reminder_pending" />}
            </>
          )}
        </div>
      </div>
      <div className="approval-card-amount">
        <strong>{formatINR(item.amount)}</strong>
        <span className="muted small">{formatRelative(item.receivedAt)}</span>
      </div>
    </Link>
  );
}
