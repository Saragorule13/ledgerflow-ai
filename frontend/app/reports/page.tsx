"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { DataTable, type Column } from "../../components/ui/DataTable";
import { EmptyState, ErrorState, InlineNotice, LoadingSkeleton } from "../../components/ui/Feedback";
import { Icon } from "../../components/ui/Icon";
import { Card, KeyValue, MetricCard, PageHeader, Tabs } from "../../components/ui/Layout";
import {
  api,
  errorMessage,
  type ReportPeriod,
  type VendorReport,
  type VendorReportRow,
} from "../../lib/api";
import { formatDate, formatDateTime, formatINR, toNumber } from "../../lib/format";

const PERIODS: { value: ReportPeriod; label: string }[] = [
  { value: "weekly", label: "This week" },
  { value: "monthly", label: "This month" },
  { value: "yearly", label: "This FY" },
];

const AGEING_ROWS: { key: keyof VendorReport["ageing"]; label: string }[] = [
  { key: "current_0_30", label: "0–30 days" },
  { key: "days_31_60", label: "31–60 days" },
  { key: "days_61_90", label: "61–90 days" },
  { key: "days_90_plus", label: "90+ days" },
];

export default function ReportsPage() {
  const [period, setPeriod] = useState<ReportPeriod>("monthly");
  const [report, setReport] = useState<VendorReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setReport(await api.reportSummary(period));
      setError(null);
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setLoading(false);
    }
  }, [period]);

  useEffect(() => {
    void load();
  }, [load]);

  const columns: Column<VendorReportRow>[] = [
    {
      key: "name",
      header: "Vendor",
      render: (vendor) => (
        <div>
          <span className="strong">{vendor.name}</span>
          <span className="muted small mono">{vendor.gstin ?? "No GSTIN"}</span>
        </div>
      ),
      sortValue: (vendor) => vendor.name.toLowerCase(),
    },
    {
      key: "invoices",
      header: "Invoices",
      align: "right",
      render: (vendor) => vendor.invoice_count,
      sortValue: (vendor) => vendor.invoice_count,
      hideOnMobile: true,
    },
    {
      key: "purchases",
      header: "Purchases",
      align: "right",
      render: (vendor) => formatINR(vendor.purchase_total),
      sortValue: (vendor) => toNumber(vendor.purchase_total),
    },
    {
      key: "tax",
      header: "GST",
      align: "right",
      render: (vendor) => formatINR(vendor.tax_amount),
      sortValue: (vendor) => toNumber(vendor.tax_amount),
      hideOnMobile: true,
    },
    {
      key: "payments",
      header: "Payments",
      align: "right",
      render: (vendor) => formatINR(vendor.payments_received),
      sortValue: (vendor) => toNumber(vendor.payments_received),
      hideOnMobile: true,
    },
    {
      key: "outstanding",
      header: "Outstanding",
      align: "right",
      render: (vendor) => formatINR(vendor.outstanding),
      sortValue: (vendor) => toNumber(vendor.outstanding),
    },
    {
      key: "oldest",
      header: "Oldest due",
      align: "right",
      render: (vendor) =>
        vendor.due_invoices ? (
          <span className={vendor.oldest_due_days > 30 ? "field-error" : ""}>{vendor.oldest_due_days}d</span>
        ) : (
          <span className="muted small">—</span>
        ),
      sortValue: (vendor) => vendor.oldest_due_days,
      hideOnMobile: true,
    },
    {
      key: "open",
      header: "Open items",
      render: (vendor) =>
        vendor.held + vendor.pending === 0 ? (
          <span className="muted small">None</span>
        ) : (
          <span className="small">
            {vendor.held} held · {vendor.pending} to approve
          </span>
        ),
      sortValue: (vendor) => vendor.held * 10 + vendor.pending,
      hideOnMobile: true,
    },
  ];

  return (
    <div className="page">
      <PageHeader
        eyebrow="Reports"
        title="Vendor reports"
        description="Purchases, payments, GST, and ageing for the current period. Every amount comes from posted invoices and matched payments."
        actions={
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => void load()} disabled={loading}>
            <Icon name="refresh" size={14} /> Refresh
          </button>
        }
      />

      <div className="toolbar">
        <Tabs label="Report period" value={period} onChange={setPeriod} tabs={PERIODS} />
        {report && (
          <span className="muted small">
            {formatDate(report.period.start)} – {formatDate(report.period.end)} · generated {formatDateTime(report.generated_at)}
          </span>
        )}
      </div>

      {error && !report && <ErrorState message={error} onRetry={() => void load()} />}
      {error && report && <InlineNotice>Showing the last loaded report. {error}</InlineNotice>}
      {loading && !report && <LoadingSkeleton rows={6} />}

      {report && (
        <>
          {report.warnings.length > 0 && (
            <InlineNotice tone="warning">
              {report.warnings.map((warning) => <div key={warning}>{warning}</div>)}
            </InlineNotice>
          )}

          <section className="metrics-grid compact" aria-label="Report totals">
            <MetricCard
              label="Purchases"
              icon="invoice"
              tone="primary"
              value={formatINR(report.totals.purchase_total)}
              detail={`${report.totals.invoice_count} posted invoice${report.totals.invoice_count === 1 ? "" : "s"}`}
            />
            <MetricCard
              label="Payments received"
              icon="payments"
              tone="success"
              value={formatINR(report.totals.payments_received)}
              detail={`${report.totals.payment_count} payment${report.totals.payment_count === 1 ? "" : "s"}${report.totals.unmatched_payments ? ` · ${report.totals.unmatched_payments} unmatched` : ""}`}
            />
            <MetricCard
              label="Outstanding"
              icon="rupee"
              tone="warning"
              value={formatINR(report.totals.outstanding)}
              detail={`${report.totals.open_invoices} open invoice${report.totals.open_invoices === 1 ? "" : "s"}`}
            />
            <MetricCard
              label="Overdue"
              icon="alert"
              tone="warning"
              value={formatINR(report.totals.overdue_amount)}
              detail={`${report.totals.overdue_invoices} invoice${report.totals.overdue_invoices === 1 ? "" : "s"} over 30 days`}
            />
          </section>

          <div className="grid-2">
            <Card title="GST in this period" subtitle="Split by the supplier GSTIN state">
              <dl className="kv-grid">
                <KeyValue label="Taxable value">{formatINR(report.totals.taxable_value)}</KeyValue>
                <KeyValue label="CGST">{formatINR(report.gst.cgst)}</KeyValue>
                <KeyValue label="SGST">{formatINR(report.gst.sgst)}</KeyValue>
                <KeyValue label="IGST">{formatINR(report.gst.igst)}</KeyValue>
                <KeyValue label="Unclassified">{formatINR(report.gst.unclassified)}</KeyValue>
                <KeyValue label="CESS">{formatINR(report.totals.cess_amount)}</KeyValue>
              </dl>
            </Card>

            <Card title="Ageing" subtitle="Outstanding balance by days since invoice">
              <dl className="kv-grid">
                {AGEING_ROWS.map((row) => (
                  <KeyValue key={row.key} label={row.label}>
                    {formatINR(report.ageing[row.key])}
                  </KeyValue>
                ))}
              </dl>
              <p className="muted small">
                “Overdue” is the balance older than 30 days; no credit terms are stored in the ledger.
              </p>
            </Card>
          </div>

          {report.payables && (
            <Card
              title="Vendor payables"
              subtitle="What the business owes suppliers as of today"
              action={<Link className="text-link small" href="/payables">Open payables</Link>}
            >
              <dl className="kv-grid">
                <KeyValue label="Outstanding">{formatINR(report.payables.totals.outstanding)}</KeyValue>
                <KeyValue label="Overdue">{formatINR(report.payables.totals.overdue_amount)}</KeyValue>
                <KeyValue label="Not due">{formatINR(report.payables.totals.not_due)}</KeyValue>
                <KeyValue label="Open bills">{report.payables.totals.open_invoices}</KeyValue>
              </dl>
            </Card>
          )}

          <Card title="Vendors" subtitle="Sorted by purchases; open items are held or awaiting approval">
            <DataTable
              caption="Vendor report"
              columns={columns}
              rows={report.vendors}
              rowKey={(vendor) => vendor.key}
              initialSort={{ key: "purchases", direction: "desc" }}
              empty={
                <EmptyState
                  icon="vendors"
                  title="No vendor activity"
                  message="No posted invoices, payments, or open approvals fall in this period."
                />
              }
            />
          </Card>
        </>
      )}
    </div>
  );
}
