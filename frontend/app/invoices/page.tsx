"use client";

import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { InvoiceTable, LedgerTable } from "../../components/domain/Tables";
import { TallyBatchExportPanel } from "../../components/domain/TallyExport";
import { useUpload } from "../../components/upload/UploadModal";
import { EmptyState, ErrorState, InlineNotice, LoadingSkeleton } from "../../components/ui/Feedback";
import { Icon } from "../../components/ui/Icon";
import { Card, PageHeader, SearchInput, Tabs } from "../../components/ui/Layout";
import { useData, useResources } from "../../lib/data";
import { buildQueueItems, type QueueItem } from "../../lib/domain";
import { formatINR, toPaise } from "../../lib/format";

type View = "runs" | "ledger";

export default function InvoicesPage() {
  const data = useData();
  const router = useRouter();
  const { openUpload } = useUpload();
  const status = useResources(["runs", "invoices"]);
  const [view, setView] = useState<View>("runs");
  const [query, setQuery] = useState("");
  const [showArchived, setShowArchived] = useState(false);

  const items = useMemo(
    () =>
      buildQueueItems(data.runs.data ?? [], [], [], { includeArchived: showArchived }).filter(
        (item): item is Extract<QueueItem, { kind: "invoice" }> => item.kind === "invoice",
      ),
    [data.runs.data, showArchived],
  );
  const term = query.trim().toLowerCase();
  const filteredItems = items.filter((item) => !term || item.search.includes(term));
  const ledger = (data.invoices.data ?? []).filter((invoice) => !term || [invoice.invoice_number, invoice.supplier_name, invoice.supplier_gstin, invoice.run_id].some((value) => value?.toLowerCase().includes(term)));
  const postedTotal = (data.invoices.data ?? []).filter((invoice) => invoice.status === "posted").reduce((sum, invoice) => sum + toPaise(invoice.total_amount), 0) / 100;

  return (
    <div className="page">
      <PageHeader
        eyebrow="Documents"
        title="Invoices"
        description={`${items.length} processed invoices · ${formatINR(postedTotal)} posted to the ledger`}
        actions={
          <button type="button" className="btn btn-primary" onClick={() => openUpload("invoice")}>
            <Icon name="upload" size={15} /> Upload invoice
          </button>
        }
      />
      <div className="toolbar">
        <Tabs
          label="Invoice views"
          value={view}
          onChange={setView}
          tabs={[
            { value: "runs", label: "Processed", count: items.length },
            { value: "ledger", label: "Ledger entries", count: data.invoices.data?.length ?? 0 },
          ]}
        />
        <div className="toolbar-right">
          <SearchInput label="Search invoices" value={query} onChange={setQuery} placeholder="Invoice, vendor, GSTIN, run ID" />
          {view === "runs" && (
            <label className="checkbox">
              <input type="checkbox" checked={showArchived} onChange={(event) => setShowArchived(event.target.checked)} />
              Show archived demo runs
            </label>
          )}
        </div>
      </div>
      {status.staleError && <InlineNotice>Showing the last loaded data. {status.staleError}</InlineNotice>}
      <Card padded={false}>
        {status.loading ? (
          <LoadingSkeleton rows={6} variant="table" />
        ) : status.error ? (
          <ErrorState message={status.error} onRetry={() => void data.refresh()} />
        ) : view === "runs" ? (
          <InvoiceTable
            items={filteredItems}
            onSelect={(item) => router.push(`/invoices/${encodeURIComponent(item.run.run_id)}`)}
            empty={<EmptyState icon="invoice" title={term ? "No matches" : "No invoices yet"} message={term ? `Nothing matches “${query}”.` : "Upload an invoice image or PDF to start."} />}
          />
        ) : ledger.length === 0 ? (
          <EmptyState icon="database" title="No ledger entries" message="Approved invoices are written here." />
        ) : (
          <LedgerTable invoices={ledger} />
        )}
      </Card>
      <TallyBatchExportPanel />
    </div>
  );
}
