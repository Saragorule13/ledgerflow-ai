"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Fragment, Suspense, useMemo, useState } from "react";
import { StatusBadge } from "../../components/ui/Badges";
import { EmptyState, ErrorState, InlineNotice, LoadingSkeleton } from "../../components/ui/Feedback";
import { Icon } from "../../components/ui/Icon";
import { Card, PageHeader, SearchInput } from "../../components/ui/Layout";
import { useData, useResources } from "../../lib/data";
import { buildActivity, type ActivityCategory, type ActivityItem } from "../../lib/domain";
import { formatDateTime, humanize, redactText, shortId } from "../../lib/format";

const FILTERS: { value: ActivityCategory; label: string }[] = [
  { value: "invoice", label: "Invoice" },
  { value: "payment", label: "Payment" },
  { value: "whatsapp", label: "WhatsApp" },
  { value: "approval", label: "Approval" },
  { value: "rejection", label: "Rejection" },
  { value: "posting", label: "Posting" },
];

const ORIGIN_LABEL: Record<ActivityItem["origin"], string> = {
  audit_events: "Audit event",
  approval_runs: "Run record",
  payments: "Payment record",
  whatsapp_messages: "WhatsApp record",
};

/** Mask phone numbers before showing a payload; keep the structure readable. */
function safePayload(payload: Record<string, unknown>): string {
  return redactText(JSON.stringify(payload, null, 2));
}

function AuditTrail() {
  const data = useData();
  const params = useSearchParams();
  const status = useResources(["audit", "runs", "payments"]);
  const [query, setQuery] = useState(params.get("q") ?? "");
  const [active, setActive] = useState<Set<ActivityCategory>>(new Set());
  const [auditOnly, setAuditOnly] = useState(false);
  const [expanded, setExpanded] = useState<string | null>(null);

  const items = useMemo(
    () => buildActivity({ audit: data.audit.data ?? [], runs: data.runs.data ?? [], payments: data.paymentViews, inbox: data.inbox.data ?? [] }),
    [data.audit.data, data.runs.data, data.paymentViews, data.inbox.data],
  );
  const term = query.trim().toLowerCase();
  const visible = items.filter(
    (item) =>
      (!auditOnly || item.origin === "audit_events") &&
      (active.size === 0 || active.has(item.category)) &&
      (!term || [item.title, item.detail, item.runId, item.actor, item.status].some((value) => value?.toLowerCase().includes(term))),
  );

  function toggle(category: ActivityCategory) {
    setActive((current) => {
      const next = new Set(current);
      if (next.has(category)) next.delete(category);
      else next.add(category);
      return next;
    });
  }

  return (
    <div className="page">
      <PageHeader
        eyebrow="Compliance"
        title="Audit Trail"
        description="Recorded audit events plus the invoice, payment, and WhatsApp records they relate to. Each row shows where it comes from."
      />
      <div className="toolbar">
        <div className="filter-chips" role="group" aria-label="Filter by type">
          {FILTERS.map((filter) => (
            <button key={filter.value} type="button" className={`filter-chip ${active.has(filter.value) ? "active" : ""}`} aria-pressed={active.has(filter.value)} onClick={() => toggle(filter.value)}>
              {active.has(filter.value) && <Icon name="check" size={12} />}
              {filter.label}
            </button>
          ))}
          {active.size > 0 && (
            <button type="button" className="text-link small" onClick={() => setActive(new Set())}>
              Clear
            </button>
          )}
        </div>
        <div className="toolbar-right">
          <label className="checkbox">
            <input type="checkbox" checked={auditOnly} onChange={(event) => setAuditOnly(event.target.checked)} />
            Audit events only
          </label>
          <SearchInput label="Search audit trail" value={query} onChange={setQuery} placeholder="Run ID, event, actor" />
        </div>
      </div>
      {status.staleError && <InlineNotice>Showing the last loaded events. {status.staleError}</InlineNotice>}
      <Card padded={false}>
        {status.loading ? (
          <LoadingSkeleton rows={8} variant="table" />
        ) : status.error ? (
          <ErrorState message={status.error} onRetry={() => void data.refresh()} />
        ) : visible.length === 0 ? (
          <EmptyState icon="audit" title="No events" message={term || active.size ? "No events match these filters." : "Events appear as invoices and payments are processed."} />
        ) : (
          <div className="table-wrap">
            <table className="data-table audit-table">
              <caption className="visually-hidden">Audit trail</caption>
              <thead>
                <tr>
                  <th scope="col">Time</th>
                  <th scope="col">Event</th>
                  <th scope="col">Run ID</th>
                  <th scope="col" className="hide-mobile">Actor / source</th>
                  <th scope="col">Status</th>
                  <th scope="col" className="hide-mobile">Related</th>
                  <th scope="col"><span className="visually-hidden">Details</span></th>
                </tr>
              </thead>
              <tbody>
                {visible.slice(0, 300).map((item) => {
                  const open = expanded === item.id;
                  return (
                    <Fragment key={item.id}>
                      <tr>
                        <td data-label="Time"><time dateTime={item.at}>{formatDateTime(item.at)}</time></td>
                        <td data-label="Event">
                          <span className="strong">{item.title}</span>
                          <span className={`origin-tag ${item.origin === "audit_events" ? "audit" : ""}`}>{ORIGIN_LABEL[item.origin]}</span>
                        </td>
                        <td data-label="Run ID" className="mono">{item.runId ? shortId(item.runId) : "—"}</td>
                        <td data-label="Actor" className="hide-mobile">{humanize(item.actor)}</td>
                        <td data-label="Status"><StatusBadge status={item.status} size="sm" /></td>
                        <td data-label="Related" className="hide-mobile">
                          {item.href ? <Link className="text-link small" href={item.href}>{item.detail}</Link> : <span className="small">{item.detail}</span>}
                        </td>
                        <td data-label="Details">
                          {item.payload && Object.keys(item.payload).length > 0 ? (
                            <button type="button" className="btn btn-ghost btn-sm" aria-expanded={open} onClick={() => setExpanded(open ? null : item.id)}>
                              {open ? "Hide" : "Payload"} <Icon name="chevronDown" size={12} className={open ? "flip" : ""} />
                            </button>
                          ) : (
                            <span className="muted small">—</span>
                          )}
                        </td>
                      </tr>
                      {open && item.payload && (
                        <tr className="payload-row">
                          <td colSpan={7}>
                            <pre className="payload">{safePayload(item.payload)}</pre>
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      {visible.length > 300 && <p className="muted small center">Showing the newest 300 of {visible.length} rows.</p>}
    </div>
  );
}

export default function AuditPage() {
  return (
    <Suspense fallback={<div className="page"><LoadingSkeleton rows={8} variant="table" /></div>}>
      <AuditTrail />
    </Suspense>
  );
}
