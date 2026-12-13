"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import {
  api,
  ApiError,
  errorMessage,
  tallyDownloadUrl,
  type TallyExport,
  type TallyFormat,
  type TallyMapping,
  type TallyPreview,
  type TallySettings,
  type TallySupplierLedger,
} from "../../lib/api";
import { useData } from "../../lib/data";
import { formatBytes, formatDate, formatDateTime, formatINR, humanize } from "../../lib/format";
import { StatusBadge, Tag } from "../ui/Badges";
import { ErrorState, InlineNotice, LoadingSkeleton } from "../ui/Feedback";
import { Icon } from "../ui/Icon";
import { Card, KeyValue } from "../ui/Layout";
import { useToast } from "../ui/Toast";

const MAPPING_LABELS: [keyof TallyMapping, string][] = [
  ["supplier_ledger", "Supplier ledger"],
  ["purchase_ledger", "Purchase ledger"],
  ["cgst_ledger", "CGST ledger"],
  ["sgst_ledger", "SGST ledger"],
  ["igst_ledger", "IGST ledger"],
  ["round_off_ledger", "Round-off ledger"],
  ["voucher_type", "Voucher type"],
  ["company_name", "TallyPrime company"],
  ["company_gstin", "Company GSTIN"],
];

export function MappingTable({ mapping }: { mapping: TallyMapping }) {
  return (
    <dl className="mapping-list">
      {MAPPING_LABELS.map(([key, label]) => {
        const item = mapping[key];
        return (
          <div key={key}>
            <dt>{label}</dt>
            <dd>
              <span className={item.value ? "mono" : "muted"}>{item.value ?? "Not set"}</span>
              {item.source === "default" && <Tag tone="warning">Default</Tag>}
              {item.source === "supplier" && <Tag tone="primary">Supplier mapping</Tag>}
              {item.source === "missing" && <Tag tone="danger">Missing</Tag>}
            </dd>
          </div>
        );
      })}
    </dl>
  );
}

