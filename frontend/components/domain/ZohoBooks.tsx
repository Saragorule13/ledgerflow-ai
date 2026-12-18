"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import {
  api,
  ApiError,
  errorMessage,
  type ZohoBillPreview,
  type ZohoMasters,
  type ZohoMappingSettings as ZohoMapping,
  type ZohoStatus,
} from "../../lib/api";
import { useData } from "../../lib/data";
import { formatDate, formatDateTime, formatINR } from "../../lib/format";
import { StatusBadge } from "../ui/Badges";
import { ConfirmationDialog } from "../ui/Dialogs";
import { ErrorState, InlineNotice, LoadingSkeleton } from "../ui/Feedback";
import { Icon } from "../ui/Icon";
import { Card, KeyValue } from "../ui/Layout";
import { useToast } from "../ui/Toast";

const TAX_RATES = ["5", "12", "18", "28"];
const ACCOUNT_FIELDS: {
  key: keyof Pick<
    ZohoMapping,
    "purchase_account_id" | "freight_account_id" | "other_charges_account_id" | "cess_account_id"
  >;
  label: string;
  required: boolean;
}[] = [
  { key: "purchase_account_id", label: "Purchase account", required: true },
  { key: "freight_account_id", label: "Freight account", required: false },
  { key: "other_charges_account_id", label: "Other-charges account", required: false },
  { key: "cess_account_id", label: "CESS account", required: false },
];

function emptyDraft(settings?: ZohoMapping): ZohoMapping {
  return {
    purchase_account_id: settings?.purchase_account_id ?? null,
    purchase_account_name: settings?.purchase_account_name ?? null,
    freight_account_id: settings?.freight_account_id ?? null,
    other_charges_account_id: settings?.other_charges_account_id ?? null,
    cess_account_id: settings?.cess_account_id ?? null,
    tax_map: settings?.tax_map ?? {},
    company_gstin: settings?.company_gstin ?? null,
    updated_at: settings?.updated_at ?? null,
  };
}

