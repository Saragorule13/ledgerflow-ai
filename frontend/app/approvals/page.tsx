"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useMemo, useState } from "react";
import { ReminderActions, RunActions } from "../../components/domain/ApprovalActions";
import { InvoiceDetail } from "../../components/domain/InvoiceDetail";
import { PaymentDetail } from "../../components/domain/PaymentDetail";
import { RuleResultList } from "../../components/domain/RuleResultList";
import { PaymentBalance, PaymentStateBadge } from "../../components/domain/Tables";
import { useUpload } from "../../components/upload/UploadModal";
import { ConfidenceBadge, StatusBadge } from "../../components/ui/Badges";
import { DataTable, type Column } from "../../components/ui/DataTable";
import { DetailDrawer } from "../../components/ui/Dialogs";
import { EmptyState, ErrorState, InlineNotice, LoadingSkeleton } from "../../components/ui/Feedback";
import { Icon } from "../../components/ui/Icon";
import { Avatar, PageHeader, SearchInput, Tabs } from "../../components/ui/Layout";
import { useData, useResources } from "../../lib/data";
import { buildQueueItems, matchesTab, statusPriority, type QueueItem, type QueueTab } from "../../lib/domain";
import { formatDateTime, formatINR, formatRelative } from "../../lib/format";

const TABS: { value: QueueTab; label: string }[] = [
  { value: "all", label: "All" },
  { value: "needs_approval", label: "Needs approval" },
  { value: "held", label: "Held" },
  { value: "partial", label: "Partial payment" },
  { value: "overpaid", label: "Overpaid" },
  { value: "rejected", label: "Rejected" },
  { value: "posted", label: "Posted" },
];

type SortKey = "newest" | "amount" | "confidence" | "status";

