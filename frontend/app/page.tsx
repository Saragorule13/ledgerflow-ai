"use client";

import Link from "next/link";
import { useMemo } from "react";
import { ActivityChart } from "../components/domain/ActivityChart";
import { ActivityTimeline } from "../components/domain/ActivityTimeline";
import { ApprovalCard } from "../components/domain/Tables";
import { useUpload } from "../components/upload/UploadModal";
import { StatusBadge } from "../components/ui/Badges";
import { EmptyState, ErrorState, InlineNotice, LoadingSkeleton } from "../components/ui/Feedback";
import { Icon, type IconName } from "../components/ui/Icon";
import { Avatar, Card, MetricCard, PageHeader } from "../components/ui/Layout";
import { useChat } from "../lib/chat";
import { useData, useResources } from "../lib/data";
import { buildActivity, buildQueueItems, buildVendors, outstandingAmount, runsByDay, statusPriority, type PaymentState } from "../lib/domain";
import { formatCompactINR, formatINR, formatRelative, plural, toPaise } from "../lib/format";

type Attention = { key: string; count: number; title: string; detail: string; href: string; icon: IconName; tone: "warning" | "danger" | "info" };

export default function OverviewPage() {
  const data = useData();
  const chat = useChat();
  const { openUpload } = useUpload();
  const status = useResources(["runs", "approvals", "payments", "invoices"]);

  const runs = useMemo(() => data.runs.data ?? [], [data.runs.data]);
  const activeRuns = useMemo(() => runs.filter((run) => run.status !== "archived"), [runs]);
  const payments = data.paymentViews;
  const queue = useMemo(() => buildQueueItems(runs, payments, data.reminders), [runs, payments, data.reminders]);

  const actionable = useMemo(
    () =>
      queue
        .filter((item) => item.reminder?.status === "needs_approval" || (item.kind === "invoice" ? item.status === "needs_approval" || item.status === "held" : item.status === "overpaid"))
        .sort((a, b) => statusPriority(a) - statusPriority(b) || new Date(b.receivedAt).getTime() - new Date(a.receivedAt).getTime()),
    [queue],
  );

  const counts = useMemo(() => {
    const byState = (state: PaymentState) => payments.filter((payment) => payment.state === state);
    return {
      held: activeRuns.filter((run) => run.status === "held").length,
      needsApproval: activeRuns.filter((run) => run.status === "needs_approval").length,
      posted: activeRuns.filter((run) => run.status === "posted").length,
      matched: payments.filter((payment) => ["matched", "partial", "overpaid"].includes(payment.state)).length,
      partial: byState("partial"),
      overpaid: byState("overpaid"),
      unmatched: payments.filter((payment) => payment.state === "unmatched" || payment.state === "needs_clarification"),
      failedMessages: (data.inbox.data ?? []).filter((message) => message.processing_status === "failed").length,
    };
  }, [activeRuns, payments, data.inbox.data]);

  const outstanding = useMemo(() => outstandingAmount(data.invoices.data ?? [], payments), [data.invoices.data, payments]);
  const buckets = useMemo(() => runsByDay(runs), [runs]);
  const activity = useMemo(
    () => buildActivity({ audit: data.audit.data ?? [], runs, payments, inbox: data.inbox.data ?? [] }).slice(0, 8),
    [data.audit.data, runs, payments, data.inbox.data],
  );
  const vendors = useMemo(() => buildVendors(runs, payments, data.contacts.data ?? []).slice(0, 5), [runs, payments, data.contacts.data]);

  const candidates: Attention[] = [
    { key: "held", count: counts.held, title: plural(counts.held, "invoice") + " held", detail: "Failed a validation check. Override with a reason or reject.", href: "/approvals?tab=held", icon: "shield", tone: "warning" },
    { key: "approve", count: counts.needsApproval, title: plural(counts.needsApproval, "invoice") + " to approve", detail: "Passed every check and waiting for a decision.", href: "/approvals?tab=needs_approval", icon: "approvals", tone: "info" },
    { key: "reminders", count: data.reminders.length, title: plural(data.reminders.length, "reminder") + " to approve", detail: "Partial payments with a balance still due.", href: "/payments?filter=partial", icon: "bell", tone: "info" },
    { key: "overpaid", count: counts.overpaid.length, title: plural(counts.overpaid.length, "overpayment"), detail: "Received more than the invoice total. Needs reconciliation.", href: "/payments?filter=overpaid", icon: "alert", tone: "warning" },
    { key: "unmatched", count: counts.unmatched.length, title: plural(counts.unmatched.length, "unmatched payment"), detail: "Could not be linked to an open invoice.", href: "/payments?filter=unmatched", icon: "rupee", tone: "info" },
    { key: "failed", count: counts.failedMessages, title: plural(counts.failedMessages, "failed WhatsApp message"), detail: "Processing stopped. Check the error and resend.", href: "/inbox", icon: "chat", tone: "danger" },
  ];
  const attention = candidates.filter((item) => item.count > 0);

  const headline = status.loading
    ? "Loading the latest invoices, payments, and messages…"
    : attention.length === 0
      ? "Nothing needs your attention. New invoices and payments will appear here."
      : `${attention.slice(0, 3).map((item) => item.title).join(", ")}${outstanding > 0 ? `. ${formatINR(outstanding)} outstanding on posted invoices.` : "."}`;

  const paymentTotals = (state: PaymentState) => payments.filter((payment) => payment.state === state).reduce((sum, payment) => sum + toPaise(payment.amount), 0) / 100;

  return (
    <div className="page">
      <PageHeader
        eyebrow="Overview"
        title="What needs attention right now?"
        description={headline}
        actions={
          <>
            <button type="button" className="btn btn-primary" onClick={() => openUpload("invoice")}>
              <Icon name="upload" size={15} /> Upload invoice
            </button>
            <Link className="btn btn-secondary" href="/approvals">
              Open approval queue
            </Link>
          </>
        }
      />

      {status.error && <ErrorState message={status.error} onRetry={() => void data.refresh()} />}
      {status.staleError && <InlineNotice>Some data could not be refreshed: {status.staleError}</InlineNotice>}

      <Link href="/inbox" className="simulator-callout">
        <span className="simulator-callout-icon" aria-hidden="true">
          <Icon name="chat" size={18} />
        </span>
        <span>
          <strong>LedgerFlow WhatsApp Simulator</strong>
          <small>{chat.messages.length ? `${plural(chat.messages.filter((message) => message.kind !== "divider").length, "message")} in this session${chat.busy ? " · processing" : ""}` : "Send an invoice the way a vendor would and approve it from the chat."}</small>
        </span>
        {chat.unread > 0 && <span className="nav-badge whatsapp">{chat.unread}</span>}
        <span className="simulator-callout-cta">
          Open simulator <Icon name="arrowRight" size={14} />
        </span>
      </Link>

      {!status.loading && attention.length > 0 && (
        <section aria-label="Needs attention" className="attention-grid">
          {attention.map((item) => (
            <Link key={item.key} href={item.href} className={`attention-card tone-${item.tone}`}>
              <span className="attention-icon" aria-hidden="true">
                <Icon name={item.icon} size={17} />
              </span>
              <span className="attention-body">
                <strong>{item.title}</strong>
                <small>{item.detail}</small>
              </span>
              <Icon name="chevronRight" size={16} />
            </Link>
          ))}
        </section>
      )}

      <section className="metrics-grid" aria-label="Key metrics">
        <MetricCard label="Pending approvals" icon="approvals" tone="warning" loading={status.loading} value={counts.held + counts.needsApproval + data.reminders.length} detail={`${counts.held} held · ${counts.needsApproval} ready · ${data.reminders.length} reminders`} href="/approvals" />
        <MetricCard label="Invoices processed" icon="invoice" tone="primary" loading={status.loading} value={activeRuns.length} detail={`${counts.posted} posted to ledger`} href="/invoices" />
        <MetricCard label="Payments matched" icon="checkCircle" tone="success" loading={status.loading} value={counts.matched} detail={`of ${payments.length} recorded`} href="/payments" />
        <MetricCard label="Outstanding" icon="rupee" tone="primary" loading={status.loading} value={formatCompactINR(outstanding)} detail="On posted invoices, net of payments" />
        <MetricCard label="Partial payments" icon="clock" tone="warning" loading={status.loading} value={counts.partial.length} detail={formatINR(counts.partial.reduce((sum, payment) => sum + (payment.remaining ?? 0), 0)) + " still due"} href="/payments?filter=partial" />
        <MetricCard label="Overpayments" icon="alert" tone="warning" loading={status.loading} value={counts.overpaid.length} detail={counts.overpaid.length ? `${formatINR(counts.overpaid.reduce((sum, payment) => sum + payment.excess, 0))} to reconcile` : "None to reconcile"} href="/payments?filter=overpaid" />
        <MetricCard label="WhatsApp messages" icon="chat" tone="info" loading={data.inbox.loading && !data.inbox.data} value={(data.inbox.data ?? []).length} detail={data.inbox.error && !data.inbox.data ? "Inbox unavailable" : "Most recent 50 received"} href="/inbox" />
      </section>

      <div className="grid-2">
        <Card title="Approval queue" subtitle="Highest priority first" action={<Link className="text-link small" href="/approvals">View all</Link>}>
          {status.loading ? (
            <LoadingSkeleton rows={4} />
          ) : actionable.length === 0 ? (
            <EmptyState compact title="Queue is clear" message="No invoices or reminders are waiting for a decision." />
          ) : (
            <div className="approval-card-list">
              {actionable.slice(0, 5).map((item) => (
                <ApprovalCard key={item.key} item={item} href={item.kind === "invoice" ? `/approvals?run=${encodeURIComponent(item.run.run_id)}` : `/payments?q=${encodeURIComponent(item.payment.utr)}`} />
              ))}
              {actionable.length > 5 && <p className="muted small center">+{actionable.length - 5} more in the queue</p>}
            </div>
          )}
        </Card>

        <Card title="Invoice processing activity" subtitle="Last 14 days, by current status">
          {status.loading ? (
            <LoadingSkeleton rows={3} />
          ) : activeRuns.length === 0 ? (
            <EmptyState compact icon="trend" title="No invoices yet" message="Upload an invoice or send one in the simulator." />
          ) : (
            <ActivityChart buckets={buckets} />
          )}
        </Card>
      </div>

      <div className="grid-3">
        <Card title="Payment matching" subtitle={`${payments.length} payments recorded`} action={<Link className="text-link small" href="/payments">Open</Link>}>
          {status.loading ? (
            <LoadingSkeleton rows={3} />
          ) : payments.length === 0 ? (
            <EmptyState compact icon="payments" title="No payments yet" message="Upload a bank or UPI CSV to match payments." action={<button type="button" className="btn btn-secondary btn-sm" onClick={() => openUpload("payments")}>Upload payment CSV</button>} />
          ) : (
            <ul className="match-summary">
              {(["matched", "partial", "overpaid", "unmatched", "needs_clarification"] as PaymentState[]).map((state) => {
                const count = payments.filter((payment) => payment.state === state).length;
                return (
                  <li key={state}>
                    <StatusBadge status={state} size="sm" />
                    <span className="match-bar" aria-hidden="true">
                      <span className={`tone-bg-${state}`} style={{ width: `${(count / Math.max(payments.length, 1)) * 100}%` }} />
                    </span>
                    <strong>{count}</strong>
                    <span className="muted small">{formatCompactINR(paymentTotals(state))}</span>
                  </li>
                );
              })}
            </ul>
          )}
        </Card>

        <Card title="Recent activity" subtitle="Audit events, invoices, payments, and messages" action={<Link className="text-link small" href="/audit">Audit trail</Link>}>
          {status.loading ? <LoadingSkeleton rows={4} /> : activity.length === 0 ? <EmptyState compact icon="audit" title="No activity yet" /> : <ActivityTimeline entries={activity.map((item) => ({ id: item.id, at: item.at, title: item.title, detail: item.detail, tone: item.tone, href: item.href }))} />}
        </Card>

        <Card title="Vendor activity" subtitle="Most recent first" action={<span className="action-group"><Link className="text-link small" href="/reports">Reports</Link><Link className="text-link small" href="/vendors">All vendors</Link></span>}>
          {status.loading ? (
            <LoadingSkeleton rows={4} />
          ) : vendors.length === 0 ? (
            <EmptyState compact icon="vendors" title="No vendors yet" />
          ) : (
            <ul className="vendor-list">
              {vendors.map((vendor) => (
                <li key={vendor.name}>
                  <Avatar name={vendor.name} size={32} />
                  <div>
                    <strong>{vendor.name}</strong>
                    <span className="muted small">
                      {plural(vendor.invoices, "invoice")} · {formatRelative(vendor.lastActivity)}
                    </span>
                  </div>
                  {vendor.held > 0 ? <StatusBadge status="held" size="sm" label={`${vendor.held} held`} /> : vendor.pending > 0 ? <StatusBadge status="needs_approval" size="sm" label={`${vendor.pending} to approve`} /> : <span className="muted small">{formatCompactINR(vendor.postedTotal)}</span>}
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </div>
  );
}