export function LedgerEntriesTable({ entries }: { entries: TallyExport["summary"]["ledger_entries"] }) {
  return (
    <div className="table-wrap">
      <table className="data-table compact">
        <caption className="visually-hidden">Voucher ledger entries</caption>
        <thead>
          <tr>
            <th scope="col">Ledger</th>
            <th scope="col">Role</th>
            <th scope="col" className="align-right">Debit</th>
            <th scope="col" className="align-right">Credit</th>
          </tr>
        </thead>
        <tbody>
          {entries.map((entry, index) => (
            <tr key={index}>
              <td data-label="Ledger" className="strong">{entry.ledger}</td>
              <td data-label="Role">{humanize(entry.role)}</td>
              <td data-label="Debit" className="align-right">{entry.debit ? formatINR(entry.debit) : "—"}</td>
              <td data-label="Credit" className="align-right">{entry.credit ? formatINR(entry.credit) : "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Full details of one stored export (used by the chat "View export details" drawer). */
export function TallyExportDetails({ exportId }: { exportId: number }) {
  const [record, setRecord] = useState<TallyExport | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [source, setSource] = useState<string | null>(null);
  const [sourceError, setSourceError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    api
      .tallyExport(exportId)
      .then((value) => !cancelled && setRecord(value))
      .catch((caught) => !cancelled && setError(errorMessage(caught)));
    return () => {
      cancelled = true;
    };
  }, [exportId]);

  useEffect(() => {
    if (!record) return;
    let cancelled = false;
    fetch(tallyDownloadUrl(record.export_id))
      .then(async (response) => {
        if (!response.ok) throw new Error(`Could not load the ${record.format.toUpperCase()} file.`);
        return response.text();
      })
      .then((text) => !cancelled && setSource(text))
      .catch((caught) => !cancelled && setSourceError(errorMessage(caught)));
    return () => {
      cancelled = true;
    };
  }, [record]);

  if (error) return <ErrorState message={error} />;
  if (!record) return <LoadingSkeleton variant="detail" />;
  const summary = record.summary;

  return (
    <div className="tally-details">
      <div className="tally-file">
        <span className={`doc-icon ${record.format === "json" ? "csv" : "pdf"}`} aria-hidden="true">{record.format.toUpperCase()}</span>
        <div>
          <strong>{record.file_name}</strong>
          <span className="muted small">
            TallyPrime {record.format === "xml" ? "XML" : "JSON"} · {formatBytes(record.size_bytes)} · {formatDateTime(record.created_at)}
          </span>
        </div>
        <a className="btn btn-primary btn-sm" href={tallyDownloadUrl(record.export_id)} download={record.file_name}>
          <Icon name="download" size={14} /> Download file
        </a>
      </div>
      {summary.experimental && <InlineNotice tone="info">JSON import needs TallyPrime 7.0 or later and is experimental. Use XML if the import fails.</InlineNotice>}
      {summary.defaults_used.length > 0 && (
        <InlineNotice>Uses default names for: {summary.defaults_used.map(humanize).join(", ")}. Make sure these ledgers exist in TallyPrime before importing.</InlineNotice>
      )}
      <dl className="kv-grid panel">
        <KeyValue label="Invoice">{summary.invoice_number}</KeyValue>
        <KeyValue label="Invoice date">{formatDate(summary.invoice_date)}</KeyValue>
        <KeyValue label="Supplier">{summary.supplier_name}</KeyValue>
        <KeyValue label="Supplier GSTIN" mono>{summary.supplier_gstin ?? "—"}</KeyValue>
        <KeyValue label="Voucher type">{summary.voucher_type}</KeyValue>
        <KeyValue label="GST">{summary.tax_mode === "intra_state" ? "CGST + SGST (same state)" : "IGST (other state)"}</KeyValue>
        <KeyValue label="Subtotal">{formatINR(summary.subtotal)}</KeyValue>
        <KeyValue label="Tax">{formatINR(summary.tax_amount)}</KeyValue>
        <KeyValue label="Total">{formatINR(summary.total_amount)}</KeyValue>
        <KeyValue label="LedgerFlow run" mono>
          <Link className="text-link" href={`/invoices/${encodeURIComponent(record.run_id)}`}>{record.run_id.slice(0, 8)}</Link>
        </KeyValue>
      </dl>
      <section className="panel">
        <h4 className="panel-title">Ledger entries (balanced)</h4>
        <LedgerEntriesTable entries={summary.ledger_entries} />
      </section>
      <section className="panel">
        <h4 className="panel-title">Line items</h4>
        <ul className="tally-items">
          {summary.line_items.map((item, index) => (
            <li key={index}>
              <strong>{item.description}</strong>
              <span className="muted small">
                HSN {item.hsn_code ?? "—"} · {item.quantity} × {formatINR(item.unit_price)} · GST {item.tax_rate}% · {formatINR(item.amount)}
              </span>
            </li>
          ))}
        </ul>
      </section>
      <section className="panel">
        <h4 className="panel-title">Ledger mapping</h4>
        <MappingTable mapping={summary.mapping} />
      </section>
      <section className="panel tally-source-panel">
        <div className="panel-title-row">
          <h4 className="panel-title">Generated {record.format.toUpperCase()} preview</h4>
          <span className="muted small">Read-only export content</span>
        </div>
        {sourceError ? <InlineNotice tone="danger">{sourceError}</InlineNotice> : source ? <pre className="tally-source-preview"><code>{source}</code></pre> : <LoadingSkeleton variant="detail" />}
      </section>
      <p className="muted small mono">SHA-256 {record.sha256}</p>
    </div>
  );
}

/** Export panel on the invoice detail page. Only approved, valid invoices can export. */
export function TallyExportPanel({ runId }: { runId: string }) {
  const toast = useToast();
  const { refresh, runs } = useData();
  const [format, setFormat] = useState<TallyFormat>("xml");
  const [preview, setPreview] = useState<TallyPreview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const runsUpdatedAt = runs.updatedAt;

  const load = useCallback(async () => {
    try {
      setPreview(await api.tallyPreview(runId, format));
      setError(null);
    } catch (caught) {
      setError(errorMessage(caught));
    }
  }, [runId, format]);

  useEffect(() => {
    void load();
  }, [load, runsUpdatedAt]);

  async function exportNow() {
    if (busy) return;
    setBusy(true);
    try {
      const record = await api.createTallyExport(runId, format);
      toast.success("TallyPrime file ready", record.file_name);
      window.location.assign(tallyDownloadUrl(record.export_id));
      await load();
      await refresh(["audit"]);
    } catch (caught) {
      const blockers = caught instanceof ApiError ? caught.blockers : [];
      toast.error("Export blocked", blockers[0] ?? errorMessage(caught));
      await load();
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card
      title="TallyPrime Export"
      subtitle="Purchase voucher file for Alt+O (Import) > Transactions"
      action={
        <label className="select-wrap">
          <span className="visually-hidden">Export format</span>
          <Icon name="file" size={14} />
          <select value={format} onChange={(event) => setFormat(event.target.value as TallyFormat)}>
            <option value="xml">XML (all TallyPrime releases)</option>
            <option value="json">JSON (TallyPrime 7.0+, experimental)</option>
          </select>
        </label>
      }
    >
      {error && <ErrorState compact message={error} onRetry={() => void load()} />}
      {!preview && !error && <LoadingSkeleton rows={2} />}
      {preview && (
        <div className="tally-panel">
          {preview.eligible ? (
            <div className="callout callout-success">
              <Icon name="checkCircle" size={16} />
              <div>
                <strong>Ready to export.</strong> Approved, posted, and every deterministic check passes.
              </div>
            </div>
          ) : (
            <div className="callout callout-warning">
              <Icon name="shield" size={16} />
              <div>
                <strong>Not exportable yet.</strong>
                <ul className="blocker-list">
                  {preview.blockers.map((blocker) => (
                    <li key={blocker}>{blocker}</li>
                  ))}
                </ul>
                {preview.blockers.some((blocker) => blocker.includes("Settings")) && (
                  <Link className="text-link small" href="/settings#tally">Open TallyPrime settings →</Link>
                )}
              </div>
            </div>
          )}
          {preview.warnings.length > 0 && (
            <ul className="warning-list">
              {preview.warnings.map((warning) => (
                <li key={warning}><Icon name="alert" size={12} /> {warning}</li>
              ))}
            </ul>
          )}
          {preview.preview && <LedgerEntriesTable entries={preview.preview.summary.ledger_entries} />}
          <div className="action-group row">
            <button type="button" className="btn btn-primary" disabled={!preview.eligible || busy} onClick={() => void exportNow()}>
              <Icon name="download" size={14} /> {busy ? "Generating…" : "Export approved invoice to TallyPrime"}
            </button>
          </div>
          {preview.exports.length > 0 && (
            <div>
              <p className="label">Previous exports</p>
              <ul className="export-history">
                {preview.exports.map((record) => (
                  <li key={record.export_id}>
                    <StatusBadge status="processed" size="sm" label={record.format.toUpperCase()} />
                    <span className="mono small">{record.file_name}</span>
                    <span className="muted small">{formatDateTime(record.created_at)}</span>
                    <a className="text-link small" href={tallyDownloadUrl(record.export_id)} download={record.file_name}>Download</a>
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

const SETTING_FIELDS: { key: keyof TallySettings; label: string; hint: string; placeholderKey?: string }[] = [
  { key: "company_name", label: "TallyPrime company name", hint: "Exact name of the company in TallyPrime. Leave empty to import into the open company." },
  { key: "company_gstin", label: "Company GSTIN", hint: "Required. Its state decides CGST + SGST or IGST." },
  { key: "voucher_type", label: "Voucher type", hint: "", placeholderKey: "voucher_type" },
  { key: "purchase_ledger", label: "Purchase / expense ledger", hint: "", placeholderKey: "purchase_ledger" },
  { key: "cgst_ledger", label: "CGST ledger", hint: "{rate} becomes the component rate, e.g. 9", placeholderKey: "cgst_ledger" },
  { key: "sgst_ledger", label: "SGST ledger", hint: "", placeholderKey: "sgst_ledger" },
  { key: "igst_ledger", label: "IGST ledger", hint: "", placeholderKey: "igst_ledger" },
  { key: "round_off_ledger", label: "Round-off ledger", hint: "", placeholderKey: "round_off_ledger" },
];

/** Settings → TallyPrime: company-wide ledger names and per-supplier overrides. */
export function TallyMappingSettings() {
  const toast = useToast();
  const [settings, setSettings] = useState<TallySettings | null>(null);
  const [defaults, setDefaults] = useState<Record<string, string>>({});
  const [suppliers, setSuppliers] = useState<TallySupplierLedger[]>([]);
  const [draft, setDraft] = useState({ supplier_name: "", supplier_ledger: "", purchase_ledger: "" });
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    try {
      const body = await api.tallySettings();
      setSettings(body.settings);
      setDefaults(body.defaults);
      setSuppliers(body.suppliers);
      setError(null);
    } catch (caught) {
      setError(errorMessage(caught));
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function save() {
    if (!settings || saving) return;
    setSaving(true);
    try {
      const body = await api.saveTallySettings(settings);
      setSettings(body.settings);
      toast.success("TallyPrime mapping saved");
    } catch (caught) {
      toast.error("Could not save", errorMessage(caught));
    } finally {
      setSaving(false);
    }
  }

  async function saveSupplier() {
    if (!draft.supplier_name.trim() || !draft.supplier_ledger.trim()) return;
    try {
      const body = await api.saveTallySupplier({ ...draft, purchase_ledger: draft.purchase_ledger || null });
      setSuppliers(body.suppliers);
      setDraft({ supplier_name: "", supplier_ledger: "", purchase_ledger: "" });
      toast.success("Supplier ledger saved");
    } catch (caught) {
      toast.error("Could not save supplier", errorMessage(caught));
    }
  }

  if (error) return <ErrorState message={error} onRetry={() => void load()} />;
  if (!settings) return <LoadingSkeleton rows={4} />;

  return (
    <div className="stack">
      <form
        className="form-grid tally-form"
        onSubmit={(event) => {
          event.preventDefault();
          void save();
        }}
      >
        {SETTING_FIELDS.map((field) => (
          <label className="field-label" key={field.key}>
            {field.label}
            <input
              className={`input ${field.key === "company_gstin" ? "mono" : ""}`}
              value={settings[field.key] ?? ""}
              placeholder={field.placeholderKey ? `Default: ${defaults[field.placeholderKey]}` : ""}
              onChange={(event) => setSettings({ ...settings, [field.key]: event.target.value })}
            />
            {field.hint && <span className="field-hint">{field.hint}</span>}
          </label>
        ))}
        <p className="field-hint">Empty fields use the default shown. Defaults are flagged on every export so the accountant can check them.</p>
        <div className="action-group row">
          <button type="submit" className="btn btn-primary btn-sm" disabled={saving}>{saving ? "Saving…" : "Save mapping"}</button>
        </div>
      </form>

      <div>
        <p className="label">Supplier ledgers</p>
        {suppliers.length === 0 ? (
          <p className="muted small">No overrides. Each supplier's ledger defaults to the supplier name.</p>
        ) : (
          <ul className="export-history">
            {suppliers.map((supplier) => (
              <li key={supplier.supplier_key}>
                <strong className="small">{supplier.supplier_name}</strong>
                <span className="mono small">→ {supplier.supplier_ledger}</span>
                {supplier.purchase_ledger && <span className="muted small">purchases: {supplier.purchase_ledger}</span>}
              </li>
            ))}
          </ul>
        )}
        <div className="supplier-form">
          <input className="input" placeholder="Supplier name (as extracted)" value={draft.supplier_name} onChange={(event) => setDraft({ ...draft, supplier_name: event.target.value })} aria-label="Supplier name" />
          <input className="input" placeholder="TallyPrime ledger" value={draft.supplier_ledger} onChange={(event) => setDraft({ ...draft, supplier_ledger: event.target.value })} aria-label="TallyPrime supplier ledger" />
          <input className="input" placeholder="Purchase ledger (optional)" value={draft.purchase_ledger} onChange={(event) => setDraft({ ...draft, purchase_ledger: event.target.value })} aria-label="Purchase ledger for this supplier" />
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => void saveSupplier()} disabled={!draft.supplier_name.trim() || !draft.supplier_ledger.trim()}>
            Add
          </button>
        </div>
      </div>
    </div>
  );
}
