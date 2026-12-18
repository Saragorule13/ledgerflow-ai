"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { api, errorMessage, type RunDetail } from "../../lib/api";
import { useData } from "../../lib/data";
import { channelLabel, failedRules, invoiceBalance, sourceLabel, supplierGstin, supplierName } from "../../lib/domain";
import { formatDate, formatDateTime, formatINR, formatPercent, humanize, shortId, toNumber, toPaise } from "../../lib/format";
import { usePreviews, type FilePreview } from "../../lib/previews";
import { ConfidenceBadge, StatusBadge, Tag } from "../ui/Badges";
import { EmptyState, ErrorState, InlineNotice, LoadingSkeleton } from "../ui/Feedback";
import { Icon } from "../ui/Icon";
import { KeyValue } from "../ui/Layout";
import { ActivityTimeline, type TimelineEntry } from "./ActivityTimeline";
import { RunActions } from "./ApprovalActions";
import { RuleResultList } from "./RuleResultList";
import { TallyDebitNotePanel, TallyExportPanel } from "./TallyExport";
import { ZohoBillPanel } from "./ZohoBooks";

export function InvoicePreview({ preview }: { preview: FilePreview | null }) {
  if (!preview) {
    return (
      <div className="invoice-preview empty">
        <EmptyState
          compact
          icon="file"
          title="Original document not available"
          message="The backend does not store a link to the uploaded file. Files uploaded in this browser session are previewed here."
        />
      </div>
    );
  }
  if (preview.mime === "application/pdf") {
    return (
      <div className="invoice-preview">
        <object data={preview.url} type="application/pdf" aria-label={`Preview of ${preview.name}`}>
          <a href={preview.url} target="_blank" rel="noreferrer">
            Open {preview.name}
          </a>
        </object>
      </div>
    );
  }
  if (preview.mime.startsWith("image/")) {
    return (
      <div className="invoice-preview">
        {/* Local object URL: next/image cannot optimise blob URLs. */}
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={preview.url} alt={`Uploaded invoice ${preview.name}`} />
      </div>
    );
  }
  return (
    <div className="invoice-preview empty">
      <EmptyState compact icon="file" title={preview.name} message="This file type cannot be previewed." />
    </div>
  );
}

function buildTimeline(detail: RunDetail): TimelineEntry[] {
  const failures = failedRules(detail.rule_results);
  const entries: TimelineEntry[] = [
    {
      id: "received",
      at: detail.created_at,
      title: `Received via ${channelLabel(detail)}`,
      detail: `${sourceLabel(detail.candidate)} · run ${shortId(detail.run_id)}`,
      tone: "info",
      icon: "upload",
    },
    {
      id: "rules",
      at: detail.created_at,
      title: failures.length ? `Held by ${failures.length} validation check${failures.length === 1 ? "" : "s"}` : "All validation checks passed",
      detail: failures.length ? failures.map((rule) => rule.reason).join(" ") : `${detail.rule_results.length} checks evaluated`,
      tone: failures.length ? "warning" : "success",
      icon: "shield",
    },
  ];
  for (const event of detail.audit_events) {
    const payload = event.payload ?? {};
    const reason = typeof payload.reason === "string" ? payload.reason : null;
    const actor = typeof payload.actor === "string" ? humanize(payload.actor) : "System";
    entries.push({
      id: `audit-${event.id}`,
      at: event.created_at,
      title: humanize(event.event_type),
      detail: reason ? `Reason: ${reason}` : undefined,
      meta: actor,
      tone: event.event_type.includes("rejected") ? "danger" : event.event_type.includes("posted") ? "success" : event.event_type.includes("override") ? "warning" : "neutral",
    });
  }
  if (detail.ledger_entry && !detail.audit_events.some((event) => event.event_type === "invoice_posted")) {
    entries.push({
      id: "ledger",
      at: detail.ledger_entry.created_at,
      title: `Ledger entry #${detail.ledger_entry.invoice_id}`,
      detail: formatINR(detail.ledger_entry.total_amount),
      tone: "success",
    });
  }
  return entries.sort((a, b) => new Date(a.at).getTime() - new Date(b.at).getTime());
}

