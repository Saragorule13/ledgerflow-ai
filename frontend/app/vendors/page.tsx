"use client";

import { useMemo, useState } from "react";
import { StatusBadge } from "../../components/ui/Badges";
import { DataTable, type Column } from "../../components/ui/DataTable";
import { EmptyState, ErrorState, LoadingSkeleton } from "../../components/ui/Feedback";
import { Avatar, Card, PageHeader, SearchInput } from "../../components/ui/Layout";
import { useData, useResources } from "../../lib/data";
import { buildVendors, type VendorSummary } from "../../lib/domain";
import { formatINR, formatRelative, maskPhone } from "../../lib/format";

export default function VendorsPage() {
  const data = useData();
  const status = useResources(["runs", "payments"]);
  const [query, setQuery] = useState("");
  const vendors = useMemo(() => buildVendors(data.runs.data ?? [], data.paymentViews, data.contacts.data ?? []), [data.runs.data, data.paymentViews, data.contacts.data]);
  const term = query.trim().toLowerCase();
  const visible = vendors.filter((vendor) => !term || [vendor.name, vendor.gstin].some((value) => value?.toLowerCase().includes(term)));

  const columns: Column<VendorSummary>[] = [
    {
      key: "name",
      header: "Vendor",
      render: (vendor) => (
        <div className="cell-vendor">
          <Avatar name={vendor.name} size={30} />
          <div>
            <span className="strong">{vendor.name}</span>
            <span className="muted small mono">{vendor.gstin ?? "No GSTIN on record"}</span>
          </div>
        </div>
      ),
      sortValue: (vendor) => vendor.name.toLowerCase(),
    },
    { key: "invoices", header: "Invoices", align: "right", render: (vendor) => vendor.invoices, sortValue: (vendor) => vendor.invoices },
    {
      key: "open",
      header: "Open items",
      render: (vendor) =>
        vendor.held + vendor.pending === 0 ? (
          <span className="muted small">None</span>
        ) : (
          <div className="cell-stack">
            {vendor.held > 0 && <StatusBadge size="sm" status="held" label={`${vendor.held} held`} />}
            {vendor.pending > 0 && <StatusBadge size="sm" status="needs_approval" label={`${vendor.pending} to approve`} />}
          </div>
        ),
      sortValue: (vendor) => vendor.held * 10 + vendor.pending,
    },
    { key: "posted", header: "Posted value", align: "right", render: (vendor) => formatINR(vendor.postedTotal), sortValue: (vendor) => vendor.postedTotal },
    { key: "paid", header: "Payments received", align: "right", render: (vendor) => formatINR(vendor.paid), sortValue: (vendor) => vendor.paid, hideOnMobile: true },
    { key: "whatsapp", header: "WhatsApp", render: (vendor) => (vendor.whatsapp ? <span className="small">{maskPhone(vendor.whatsapp)}</span> : <span className="muted small">Not connected</span>), hideOnMobile: true },
    { key: "last", header: "Last activity", render: (vendor) => formatRelative(vendor.lastActivity), sortValue: (vendor) => vendor.lastActivity },
  ];

  return (
    <div className="page">
      <PageHeader eyebrow="Parties" title="Vendors" description="Built from extracted invoices, matched payments, and connected WhatsApp contacts." />
      <div className="toolbar">
        <span className="muted small">{vendors.length} vendors</span>
        <SearchInput label="Search vendors" value={query} onChange={setQuery} placeholder="Vendor or GSTIN" />
      </div>
      <Card padded={false}>
        {status.loading ? (
          <LoadingSkeleton rows={5} variant="table" />
        ) : status.error ? (
          <ErrorState message={status.error} onRetry={() => void data.refresh()} />
        ) : (
          <DataTable
            caption="Vendors"
            columns={columns}
            rows={visible}
            rowKey={(vendor) => vendor.name}
            initialSort={{ key: "last", direction: "desc" }}
            empty={<EmptyState icon="vendors" title={term ? "No matches" : "No vendors yet"} message={term ? undefined : "Vendors appear once an invoice or payment arrives."} />}
          />
        )}
      </Card>
    </div>
  );
}
