"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useMemo, useState } from "react";
import { PaymentDetail } from "../../components/domain/PaymentDetail";
import { PaymentTable } from "../../components/domain/Tables";
import { StageList, useStageClock } from "../../components/upload/UploadModal";
import { UploadDropzone } from "../../components/upload/UploadDropzone";
import { StatusBadge } from "../../components/ui/Badges";
import { DetailDrawer } from "../../components/ui/Dialogs";
import { EmptyState, ErrorState, InlineNotice, LoadingSkeleton } from "../../components/ui/Feedback";
import { Icon } from "../../components/ui/Icon";
import { Card, MetricCard, PageHeader, SearchInput, Tabs } from "../../components/ui/Layout";
import { useToast } from "../../components/ui/Toast";
import { api, errorMessage, type PaymentSubmitResult } from "../../lib/api";
import { useData, useResources } from "../../lib/data";
import type { PaymentView } from "../../lib/domain";
import { formatINR, toPaise } from "../../lib/format";

type Filter = "all" | "partial" | "overpaid" | "unmatched" | "matched" | "reminders";

const FILTERS: { value: Filter; label: string; test: (payment: PaymentView) => boolean }[] = [
  { value: "all", label: "All", test: () => true },
  { value: "partial", label: "Partial", test: (payment) => payment.state === "partial" },
  { value: "overpaid", label: "Overpaid", test: (payment) => payment.state === "overpaid" },
  { value: "unmatched", label: "Unmatched", test: (payment) => payment.state === "unmatched" || payment.state === "needs_clarification" },
  { value: "matched", label: "Matched", test: (payment) => payment.state === "matched" },
  { value: "reminders", label: "Reminder pending", test: (payment) => payment.reminder_status === "needs_approval" },
];

const STAGES = ["Uploading", "Parsing CSV", "Matching payments", "Preparing reminders"];

function CsvUpload({ onReviewUnmatched }: { onReviewUnmatched: () => void }) {
  const { refresh } = useData();
  const toast = useToast();
  const [file, setFile] = useState<File | null>(null);
  const [progress, setProgress] = useState(0);
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<PaymentSubmitResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const stage = useStageClock(running, progress >= 1, STAGES.length);

  async function upload(selected: File) {
    setFile(selected);
    setProgress(0);
    setResult(null);
    setError(null);
    setRunning(true);
    try {
      const body = await api.submitPayments(selected, setProgress);
      setResult(body);
      toast.success("Payments matched", `${body.payments.length} payment${body.payments.length === 1 ? "" : "s"} from ${selected.name}.`);
      await refresh();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setRunning(false);
    }
  }

  const counts = result?.payments.reduce<Record<string, number>>((acc, row) => {
    acc[row.match.status] = (acc[row.match.status] ?? 0) + 1;
    return acc;
  }, {});
  const unmatched = (counts?.unmatched ?? 0) + (counts?.needs_clarification ?? 0);

  return (
    <Card title="Import payments" subtitle="Bank or UPI statement as CSV. Matching runs on the backend.">
      <UploadDropzone kinds={["payments"]} onFile={(selected) => void upload(selected)} disabled={running} compact />
      {file && (running || result || error) && (
        <div className="csv-progress">
          <div className="upload-file">
            <Icon name="csv" size={18} />
            <div>
              <strong>{file.name}</strong>
            </div>
            {running && progress < 1 && (
              <div className="progress" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(progress * 100)} aria-label="Upload progress">
                <span style={{ width: `${Math.round(progress * 100)}%` }} />
              </div>
            )}
          </div>
          <StageList stages={STAGES} active={stage} done={Boolean(result)} failed={Boolean(error)} progress={progress} />
        </div>
      )}
      {error && (
        <div className="inline-notice inline-notice-danger" role="alert">
          <Icon name="alertCircle" size={14} />
          <span>{error}</span>
        </div>
      )}
      {result && counts && (
        <div className="upload-result">
          <div className="result-counts">
            {Object.entries(counts).map(([state, count]) => (
              <div key={state}>
                <strong>{count}</strong>
                <StatusBadge status={state} size="sm" />
              </div>
            ))}
          </div>
          <p className="muted small">
            {result.payments.filter((row) => row.reminder_id).length} reminder draft(s) created. Total received {formatINR(result.payments.reduce((sum, row) => sum + toPaise(row.payment.amount), 0) / 100)}.
          </p>
          {unmatched > 0 && (
            <button type="button" className="btn btn-secondary btn-sm" onClick={onReviewUnmatched}>
              Review {unmatched} unmatched payment{unmatched === 1 ? "" : "s"}
            </button>
          )}
        </div>
      )}
    </Card>
  );
}