/** Loads one run from GET /runs/{id} and renders the full review layout. */
export function InvoiceDetail({
  runId,
  onActionDone,
  showActions = true,
}: {
  runId: string;
  onActionDone?: () => void;
  /** Hide when the container (e.g. a drawer footer) renders the actions itself. */
  showActions?: boolean;
}) {
  const data = useData();
  const previews = usePreviews();
  const [detail, setDetail] = useState<RunDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const runsUpdatedAt = data.runs.updatedAt;

  const load = useCallback(async () => {
    try {
      setDetail(await api.run(runId));
      setError(null);
    } catch (caught) {
      setError(errorMessage(caught));
    }
  }, [runId]);

  // Reload whenever the shared store refreshes, e.g. after an approval.
  useEffect(() => {
    void load();
  }, [load, runsUpdatedAt]);

  if (error && !detail) return <ErrorState message={error} onRetry={() => void load()} />;
  if (!detail) return <LoadingSkeleton variant="detail" />;

  const candidate = detail.candidate ?? {};
  const lineItems = candidate.line_items ?? [];
  const preview = previews.get(detail.run_id);
  const failures = failedRules(detail.rule_results);
  const subtotalFromLines = lineItems.reduce((sum, item) => sum + toPaise((toNumber(item.quantity) ?? 0) * (toNumber(item.unit_price) ?? 0)), 0) / 100;
  const balance = candidate.invoice_number && detail.status === "posted" ? invoiceBalance(candidate.invoice_number, candidate.total_amount, data.paymentViews) : null;

  return (
    <div className="invoice-detail">
      {error && <InlineNotice>Showing the last loaded version. {error}</InlineNotice>}
      <div className="invoice-detail-head">
        <div>
          <div className="invoice-detail-tags">
            <StatusBadge status={detail.status} />
            <Tag icon="sparkle" tone="primary">{sourceLabel(candidate)}</Tag>
            <Tag icon={detail.sender_id ? "chat" : "upload"}>{channelLabel(detail)}</Tag>
            {preview && <Tag icon={preview.mime === "application/pdf" ? "file" : "image"}>{preview.mime === "application/pdf" ? "PDF" : "Image"}</Tag>}
          </div>
          <h3>{supplierName(candidate)}</h3>
          <p className="muted">
            {candidate.invoice_number ?? "No invoice number"} · received {formatDateTime(detail.created_at)}
          </p>
        </div>
        <div className="invoice-detail-total">
          <span>Invoice total</span>
          <strong>{formatINR(candidate.total_amount)}</strong>
          <ConfidenceBadge value={candidate.confidence ?? null} />
        </div>
      </div>

      {detail.status === "held" && (
        <div className="callout callout-warning">
          <Icon name="shield" size={16} />
          <div>
            <strong>Held by {failures.length} check{failures.length === 1 ? "" : "s"}.</strong> Review the reasons below. You can override with a recorded reason, or reject.
          </div>
        </div>
      )}
      {detail.status === "posted" && (
        <div className="callout callout-success">
          <Icon name="checkCircle" size={16} />
          <div>
            <strong>Posted to the ledger</strong>
            {detail.ledger_entry ? ` as entry #${detail.ledger_entry.invoice_id}` : ""}
            {detail.approved_at ? ` on ${formatDateTime(detail.approved_at)}` : ""}.
            {balance && (balance.excess > 0 ? ` Overpaid by ${formatINR(balance.excess)}, needs reconciliation.` : balance.paid > 0 ? ` ${formatINR(balance.paid)} received, ${formatINR(balance.due)} due.` : " No payment matched yet.")}
          </div>
        </div>
      )}
      {detail.status === "posted" && !detail.ledger_entry && (
        <InlineNotice tone="danger">This run is marked posted but has no ledger row. Check the audit trail.</InlineNotice>
      )}

      <div className="invoice-detail-grid">
        <section className="invoice-detail-preview" aria-label="Document preview">
          <InvoicePreview preview={preview} />
        </section>

        <section className="panel" aria-label="Extracted fields">
          <h4 className="panel-title">Extracted fields</h4>
          <dl className="kv-grid">
            <KeyValue label="Supplier">{supplierName(candidate)}</KeyValue>
            <KeyValue label="GSTIN" mono>
              {supplierGstin(candidate) ?? "Missing"}
            </KeyValue>
            <KeyValue label="Invoice number" mono>
              {candidate.invoice_number ?? "—"}
            </KeyValue>
            <KeyValue label="Invoice date">{formatDate(candidate.invoice_date)}</KeyValue>
            <KeyValue label="Currency">{candidate.currency ?? "INR"}</KeyValue>
            {candidate.place_of_supply && <KeyValue label="Place of supply">{candidate.place_of_supply}</KeyValue>}
            {candidate.reverse_charge && <KeyValue label="Reverse charge">Yes — manual review</KeyValue>}
            <KeyValue label="Run ID" mono>
              {shortId(detail.run_id)}
            </KeyValue>
          </dl>
          <dl className="totals">
            <div>
              <dt>Subtotal</dt>
              <dd>{formatINR(candidate.subtotal)}</dd>
            </div>
            {candidate.discount_amount && candidate.discount_amount !== "0.00" && (
              <div>
                <dt>Discount</dt>
                <dd>−{formatINR(candidate.discount_amount)}</dd>
              </div>
            )}
            {candidate.freight_amount && candidate.freight_amount !== "0.00" && (
              <div>
                <dt>Freight</dt>
                <dd>{formatINR(candidate.freight_amount)}</dd>
              </div>
            )}
            {candidate.other_charges_amount && candidate.other_charges_amount !== "0.00" && (
              <div>
                <dt>Other charges</dt>
                <dd>{formatINR(candidate.other_charges_amount)}</dd>
              </div>
            )}
            <div>
              <dt>Tax (GST)</dt>
              <dd>{formatINR(candidate.tax_amount)}</dd>
            </div>
            {candidate.cess_amount && candidate.cess_amount !== "0.00" && (
              <div>
                <dt>CESS</dt>
                <dd>{formatINR(candidate.cess_amount)}</dd>
              </div>
            )}
            <div className="totals-total">
              <dt>Total</dt>
              <dd>{formatINR(candidate.total_amount)}</dd>
            </div>
          </dl>
        </section>
      </div>

      <section className="panel" aria-label="Line items">
        <div className="panel-title-row">
          <h4 className="panel-title">Line items</h4>
          {lineItems.length > 0 && <span className="muted small">Calculated subtotal {formatINR(subtotalFromLines)}</span>}
        </div>
        {lineItems.length === 0 ? (
          <EmptyState compact icon="invoice" title="No line items" message="This run was created without line-item extraction." />
        ) : (
          <div className="table-wrap">
            <table className="data-table compact">
              <caption className="visually-hidden">Extracted line items</caption>
              <thead>
                <tr>
                  <th scope="col">Description</th>
                  <th scope="col">HSN</th>
                  <th scope="col" className="align-right">Qty</th>
                  <th scope="col" className="align-right">Unit price</th>
                  <th scope="col" className="align-right">GST</th>
                  <th scope="col" className="align-right">Amount</th>
                  <th scope="col">Confidence</th>
                </tr>
              </thead>
              <tbody>
                {lineItems.map((item, index) => (
                  <tr key={index}>
                    <td data-label="Description">{item.description}</td>
                    <td data-label="HSN" className="mono">{item.hsn_code ?? "—"}</td>
                    <td data-label="Qty" className="align-right">{item.quantity}</td>
                    <td data-label="Unit price" className="align-right">{formatINR(item.unit_price)}</td>
                    <td data-label="GST" className="align-right">{item.tax_rate}%</td>
                    <td data-label="Amount" className="align-right">
                      {formatINR((toNumber(item.quantity) ?? 0) * (toNumber(item.unit_price) ?? 0))}
                    </td>
                    <td data-label="Confidence">
                      <ConfidenceBadge value={item.confidence} compact />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <div className="invoice-detail-grid">
        <section className="panel" aria-label="Validation">
          <div className="panel-title-row">
            <h4 className="panel-title">Validation</h4>
            <span className="muted small">
              {detail.rule_results.length - failures.length}/{detail.rule_results.length} checks passed
            </span>
          </div>
          <RuleResultList rules={detail.rule_results} />
        </section>
        <section className="panel" aria-label="Audit timeline">
          <div className="panel-title-row">
            <h4 className="panel-title">Audit timeline</h4>
            <Link className="text-link small" href={`/audit?q=${encodeURIComponent(detail.run_id)}`}>
              Open in audit trail
            </Link>
          </div>
          <ActivityTimeline entries={buildTimeline(detail)} relative={false} />
          {typeof candidate.confidence === "number" && (
            <p className="muted small">Model-reported extraction confidence: {formatPercent(candidate.confidence)}.</p>
          )}
        </section>
      </div>

      {detail.status === "posted" && <TallyExportPanel runId={detail.run_id} />}
      {detail.status === "posted" && <ZohoBillPanel runId={detail.run_id} />}
      {detail.status === "posted" && <TallyDebitNotePanel runId={detail.run_id} />}

      {showActions && (detail.status === "needs_approval" || detail.status === "held") && (
        <div className="invoice-detail-actions">
          <p className="muted small">
            <Icon name="shield" size={13} /> Nothing is posted without an explicit approval.
          </p>
          <RunActions run={detail} onDone={() => onActionDone?.()} />
        </div>
      )}
    </div>
  );
}