function ApprovalQueue() {
  const data = useData();
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const { openUpload } = useUpload();
  const status = useResources(["runs", "approvals", "payments"]);

  const tabParam = params.get("tab") as QueueTab | null;
  const [tab, setTab] = useState<QueueTab>(tabParam && TABS.some((item) => item.value === tabParam) ? tabParam : "all");
  const [query, setQuery] = useState(params.get("q") ?? "");
  const [sort, setSort] = useState<SortKey>("newest");
  const selectedRun = params.get("run");
  const selectedPayment = params.get("payment");

  const items = useMemo(() => buildQueueItems(data.runs.data ?? [], data.paymentViews, data.reminders), [data.runs.data, data.paymentViews, data.reminders]);

  const counts = useMemo(() => Object.fromEntries(TABS.map((item) => [item.value, items.filter((entry) => matchesTab(entry, item.value)).length])) as Record<QueueTab, number>, [items]);

  const visible = useMemo(() => {
    const term = query.trim().toLowerCase();
    const filtered = items.filter((item) => matchesTab(item, tab) && (!term || item.search.includes(term)));
    const sorters: Record<SortKey, (a: QueueItem, b: QueueItem) => number> = {
      newest: (a, b) => new Date(b.receivedAt).getTime() - new Date(a.receivedAt).getTime(),
      amount: (a, b) => (b.amount ?? -1) - (a.amount ?? -1),
      confidence: (a, b) => (a.confidence ?? 2) - (b.confidence ?? 2),
      status: (a, b) => statusPriority(a) - statusPriority(b) || new Date(b.receivedAt).getTime() - new Date(a.receivedAt).getTime(),
    };
    return [...filtered].sort(sorters[sort]);
  }, [items, tab, query, sort]);

  const setParam = useCallback(
    (updates: Record<string, string | null>) => {
      const next = new URLSearchParams(params.toString());
      for (const [key, value] of Object.entries(updates)) {
        if (value === null) next.delete(key);
        else next.set(key, value);
      }
      const query = next.toString();
      router.replace(`${pathname}${query ? `?${query}` : ""}`, { scroll: false });
    },
    [params, pathname, router],
  );

  const selected = items.find((item) => (item.kind === "invoice" ? item.run.run_id === selectedRun : String(item.payment.payment_id) === selectedPayment)) ?? null;
  const selectedKey = selected?.key ?? null;
  const close = () => setParam({ run: null, payment: null });

  const columns: Column<QueueItem>[] = [
    {
      key: "vendor",
      header: "Vendor",
      render: (item) => (
        <div className="cell-vendor">
          <Avatar name={item.vendor} size={30} tone={item.kind === "invoice" ? "primary" : "success"} />
          <div>
            <span className="strong">{item.vendor}</span>
            <span className="muted small mono">{item.reference}</span>
          </div>
        </div>
      ),
    },
    { key: "amount", header: "Amount", align: "right", render: (item) => <span className="strong">{formatINR(item.amount)}</span> },
    {
      key: "confidence",
      header: "Confidence",
      render: (item) => (item.kind === "invoice" ? <ConfidenceBadge value={item.confidence} compact /> : <span className="muted small">—</span>),
      hideOnMobile: true,
    },
    {
      key: "rules",
      header: "Rule results",
      render: (item) =>
        item.kind === "invoice" ? (
          item.rules.total === 0 ? (
            <span className="muted small">Not run</span>
          ) : (
            <RuleResultList rules={item.run.rule_results} compact />
          )
        ) : (
          <PaymentBalance payment={item.payment} />
        ),
    },
    {
      key: "status",
      header: "Status",
      render: (item) =>
        item.kind === "invoice" ? (
          <div className="cell-stack">
            <StatusBadge status={item.status} />
            {item.reminder?.status === "needs_approval" && <StatusBadge size="sm" status="reminder_pending" />}
          </div>
        ) : (
          <div className="cell-stack">
            <PaymentStateBadge payment={item.payment} />
            {item.reminder?.status === "needs_approval" && <StatusBadge size="sm" status="reminder_pending" />}
          </div>
        ),
    },
    { key: "source", header: "Source", render: (item) => <span className="small">{item.source}<br /><span className="muted">{item.kind === "invoice" ? item.channel : "UTR " + item.channel}</span></span>, hideOnMobile: true },
    { key: "received", header: "Received", render: (item) => <time dateTime={item.receivedAt} title={formatDateTime(item.receivedAt)}>{formatRelative(item.receivedAt)}</time> },
  ];

  return (
    <div className="page">
      <PageHeader
        eyebrow="Review workspace"
        title="Approval Queue"
        description="Every invoice and payment decision in one place. Nothing is posted without an explicit approval."
        actions={
          <button type="button" className="btn btn-primary" onClick={() => openUpload("invoice")}>
            <Icon name="upload" size={15} /> Upload invoice
          </button>
        }
      />

      <div className="toolbar">
        <Tabs label="Filter approvals" value={tab} onChange={(value) => { setTab(value); setParam({ tab: value === "all" ? null : value }); }} tabs={TABS.map((item) => ({ ...item, count: counts[item.value] }))} />
        <div className="toolbar-right">
          <SearchInput label="Search approvals" value={query} onChange={setQuery} placeholder="Invoice, vendor, GSTIN, run ID" />
          <label className="select-wrap">
            <span className="visually-hidden">Sort by</span>
            <Icon name="sort" size={14} />
            <select value={sort} onChange={(event) => setSort(event.target.value as SortKey)}>
              <option value="newest">Newest</option>
              <option value="amount">Amount</option>
              <option value="confidence">Lowest confidence</option>
              <option value="status">Status priority</option>
            </select>
          </label>
        </div>
      </div>

      {status.staleError && <InlineNotice>Showing the last loaded queue. {status.staleError}</InlineNotice>}

      <section className="card" aria-live="polite">
        {status.loading ? (
          <LoadingSkeleton rows={6} variant="table" />
        ) : status.error ? (
          <ErrorState message={status.error} onRetry={() => void data.refresh()} />
        ) : (
          <DataTable
            caption="Approval queue"
            columns={columns}
            rows={visible}
            rowKey={(item) => item.key}
            selectedKey={selectedKey}
            onRowClick={(item) => setParam(item.kind === "invoice" ? { run: item.run.run_id, payment: null } : { payment: String(item.payment.payment_id), run: null })}
            empty={
              <EmptyState
                icon={query ? "search" : "checkCircle"}
                title={query ? "No matches" : tab === "all" ? "Nothing here yet" : `No ${TABS.find((item) => item.value === tab)?.label.toLowerCase()} items`}
                message={query ? `Nothing in this view matches “${query}”.` : "Upload an invoice or send one in the WhatsApp Simulator to start."}
                action={query ? <button type="button" className="btn btn-secondary btn-sm" onClick={() => setQuery("")}>Clear search</button> : undefined}
              />
            }
          />
        )}
      </section>

      <DetailDrawer
        open={Boolean(selected)}
        wide={selected?.kind === "invoice"}
        title={selected ? (selected.kind === "invoice" ? `${selected.reference}` : `Payment ${selected.payment.utr}`) : ""}
        subtitle={selected?.vendor}
        onClose={close}
        footer={
          selected?.kind === "invoice" && (selected.status === "needs_approval" || selected.status === "held") ? (
            <RunActions run={selected.run} onDone={(action) => { if (action !== "override") close(); }} />
          ) : selected?.kind === "invoice" && selected.reminder?.status === "needs_approval" ? (
            <ReminderActions
              reminderId={selected.reminder.reminder_id}
              message={selected.reminder.message}
              payer={selected.reminder.payer_name ?? selected.vendor}
              amountDue={selected.reminder.amount_due}
              onDone={close}
            />
          ) : undefined
        }
      >
        {selected?.kind === "invoice" && selected.reminder?.status === "needs_approval" && (
          <div className="callout callout-warning">
            <Icon name="clock" size={16} />
            <div>
              <strong>Payment reminder waiting for approval.</strong> {formatINR(selected.reminder.amount_due)} is outstanding on {selected.reference}. Nothing is sent until you approve.
              <blockquote className="reminder-preview">
                <Icon name="chat" size={14} />
                <p>{selected.reminder.message}</p>
              </blockquote>
            </div>
          </div>
        )}
        {selected?.kind === "invoice" && <InvoiceDetail runId={selected.run.run_id} showActions={false} />}
        {selected?.kind === "payment" && <PaymentDetail payment={selected.payment} />}
      </DetailDrawer>
    </div>
  );
}

export default function ApprovalsPage() {
  return (
    <Suspense fallback={<div className="page"><LoadingSkeleton rows={6} variant="table" /></div>}>
      <ApprovalQueue />
    </Suspense>
  );
}