export function ZohoMappingSettings() {
  const toast = useToast();
  const [status, setStatus] = useState<ZohoStatus | null>(null);
  const [masters, setMasters] = useState<ZohoMasters | null>(null);
  const [draft, setDraft] = useState<ZohoMapping>(emptyDraft());
  const [error, setError] = useState<string | null>(null);
  const [mastersError, setMastersError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [mastersLoading, setMastersLoading] = useState(false);
  const [connecting, setConnecting] = useState(false);
  const [saving, setSaving] = useState(false);
  const [confirmDisconnect, setConfirmDisconnect] = useState(false);

  const loadMasters = useCallback(async () => {
    setMastersLoading(true);
    try {
      setMasters(await api.zohoMasters());
      setMastersError(null);
    } catch (caught) {
      setMastersError(errorMessage(caught));
    } finally {
      setMastersLoading(false);
    }
  }, []);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const body = await api.zohoStatus();
      setStatus(body);
      setDraft(emptyDraft(body.settings));
      setError(null);
      if (body.connected && body.organization_id) {
        void loadMasters();
      }
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setLoading(false);
    }
  }, [loadMasters]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    const flag = new URLSearchParams(window.location.search).get("zoho");
    if (flag === "connected") {
      toast.success("Zoho Books connected", "Choose the organization and map accounts and GST rates.");
    } else if (flag === "error") {
      toast.error("Zoho Books connection failed", "Check the environment configuration and try again.");
    }
    // Run once on mount; the URL flag is only a return marker from OAuth.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function connect() {
    if (connecting) return;
    setConnecting(true);
    try {
      const body = await api.zohoStart();
      window.location.assign(body.authorize_url);
    } catch (caught) {
      toast.error("Could not start Zoho connection", errorMessage(caught));
      setConnecting(false);
    }
  }

  async function disconnect() {
    try {
      const body = await api.zohoDisconnect();
      setStatus(body.status);
      setMasters(null);
      toast.success("Zoho Books disconnected");
    } catch (caught) {
      toast.error("Could not disconnect Zoho Books", errorMessage(caught));
    }
  }

  async function save() {
    if (saving || !status) return;
    if (!draft.purchase_account_id) {
      toast.error("Purchase account required", "Choose the Zoho Books purchase account before saving.");
      return;
    }
    setSaving(true);
    try {
      const account = masters?.accounts.find(
        (item) => item.account_id === draft.purchase_account_id,
      );
      const body = await api.saveZohoMapping({
        ...draft,
        organization_id: draftOrganization(status),
        purchase_account_name: account?.account_name ?? draft.purchase_account_name,
      });
      setStatus(body.status);
      setDraft(emptyDraft(body.settings));
      toast.success("Zoho Books mapping saved");
    } catch (caught) {
      toast.error("Could not save Zoho mapping", errorMessage(caught));
    } finally {
      setSaving(false);
    }
  }

  if (error) return <ErrorState message={error} onRetry={() => void load()} />;
  if (loading || !status) return <LoadingSkeleton rows={4} />;

  return (
    <div className="stack">
      {!status.configured && (
        <InlineNotice tone="warning">
          Zoho Books is not configured. Set{" "}
          {status.missing_env.length > 0 ? status.missing_env.join(", ") : "the Zoho environment variables"} on the backend.
          {status.config_error ? ` ${status.config_error}` : ""}
        </InlineNotice>
      )}
      {!status.encryption_ready && (
        <InlineNotice tone="warning">
          Enable privacy encryption with <code>PRIVACY_ENCRYPTION_ENABLED=true</code> and a valid{" "}
          <code>PRIVACY_MASTER_KEY</code> before connecting Zoho Books. OAuth tokens are stored encrypted only.
        </InlineNotice>
      )}
      {status.last_error && <InlineNotice tone="danger">{status.last_error}</InlineNotice>}
      {status.connection_status === "needs_reauth" && (
        <InlineNotice tone="warning">
          The Zoho authorization expired. Reconnect to continue pushing bills.
        </InlineNotice>
      )}
      {status.connected && status.organizations.length === 0 && (
        <InlineNotice tone="warning">
          No Zoho Books organizations were returned for this account. Disconnect and reconnect with access to a Zoho Books organization.
        </InlineNotice>
      )}

      {!status.connected ? (
        <div className="action-group row">
          <button
            type="button"
            className="btn btn-primary btn-sm"
            disabled={!status.configured || !status.encryption_ready || connecting}
            onClick={() => void connect()}
          >
            <Icon name="external" size={14} /> {connecting ? "Opening Zoho…" : "Connect Zoho Books"}
          </button>
          <span className="muted small">Data center: {status.data_center.toUpperCase()}</span>
        </div>
      ) : (
        <>
          <dl className="kv-grid">
            <KeyValue label="Organization">
              {status.organization_name || status.organization_id || "Select an organization"}
            </KeyValue>
            <KeyValue label="Data center">{status.data_center.toUpperCase()}</KeyValue>
            <KeyValue label="Status">
              <StatusBadge status="processed" size="sm" label="Connected" />
            </KeyValue>
            {status.token_expires_at && (
              <KeyValue label="Token expires">{formatDateTime(status.token_expires_at)}</KeyValue>
            )}
          </dl>

          {status.organizations.length > 0 && (
            <label className="field-label">
              Zoho Books organization
              <select
                className="input"
                value={draftOrganization(status) || ""}
                onChange={(event) => {
                  const value = event.target.value;
                  void api
                    .saveZohoMapping({ organization_id: value })
                    .then((body) => {
                      setStatus(body.status);
                      setDraft(emptyDraft(body.settings));
                      setMasters(null);
                      toast.success("Zoho organization saved", "Refresh accounts and taxes, then map the ledgers.");
                      void loadMasters();
                    })
                    .catch((caught) => toast.error("Could not save organization", errorMessage(caught)));
                }}
              >
                <option value="" disabled>
                  Select organization
                </option>
                {status.organizations.map((org) => (
                  <option key={org.organization_id} value={org.organization_id}>
                    {org.organization_name || org.organization_id}
                  </option>
                ))}
              </select>
            </label>
          )}

          <div className="action-group row">
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              disabled={!status.organization_id || mastersLoading}
              onClick={() => void loadMasters()}
            >
              <Icon name="refresh" size={14} className={mastersLoading ? "spin" : ""} />
              {mastersLoading ? "Loading Zoho masters…" : "Refresh accounts and taxes"}
            </button>
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={() => setConfirmDisconnect(true)}
            >
              <Icon name="logout" size={14} /> Disconnect
            </button>
          </div>

          {mastersError && <InlineNotice tone="danger">{mastersError}</InlineNotice>}

          {masters && (
            <div className="form-grid tally-form">
              <label className="field-label">
                Company GSTIN
                <input
                  className="input mono"
                  value={draft.company_gstin ?? ""}
                  placeholder="27AABCD1234E1Z5"
                  onChange={(event) =>
                    setDraft({ ...draft, company_gstin: event.target.value.toUpperCase() })
                  }
                />
                <span className="field-hint">Used to map the GST state and place of supply in Zoho Books.</span>
              </label>
              {ACCOUNT_FIELDS.map((field) => (
                <label className="field-label" key={field.key}>
                  {field.label}
                  <select
                    className="input"
                    value={draft[field.key] ?? ""}
                    onChange={(event) =>
                      setDraft({
                        ...draft,
                        [field.key]: event.target.value || null,
                        ...(field.key === "purchase_account_id"
                          ? {
                              purchase_account_name:
                                masters.accounts.find(
                                  (account) => account.account_id === event.target.value,
                                )?.account_name ?? null,
                            }
                          : {}),
                      })
                    }
                  >
                    <option value="">{field.required ? "Select account" : "Not needed"}</option>
                    {masters.accounts.map((account) => (
                      <option key={account.account_id} value={account.account_id}>
                        {account.account_name}
                        {account.account_type ? ` · ${account.account_type}` : ""}
                      </option>
                    ))}
                  </select>
                  {!field.required && (
                    <span className="field-hint">Only needed when an invoice includes this component.</span>
                  )}
                </label>
              ))}
              {Array.from(
                new Set([...TAX_RATES, ...Object.keys(draft.tax_map)]),
              )
                .filter((rate) => rate !== "0")
                .sort((left, right) => Number(left) - Number(right))
                .map((rate) => (
                <label className="field-label" key={rate}>
                  GST {rate}% → Zoho tax
                  <select
                    className="input"
                    value={draft.tax_map[rate]?.tax_id ?? ""}
                    onChange={(event) => {
                      const tax = masters.taxes.find((item) => item.tax_id === event.target.value);
                      const next = { ...draft.tax_map };
                      if (event.target.value) {
                        next[rate] = { tax_id: event.target.value, name: tax?.tax_name ?? null };
                      } else {
                        delete next[rate];
                      }
                      setDraft({ ...draft, tax_map: next });
                    }}
                  >
                    <option value="">Not mapped</option>
                    {masters.taxes.map((tax) => (
                      <option key={tax.tax_id} value={tax.tax_id}>
                        {tax.tax_name}
                        {tax.tax_percentage != null ? ` (${tax.tax_percentage}%)` : ""}
                      </option>
                    ))}
                  </select>
                </label>
              ))}
              <p className="field-hint">
                0% GST rates need no tax mapping. Missing mappings block a push instead of creating a wrong tax entry.
              </p>
              <div className="action-group row">
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  disabled={saving || !draft.purchase_account_id}
                  onClick={() => void save()}
                >
                  {saving ? "Saving…" : "Save Zoho mapping"}
                </button>
              </div>
            </div>
          )}
        </>
      )}

      <ConfirmationDialog
        open={confirmDisconnect}
        title="Disconnect Zoho Books?"
        description="Tokens and the organization selection are removed from LedgerFlow. Vendor links and past push history stay in the audit trail. You can reconnect later."
        confirmLabel="Disconnect"
        tone="warning"
        onClose={() => setConfirmDisconnect(false)}
        onConfirm={disconnect}
      />
    </div>
  );
}

