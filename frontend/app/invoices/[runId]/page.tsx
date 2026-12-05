"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { InvoiceDetail } from "../../../components/domain/InvoiceDetail";
import { Icon } from "../../../components/ui/Icon";
import { PageHeader } from "../../../components/ui/Layout";

export default function InvoiceDetailPage() {
  const params = useParams<{ runId: string }>();
  const runId = decodeURIComponent(params.runId);
  return (
    <div className="page">
      <Link href="/invoices" className="back-link">
        <Icon name="chevronLeft" size={14} /> Invoices
      </Link>
      <PageHeader eyebrow="Invoice review" title="Invoice detail" description={<span className="mono">Run {runId}</span>} />
      <div className="card card-padded">
        <InvoiceDetail runId={runId} />
      </div>
    </div>
  );
}
