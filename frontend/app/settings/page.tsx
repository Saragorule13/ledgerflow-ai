"use client";

import { useState } from "react";
import { TallyMappingSettings } from "../../components/domain/TallyExport";
import { StatusBadge } from "../../components/ui/Badges";
import { ConfirmationDialog } from "../../components/ui/Dialogs";
import { Icon } from "../../components/ui/Icon";
import { Card, PageHeader } from "../../components/ui/Layout";
import { useToast } from "../../components/ui/Toast";
import { api } from "../../lib/api";
import { useChat } from "../../lib/chat";
import { POLL_INTERVAL_MS, useData, type ResourceKey } from "../../lib/data";
import { formatRelative } from "../../lib/format";

const ENDPOINTS: { key: ResourceKey; route: string; purpose: string }[] = [
  { key: "health", route: "GET /health", purpose: "API and database status" },
  { key: "approvals", route: "GET /approvals/pending", purpose: "Pending invoices and reminders" },
  { key: "runs", route: "GET /runs", purpose: "Every approval run, all statuses" },
  { key: "invoices", route: "GET /invoices", purpose: "Ledger entries" },
  { key: "payments", route: "GET /payments", purpose: "Payments with reminder status" },
  { key: "audit", route: "GET /audit-events", purpose: "Audit trail" },
  { key: "inbox", route: "GET /dev/whatsapp/inbox", purpose: "Recorded WhatsApp messages" },
  { key: "contacts", route: "GET /dev/whatsapp/contacts", purpose: "Connected WhatsApp vendors" },
];

export default function SettingsPage() {
  const data = useData();
  const chat = useChat();
  const toast = useToast();
  const [confirmArchive, setConfirmArchive] = useState(false);

  return (
    <div className="page">
      <PageHeader eyebrow="Workspace" title="Settings" description="Connection status and demo tools for this local workspace." />

      <div className="grid-2">
        <Card title="Backend connection" subtitle={`Data refreshes every ${POLL_INTERVAL_MS / 1000}s while this tab is visible`} action={<button type="button" className="btn btn-secondary btn-sm" onClick={() => void data.refresh()} disabled={data.refreshing}><Icon name="refresh" size={14} className={data.refreshing ? "spin" : ""} /> Check now</button>}>
          <ul className="endpoint-list">
            {ENDPOINTS.map((endpoint) => {
              const resource = data[endpoint.key];
              const state = resource.error ? "failed" : resource.updatedAt ? "processed" : "queued";
              return (
                <li key={endpoint.key}>
                  <div>
                    <span className="mono strong">{endpoint.route}</span>
                    <span className="muted small">{endpoint.purpose}</span>
                    {resource.error && <span className="field-error small">{resource.error}</span>}
                  </div>
                  <div className="endpoint-status">
                    <StatusBadge status={state} size="sm" label={resource.error ? "Error" : resource.updatedAt ? "OK" : "Waiting"} />
                    {resource.updatedAt && <span className="muted small">{formatRelative(new Date(resource.updatedAt).toISOString())}</span>}
                  </div>
                </li>
              );
            })}
          </ul>
          <p className="muted small">
            Requests go through the Next.js <code>/backend</code> rewrite to <code>BACKEND_URL</code> (default <code>127.0.0.1:8000</code>). The API key is added on the Next.js server and never reaches the browser.
          </p>
        </Card>

        <div className="stack">
          <Card title="WhatsApp Simulator" subtitle="Conversation state is kept in this browser tab only">
            <p className="muted small">{chat.messages.length} messages in the current session.</p>
            <button type="button" className="btn btn-secondary btn-sm" onClick={chat.reset} disabled={chat.busy || chat.messages.length === 0}>
              <Icon name="reset" size={14} /> Reset conversation
            </button>
          </Card>

          <Card title="Demo data" subtitle="POST /dev/approvals/archive-demo">
            <p className="muted small">Archives pending runs whose invoice number starts with DEMO-. Audit history is kept and nothing is deleted. Only works when the backend runs with APP_ENV=local.</p>
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => setConfirmArchive(true)}>
              <Icon name="layers" size={14} /> Archive demo runs
            </button>
          </Card>

          <Card title="TallyPrime" subtitle="Ledger names used in exported purchase vouchers">
            <div id="tally">
              <TallyMappingSettings />
            </div>
          </Card>

          <Card title="Operator" subtitle="Authentication">
            <p className="muted small">This backend has no sign-in. Approvals are recorded as the dashboard operator. Add authentication before exposing it beyond localhost.</p>
          </Card>
        </div>
      </div>

      <ConfirmationDialog
        open={confirmArchive}
        title="Archive pending demo runs?"
        description="Pending and held runs numbered DEMO-* move to Archived. This cannot be undone from the dashboard."
        confirmLabel="Archive"
        tone="warning"
        onClose={() => setConfirmArchive(false)}
        onConfirm={async () => {
          const result = await api.archiveDemoRuns();
          toast.success("Demo runs archived", `${result.archived_count} run(s) archived.`);
          await data.refresh();
        }}
      />
    </div>
  );
}
