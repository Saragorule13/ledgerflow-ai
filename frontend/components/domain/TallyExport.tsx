"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import {
  api,
  ApiError,
  errorMessage,
  tallyDownloadUrl,
  tallyBatchDownloadUrl,
  type TallyBatchCreateResult,
  type TallyBatchExport,
  type TallyDebitNotePreview,
  type TallyExport,
  type TallyFormat,
  type TallyMapping,
  type TallyPaymentPreview,
  type TallyPreview,
  type TallySettings,
  type TallyStockItem,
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
  ["bank_ledger", "Bank ledger (payments)"],
  ["cash_ledger", "Cash ledger (vendor payments)"],
  ["discount_ledger", "Discount ledger"],
  ["freight_ledger", "Freight ledger"],
  ["other_charges_ledger", "Other charges ledger"],
  ["cess_ledger", "CESS ledger"],
  ["voucher_type", "Voucher type"],
  ["company_name", "TallyPrime company"],
  ["company_gstin", "Company GSTIN"],
];

export function MappingTable({ mapping }: { mapping: TallyMapping }) {
  return (
    <dl className="mapping-list">
      {MAPPING_LABELS.map(([key, label]) => {
        const item = mapping[key];
        if (!item) return null;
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
  const lineItems = summary.line_items ?? [];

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
      {summary.defaults_used?.length > 0 && (
        <InlineNotice>Uses default names for: {summary.defaults_used.map(humanize).join(", ")}. Make sure these ledgers exist in TallyPrime before importing.</InlineNotice>
      )}
      <dl className="kv-grid panel">
        {summary.utr && <KeyValue label="UTR / reference" mono>{summary.utr}</KeyValue>}
        {summary.payer_name && <KeyValue label="Payer">{summary.payer_name}</KeyValue>}
        {summary.amount && <KeyValue label="Payment amount">{formatINR(summary.amount)}</KeyValue>}
        {summary.matched_invoice_number && <KeyValue label="Matched invoice" mono>{summary.matched_invoice_number}</KeyValue>}
        <KeyValue label="Invoice">{summary.invoice_number}</KeyValue>
        <KeyValue label="Invoice date">{formatDate(summary.invoice_date)}</KeyValue>
        <KeyValue label="Supplier">{summary.supplier_name}</KeyValue>
        <KeyValue label="Supplier GSTIN" mono>{summary.supplier_gstin ?? "—"}</KeyValue>
        <KeyValue label="Voucher type">{summary.voucher_type}</KeyValue>
        {summary.tax_mode && <KeyValue label="GST">{summary.tax_mode === "intra_state" ? "CGST + SGST (same state)" : "IGST (other state)"}</KeyValue>}
        {summary.subtotal !== undefined && <KeyValue label="Subtotal">{formatINR(summary.subtotal)}</KeyValue>}
        {summary.discount_amount && summary.discount_amount !== "0.00" && <KeyValue label="Discount">−{formatINR(summary.discount_amount)}</KeyValue>}
        {summary.freight_amount && summary.freight_amount !== "0.00" && <KeyValue label="Freight">{formatINR(summary.freight_amount)}</KeyValue>}
        {summary.other_charges_amount && summary.other_charges_amount !== "0.00" && <KeyValue label="Other charges">{formatINR(summary.other_charges_amount)}</KeyValue>}
        {summary.tax_amount !== undefined && <KeyValue label="Tax">{formatINR(summary.tax_amount)}</KeyValue>}
        {summary.cess_amount && summary.cess_amount !== "0.00" && <KeyValue label="CESS">{formatINR(summary.cess_amount)}</KeyValue>}
        {summary.total_amount !== undefined && <KeyValue label="Total">{formatINR(summary.total_amount)}</KeyValue>}
        {summary.place_of_supply && <KeyValue label="Place of supply">{summary.place_of_supply}</KeyValue>}
        {summary.reverse_charge && <KeyValue label="Reverse charge">Yes</KeyValue>}
        <KeyValue label="LedgerFlow run" mono>
          {record.run_id ? (
            <Link className="text-link" href={`/invoices/${encodeURIComponent(record.run_id)}`}>{record.run_id.slice(0, 8)}</Link>
          ) : (
            `${record.source_type ?? "export"}${record.source_id ? ` #${record.source_id}` : ""}`
          )}
        </KeyValue>
      </dl>
      <section className="panel">
        <h4 className="panel-title">Ledger entries (balanced)</h4>
        <LedgerEntriesTable entries={summary.ledger_entries} />
      </section>
      <section className="panel">
        <h4 className="panel-title">Line items</h4>
        <ul className="tally-items">
          {lineItems.map((item, index) => (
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
  { key: "bank_ledger", label: "Bank ledger", hint: "Used for Payment vouchers matched from UPI/bank statements.", placeholderKey: "bank_ledger" },
  { key: "cash_ledger", label: "Cash ledger", hint: "Used when recording a cash payment to a vendor.", placeholderKey: "cash_ledger" },
  { key: "discount_ledger", label: "Discount ledger", hint: "Credited when an invoice has a trade discount.", placeholderKey: "discount_ledger" },
  { key: "freight_ledger", label: "Freight ledger", hint: "Debited for freight shown separately on the invoice.", placeholderKey: "freight_ledger" },
  { key: "other_charges_ledger", label: "Other charges ledger", hint: "Debited for other charges shown on the invoice.", placeholderKey: "other_charges_ledger" },
  { key: "cess_ledger", label: "CESS ledger", hint: "Debited for CESS shown separately from GST.", placeholderKey: "cess_ledger" },
];

/** Settings → TallyPrime: company-wide ledger names and per-supplier overrides. */
export function TallyMappingSettings() {
  const toast = useToast();
  const [settings, setSettings] = useState<TallySettings | null>(null);
  const [defaults, setDefaults] = useState<Record<string, string>>({});
  const [suppliers, setSuppliers] = useState<TallySupplierLedger[]>([]);
  const [stockItems, setStockItems] = useState<TallyStockItem[]>([]);
  const [draft, setDraft] = useState({ supplier_name: "", supplier_ledger: "", purchase_ledger: "" });
  const [stockDraft, setStockDraft] = useState({
    item_description: "",
    stock_item_name: "",
    supplier_name: "",
    unit: "Nos",
    godown: "Main Location",
    hsn_code: "",
  });
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    try {
      const body = await api.tallySettings();
      setSettings(body.settings);
      setDefaults(body.defaults);
      setSuppliers(body.suppliers);
      setStockItems(body.stock_items ?? []);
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

  async function saveStockItem() {
    if (!stockDraft.item_description.trim() || !stockDraft.stock_item_name.trim()) return;
    try {
      const body = await api.saveTallyStockItem({
        ...stockDraft,
        supplier_name: stockDraft.supplier_name.trim() || undefined,
        hsn_code: stockDraft.hsn_code.trim() || null,
      });
      setStockItems(body.stock_items);
      setStockDraft({
        item_description: "",
        stock_item_name: "",
        supplier_name: "",
        unit: "Nos",
        godown: "Main Location",
        hsn_code: "",
      });
      toast.success("Stock item mapped", "Invoices with this description will now update TallyPrime stock.");
    } catch (caught) {
      toast.error("Could not map stock item", errorMessage(caught));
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

      <div>
        <p className="label">Stock item mappings</p>
        <p className="muted small">
          Match the description extracted from an invoice to the exact stock item in TallyPrime. When every line is mapped,
          the export becomes an inventory voucher and updates stock and godowns. Leave the supplier empty for a global mapping.
        </p>
        {stockItems.length === 0 ? (
          <p className="muted small">No stock mappings yet. Approved invoices export as accounting vouchers.</p>
        ) : (
          <ul className="export-history">
            {stockItems.map((item) => (
              <li key={item.id}>
                <strong className="small">{item.description ?? item.item_key}</strong>
                <span className="mono small">→ {item.stock_item_name}</span>
                <span className="muted small">{item.unit} · {item.godown}{item.hsn_code ? ` · HSN ${item.hsn_code}` : ""}</span>
                <Tag tone={item.supplier_key ? "primary" : "neutral"}>{item.supplier_key ? "Supplier" : "Global"}</Tag>
              </li>
            ))}
          </ul>
        )}
        <div className="supplier-form">
          <input className="input" placeholder="Extracted description" value={stockDraft.item_description} onChange={(event) => setStockDraft({ ...stockDraft, item_description: event.target.value })} aria-label="Extracted item description" />
          <input className="input" placeholder="TallyPrime stock item" value={stockDraft.stock_item_name} onChange={(event) => setStockDraft({ ...stockDraft, stock_item_name: event.target.value })} aria-label="TallyPrime stock item name" />
          <input className="input" placeholder="Supplier (optional)" value={stockDraft.supplier_name} onChange={(event) => setStockDraft({ ...stockDraft, supplier_name: event.target.value })} aria-label="Supplier for this stock mapping" />
          <input className="input" placeholder="Unit (Nos)" value={stockDraft.unit} onChange={(event) => setStockDraft({ ...stockDraft, unit: event.target.value })} aria-label="Stock unit" />
        </div>
        <div className="supplier-form">
          <input className="input" placeholder="Godown (Main Location)" value={stockDraft.godown} onChange={(event) => setStockDraft({ ...stockDraft, godown: event.target.value })} aria-label="Godown" />
          <input className="input" placeholder="HSN (optional)" value={stockDraft.hsn_code} onChange={(event) => setStockDraft({ ...stockDraft, hsn_code: event.target.value })} aria-label="HSN code" />
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => void saveStockItem()} disabled={!stockDraft.item_description.trim() || !stockDraft.stock_item_name.trim()}>
            Map stock item
          </button>
        </div>
      </div>
    </div>
  );
}

/** Payment voucher for one matched UPI/bank payment. */
export function PaymentTallyExportPanel({ paymentId }: { paymentId: number }) {
  const toast = useToast();
  const [format, setFormat] = useState<TallyFormat>("xml");
  const [preview, setPreview] = useState<TallyPaymentPreview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      setPreview(await api.paymentTallyPreview(paymentId, format));
      setError(null);
    } catch (caught) {
      setError(errorMessage(caught));
    }
  }, [paymentId, format]);

  useEffect(() => {
    void load();
  }, [load]);

  async function exportNow() {
    if (busy) return;
    setBusy(true);
    try {
      const record = await api.createPaymentTallyExport(paymentId, format);
      toast.success("Payment voucher ready", record.file_name);
      window.location.assign(tallyDownloadUrl(record.export_id));
      await load();
    } catch (caught) {
      const blockers = caught instanceof ApiError ? caught.blockers : [];
      toast.error("Payment export blocked", blockers[0] ?? errorMessage(caught));
      await load();
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel" aria-label="TallyPrime payment voucher">
      <div className="panel-title-row">
        <h4 className="panel-title">TallyPrime Payment voucher</h4>
        <select className="input input-sm" value={format} onChange={(event) => setFormat(event.target.value as TallyFormat)} aria-label="Payment export format">
          <option value="xml">XML</option>
          <option value="json">JSON (experimental)</option>
        </select>
      </div>
      {error && <InlineNotice tone="danger">{error}</InlineNotice>}
      {!preview && !error && <LoadingSkeleton rows={2} />}
      {preview && (
        <>
          {preview.eligible ? (
            <InlineNotice tone="info">Debits the bank ledger and credits the payer ledger with the UTR as reference.</InlineNotice>
          ) : (
            <InlineNotice tone="warning">
              <ul className="blocker-list">
                {preview.blockers.map((blocker) => <li key={blocker}>{blocker}</li>)}
              </ul>
            </InlineNotice>
          )}
          {preview.warnings.length > 0 && (
            <ul className="warning-list">
              {preview.warnings.map((warning) => <li key={warning}><Icon name="alert" size={12} /> {warning}</li>)}
            </ul>
          )}
          {preview.preview && <LedgerEntriesTable entries={preview.preview.summary.ledger_entries} />}
          <div className="action-group row">
            <button type="button" className="btn btn-primary btn-sm" disabled={!preview.eligible || busy} onClick={() => void exportNow()}>
              <Icon name="download" size={14} /> {busy ? "Generating…" : "Export Payment voucher"}
            </button>
          </div>
        </>
      )}
    </section>
  );
}

/** Debit Note that reverses one approved purchase invoice. */
export function TallyDebitNotePanel({ runId }: { runId: string }) {
  const toast = useToast();
  const [format, setFormat] = useState<TallyFormat>("xml");
  const [reason, setReason] = useState("");
  const [preview, setPreview] = useState<TallyDebitNotePreview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      setPreview(await api.debitNotePreview(runId, format));
      setError(null);
    } catch (caught) {
      setError(errorMessage(caught));
    }
  }, [runId, format]);

  useEffect(() => {
    void load();
  }, [load]);

  async function createNow() {
    if (busy || reason.trim().length < 5) return;
    setBusy(true);
    try {
      const record = await api.createDebitNote(runId, reason.trim(), format);
      toast.success("Debit Note ready", record.file_name);
      window.location.assign(tallyDownloadUrl(record.export_id));
      setReason("");
      await load();
    } catch (caught) {
      const blockers = caught instanceof ApiError ? caught.blockers : [];
      toast.error("Debit Note blocked", blockers[0] ?? errorMessage(caught));
      await load();
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card
      title="Debit Note"
      subtitle="Reverses this approved purchase invoice: supplier debited, purchase/tax credited, stock returned"
      action={
        <select className="input input-sm" value={format} onChange={(event) => setFormat(event.target.value as TallyFormat)} aria-label="Debit Note format">
          <option value="xml">XML</option>
          <option value="json">JSON (experimental)</option>
        </select>
      }
    >
      {error && <InlineNotice tone="danger">{error}</InlineNotice>}
      {!preview && !error && <LoadingSkeleton rows={2} />}
      {preview && (
        <div className="tally-panel">
          {preview.eligible ? (
            <InlineNotice tone="info">A Debit Note is a separate voucher. The original purchase voucher is not changed.</InlineNotice>
          ) : (
            <InlineNotice tone="warning">
              <ul className="blocker-list">
                {preview.blockers.map((blocker) => <li key={blocker}>{blocker}</li>)}
              </ul>
            </InlineNotice>
          )}
          {preview.warnings.length > 0 && (
            <ul className="warning-list">
              {preview.warnings.map((warning) => <li key={warning}><Icon name="alert" size={12} /> {warning}</li>)}
            </ul>
          )}
          {preview.preview && <LedgerEntriesTable entries={preview.preview.summary.ledger_entries} />}
          <label className="field-label">
            Reason for the debit note
            <input
              className="input"
              value={reason}
              onChange={(event) => setReason(event.target.value)}
              placeholder="e.g. Damaged goods returned to supplier"
              maxLength={200}
            />
            <span className="field-hint">Recorded in the voucher narration and the audit trail. At least 5 characters.</span>
          </label>
          <div className="action-group row">
            <button type="button" className="btn btn-warning" disabled={!preview.eligible || reason.trim().length < 5 || busy} onClick={() => void createNow()}>
              <Icon name="download" size={14} /> {busy ? "Generating…" : "Create Debit Note"}
            </button>
          </div>
        </div>
      )}
    </Card>
  );
}

/** One multi-voucher TallyPrime import file for a date range. */
export function TallyBatchExportPanel() {
  const toast = useToast();
  const [format, setFormat] = useState<TallyFormat>("xml");
  const [since, setSince] = useState("");
  const [until, setUntil] = useState("");
  const [force, setForce] = useState(false);
  const [result, setResult] = useState<TallyBatchCreateResult | null>(null);
  const [batches, setBatches] = useState<TallyBatchExport[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const loadBatches = useCallback(async () => {
    try {
      const body = await api.tallyBatches();
      setBatches(body.batch_exports ?? []);
    } catch {
      // A batch history failure must not stop a new export.
    }
  }, []);

  useEffect(() => {
    void loadBatches();
  }, [loadBatches]);

  async function createBatch() {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      const body = await api.createTallyBatch({
        since: since || null,
        until: until || null,
        format,
        force,
      });
      setResult(body);
      toast.success(
        "Batch file ready",
        `${body.exported.length} voucher${body.exported.length === 1 ? "" : "s"} exported${body.skipped.length ? `, ${body.skipped.length} skipped` : ""}.`,
      );
      window.location.assign(tallyBatchDownloadUrl(body.batch_export_id));
      await loadBatches();
    } catch (caught) {
      const detail = caught instanceof ApiError ? caught.detail as { skipped?: { reason: string }[] } | null : null;
      const skipped = detail?.skipped?.[0]?.reason;
      setError(skipped ?? errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card
      title="Batch export to TallyPrime"
      subtitle="One import file containing every eligible approved invoice in a date range"
    >
      <div className="toolbar">
        <label className="field-label">
          From
          <input type="date" className="input" value={since} onChange={(event) => setSince(event.target.value)} />
        </label>
        <label className="field-label">
          To
          <input type="date" className="input" value={until} onChange={(event) => setUntil(event.target.value)} />
        </label>
        <label className="field-label">
          Format
          <select className="input" value={format} onChange={(event) => setFormat(event.target.value as TallyFormat)}>
            <option value="xml">XML</option>
            <option value="json">JSON (experimental)</option>
          </select>
        </label>
        <button type="button" className="btn btn-primary btn-sm" disabled={busy} onClick={() => void createBatch()}>
          <Icon name="download" size={14} /> {busy ? "Building…" : "Export batch"}
        </button>
      </div>
      <label className="checkbox">
        <input type="checkbox" checked={force} onChange={(event) => setForce(event.target.checked)} />
        Include invoices that were already exported
      </label>
      <p className="field-hint">Leave both dates empty to export all eligible approved invoices (up to 100). Re-exporting an already exported invoice is skipped unless you tick the box above.</p>
      {error && <InlineNotice tone="danger">{error}</InlineNotice>}
      {result && (
        <div className="stack">
          <p className="muted small">
            {result.exported.length} exported · {result.skipped.length} skipped · {formatBytes(result.size_bytes)}
          </p>
          {result.skipped.length > 0 && (
            <ul className="warning-list">
              {result.skipped.slice(0, 8).map((item) => (
                <li key={item.run_id}><Icon name="alert" size={12} /> {item.invoice_number ?? item.run_id}: {item.reason}</li>
              ))}
            </ul>
          )}
          <a className="btn btn-secondary btn-sm" href={tallyBatchDownloadUrl(result.batch_export_id)} download={result.file_name}>
            <Icon name="download" size={14} /> Download {result.file_name}
          </a>
        </div>
      )}
      {batches.length > 0 && (
        <div>
          <p className="label">Previous batch files</p>
          <ul className="export-history">
            {batches.slice(0, 8).map((batch) => (
              <li key={batch.batch_export_id}>
                <StatusBadge status="processed" size="sm" label={batch.format.toUpperCase()} />
                <span className="mono small">{batch.file_name}</span>
                <span className="muted small">{batch.run_ids.length} voucher{batch.run_ids.length === 1 ? "" : "s"} · {formatDateTime(batch.created_at)}</span>
                <a className="text-link small" href={tallyBatchDownloadUrl(batch.batch_export_id)} download={batch.file_name}>Download</a>
              </li>
            ))}
          </ul>
        </div>
      )}
    </Card>
  );
}