function draftOrganization(status: ZohoStatus): string | null {
  return status.organization_id ?? null;
}

export function ZohoBillPanel({ runId }: { runId: string }) {
  const toast = useToast();
  const { refresh, runs } = useData();
  const [preview, setPreview] = useState<ZohoBillPreview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const runsUpdatedAt = runs.updatedAt;

  const load = useCallback(async () => {
    try {
      setPreview(await api.zohoBillPreview(runId));
      setError(null);
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setLoading(false);
    }
  }, [runId]);

  useEffect(() => {
    void load();
  }, [load, runsUpdatedAt]);

  async function pushNow() {
    if (busy) return;
    setBusy(true);
    setActionError(null);
    try {
      const result = await api.pushZohoBill(runId);
      toast.success(
        result.reconciled ? "Existing Zoho bill linked" : "Bill created in Zoho Books",
        result.push.bill_number ? `Bill ${result.push.bill_number}` : "Zoho Books accepted the bill.",
      );
      await load();
      await refresh(["audit"]);
    } catch (caught) {
      const blockers = caught instanceof ApiError ? caught.blockers : [];
      const message = blockers[0] ?? errorMessage(caught);
      setActionError(message);
      toast.error("Zoho Books push failed", message);
      await load();
    } finally {
      setBusy(false);
    }
  }

  const existing = preview?.existing_push;
  return (
    <Card
      title="Zoho Books"
      subtitle="Create a Bill in Zoho Books from this approved invoice"
      action={
        preview?.organization_name ? (
          <span className="muted small">{preview.organization_name}</span>
        ) : undefined
      }
    >
      {loading && !preview && <LoadingSkeleton rows={2} />}
      {error && <ErrorState compact message={error} onRetry={() => void load()} />}
      {preview && (
        <div className="tally-panel">
          {!preview.connected ? (
            <div className="callout callout-warning">
              <Icon name="external" size={16} />
              <div>
                <strong>Zoho Books is not connected.</strong>{" "}
                <Link className="text-link small" href="/settings#zoho">
                  Connect Zoho Books in Settings →
                </Link>
              </div>
            </div>
          ) : existing ? (
            <div className="callout callout-success">
              <Icon name="checkCircle" size={16} />
              <div>
                <strong>Pushed to Zoho Books.</strong> Bill{" "}
                {existing.bill_number || existing.zoho_bill_id}
                {existing.bill_url && (
                  <>
                    {" "}
                    ·{" "}
                    <a className="text-link small" href={existing.bill_url} target="_blank" rel="noreferrer">
                      Open in Zoho Books
                    </a>
                  </>
                )}
              </div>
            </div>
          ) : preview.eligible ? (
            <div className="callout callout-success">
              <Icon name="checkCircle" size={16} />
              <div>
                <strong>Ready to push.</strong> Approved and posted, with the Zoho organization and mappings in place.
              </div>
            </div>
          ) : (
            <div className="callout callout-warning">
              <Icon name="shield" size={16} />
              <div>
                <strong>Not ready for Zoho Books yet.</strong>
                <ul className="blocker-list">
                  {preview.blockers.map((blocker) => (
                    <li key={blocker}>{blocker}</li>
                  ))}
                </ul>
                {preview.blockers.some((blocker) => blocker.includes("Settings")) && (
                  <Link className="text-link small" href="/settings#zoho">
                    Open Zoho Books settings →
                  </Link>
                )}
              </div>
            </div>
          )}

          {preview.warnings.length > 0 && (
            <ul className="warning-list">
              {preview.warnings.map((warning) => (
                <li key={warning}>
                  <Icon name="alert" size={12} /> {warning}
                </li>
              ))}
            </ul>
          )}
          {actionError && <InlineNotice tone="danger">{actionError}</InlineNotice>}

          {preview.preview && (
            <dl className="kv-grid">
              <KeyValue label="Bill number">{preview.preview.bill_number}</KeyValue>
              <KeyValue label="Vendor">
                {preview.preview.vendor_name || "New vendor contact"}
                {preview.preview.vendor_status === "new" && (
                  <span className="muted small"> · will be created on push</span>
                )}
              </KeyValue>
              <KeyValue label="Date">{formatDate(preview.preview.date)}</KeyValue>
              <KeyValue label="Lines">{preview.preview.line_count}</KeyValue>
              <KeyValue label="Tax">{formatINR(preview.preview.tax_total)}</KeyValue>
              <KeyValue label="Total">{formatINR(preview.preview.total)}</KeyValue>
            </dl>
          )}

          {preview.connected && !existing && (
            <div className="action-group row">
              <button
                type="button"
                className="btn btn-primary"
                disabled={!preview.eligible || busy}
                onClick={() => void pushNow()}
              >
                <Icon name="upload" size={14} />{" "}
                {busy ? "Pushing to Zoho Books…" : "Push approved invoice to Zoho Books"}
              </button>
            </div>
          )}

          {preview.pushes.length > 0 && (
            <div>
              <p className="label">Zoho push history</p>
              <ul className="export-history">
                {preview.pushes.map((push) => (
                  <li key={push.push_id}>
                    <StatusBadge
                      status={push.status}
                      tone={push.status === "created" ? "success" : "danger"}
                      size="sm"
                      label={push.status === "created" ? "Created" : "Failed"}
                    />
                    <span className="mono small">
                      {push.bill_number || push.zoho_bill_id || `#${push.push_id}`}
                    </span>
                    <span className="muted small">{formatDateTime(push.created_at)}</span>
                    {push.error && <span className="field-error small">{push.error}</span>}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </Card>
  );
}