function PaymentsView() {
  const data = useData();
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const status = useResources(["payments", "approvals"]);
  const initial = params.get("filter") as Filter | null;
  const [filter, setFilter] = useState<Filter>(initial && FILTERS.some((item) => item.value === initial) ? initial : "all");
  const [query, setQuery] = useState(params.get("q") ?? "");
  const [selectedId, setSelectedId] = useState<number | null>(null);

  const payments = data.paymentViews;
  const counts = useMemo(() => Object.fromEntries(FILTERS.map((item) => [item.value, payments.filter(item.test).length])) as Record<Filter, number>, [payments]);
  const term = query.trim().toLowerCase();
  const visible = payments.filter((payment) => FILTERS.find((item) => item.value === filter)!.test(payment) && (!term || [payment.utr, payment.payer_name, payment.matched_invoice_number].some((value) => value?.toLowerCase().includes(term))));
  const selected = payments.find((payment) => payment.payment_id === selectedId) ?? null;

  const received = payments.reduce((sum, payment) => sum + toPaise(payment.amount), 0) / 100;
  const due = payments.filter((payment) => payment.state === "partial").reduce((sum, payment) => sum + (payment.remaining ?? 0), 0);
  const excess = payments.filter((payment) => payment.state === "overpaid").reduce((sum, payment) => sum + payment.excess, 0);

  function changeFilter(value: Filter) {
    setFilter(value);
    router.replace(value === "all" ? pathname : `${pathname}?filter=${value}`, { scroll: false });
  }

  return (
    <div className="page">
      <PageHeader eyebrow="Receivables" title="Payments" description="Bank and UPI payments matched against posted invoices." />

      <section className="metrics-grid compact" aria-label="Payment metrics">
        <MetricCard label="Received" icon="rupee" tone="primary" loading={status.loading} value={formatINR(received)} detail={`${payments.length} payments`} />
        <MetricCard label="Still due on partials" icon="clock" tone="warning" loading={status.loading} value={formatINR(due)} detail={`${counts.partial} partial payments`} />
        <MetricCard label="Excess to reconcile" icon="alert" tone="warning" loading={status.loading} value={formatINR(excess)} detail={`${counts.overpaid} overpayments`} />
        <MetricCard label="Unmatched" icon="search" tone="info" loading={status.loading} value={counts.unmatched} detail="Need a manual match" />
      </section>

      <div className="grid-sidebar">
        <div>
          <div className="toolbar">
            <Tabs label="Filter payments" value={filter} onChange={changeFilter} tabs={FILTERS.map((item) => ({ value: item.value, label: item.label, count: counts[item.value] }))} />
            <SearchInput label="Search payments" value={query} onChange={setQuery} placeholder="UTR, payer, invoice" />
          </div>
          {status.staleError && <InlineNotice>Showing the last loaded payments. {status.staleError}</InlineNotice>}
          <Card padded={false}>
            {status.loading ? (
              <LoadingSkeleton rows={5} variant="table" />
            ) : status.error ? (
              <ErrorState message={status.error} onRetry={() => void data.refresh()} />
            ) : (
              <PaymentTable
                payments={visible}
                selectedId={selectedId}
                onSelect={(payment) => setSelectedId(payment.payment_id)}
                empty={<EmptyState icon="payments" title={payments.length === 0 ? "No payments yet" : "No payments in this view"} message={payments.length === 0 ? "Import a CSV to match payments to invoices." : term ? `Nothing matches “${query}”.` : undefined} />}
              />
            )}
          </Card>
        </div>
        <CsvUpload onReviewUnmatched={() => changeFilter("unmatched")} />
      </div>

      <DetailDrawer open={Boolean(selected)} title={selected ? `Payment ${selected.utr}` : ""} subtitle={selected?.payer_name} onClose={() => setSelectedId(null)}>
        {selected && <PaymentDetail payment={selected} />}
      </DetailDrawer>
    </div>
  );
}

export default function PaymentsPage() {
  return (
    <Suspense fallback={<div className="page"><LoadingSkeleton rows={5} variant="table" /></div>}>
      <PaymentsView />
    </Suspense>
  );
}
