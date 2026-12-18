"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useChat } from "../../lib/chat";
import { useData } from "../../lib/data";
import { supplierGstin, supplierName } from "../../lib/domain";
import { formatINR, formatRelative } from "../../lib/format";
import { useUpload } from "../upload/UploadModal";
import { Icon, type IconName } from "../ui/Icon";

type NavItem = { href: string; label: string; icon: IconName; badge?: number; tone?: "warning" | "whatsapp" };

function useNav(): NavItem[] {
  const data = useData();
  const chat = useChat();
  const pending = (data.approvals.data ?? []).length;
  return [
    { href: "/", label: "Overview", icon: "overview" },
    { href: "/inbox", label: "WhatsApp Simulator", icon: "chat", badge: chat.unread || undefined, tone: "whatsapp" },
    { href: "/approvals", label: "Approval Queue", icon: "approvals", badge: pending || undefined, tone: "warning" },
    { href: "/invoices", label: "Invoices", icon: "invoice" },
    { href: "/payments", label: "Payments", icon: "payments" },
    { href: "/payables", label: "Payables", icon: "rupee" },
    { href: "/vendors", label: "Vendors", icon: "vendors" },
    { href: "/reports", label: "Reports", icon: "trend" },
    { href: "/audit", label: "Audit Trail", icon: "audit" },
    { href: "/settings", label: "Settings", icon: "settings" },
  ];
}

function isActive(pathname: string, href: string) {
  return href === "/" ? pathname === "/" : pathname === href || pathname.startsWith(`${href}/`);
}

function useDismiss(open: boolean, close: () => void) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const onPointer = (event: MouseEvent) => {
      if (!ref.current?.contains(event.target as Node)) close();
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") close();
    };
    document.addEventListener("mousedown", onPointer);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onPointer);
      document.removeEventListener("keydown", onKey);
    };
  }, [open, close]);
  return ref;
}

// ---------------------------------------------------------------------------

function GlobalSearch() {
  const data = useData();
  const router = useRouter();
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [cursor, setCursor] = useState(0);
  const ref = useDismiss(open, () => setOpen(false));
  const inputRef = useRef<HTMLInputElement>(null);

  // "/" focuses search, like most operations consoles.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement;
      if (event.key === "/" && !["INPUT", "TEXTAREA"].includes(target.tagName)) {
        event.preventDefault();
        inputRef.current?.focus();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  const results = useMemo(() => {
    const term = query.trim().toLowerCase();
    if (term.length < 2) return [];
    const runs = (data.runs.data ?? [])
      .filter((run) => run.status !== "archived")
      .filter((run) => [supplierName(run.candidate), run.candidate?.invoice_number, supplierGstin(run.candidate), run.run_id].some((value) => value?.toLowerCase().includes(term)))
      .slice(0, 5)
      .map((run) => ({
        id: `run:${run.run_id}`,
        icon: "invoice" as IconName,
        title: `${run.candidate?.invoice_number ?? "Invoice"} · ${supplierName(run.candidate)}`,
        detail: `${formatINR(run.candidate?.total_amount)} · ${run.status.replace(/_/g, " ")}`,
        href: `/invoices/${encodeURIComponent(run.run_id)}`,
      }));
    const payments = data.paymentViews
      .filter((payment) => [payment.utr, payment.payer_name, payment.matched_invoice_number].some((value) => value?.toLowerCase().includes(term)))
      .slice(0, 4)
      .map((payment) => ({
        id: `payment:${payment.payment_id}`,
        icon: "rupee" as IconName,
        title: `${payment.utr} · ${payment.payer_name}`,
        detail: `${formatINR(payment.amount)} · ${payment.state}`,
        href: `/payments?q=${encodeURIComponent(payment.utr)}`,
      }));
    return [...runs, ...payments];
  }, [query, data.runs.data, data.paymentViews]);

  function go(href: string) {
    setOpen(false);
    setQuery("");
    router.push(href);
  }

  return (
    <div className="global-search" ref={ref}>
      <label className="search-input">
        <Icon name="search" size={15} />
        <span className="visually-hidden">Search invoices, vendors, GSTIN, UTR, or run ID</span>
        <input
          ref={inputRef}
          type="search"
          role="combobox"
          aria-expanded={open && results.length > 0}
          aria-controls="global-search-results"
          aria-autocomplete="list"
          placeholder="Search invoices, vendors, GSTIN, UTR…"
          value={query}
          onFocus={() => setOpen(true)}
          onChange={(event) => {
            setQuery(event.target.value);
            setOpen(true);
            setCursor(0);
          }}
          onKeyDown={(event) => {
            if (!results.length) return;
            if (event.key === "ArrowDown") {
              event.preventDefault();
              setCursor((value) => (value + 1) % results.length);
            } else if (event.key === "ArrowUp") {
              event.preventDefault();
              setCursor((value) => (value - 1 + results.length) % results.length);
            } else if (event.key === "Enter") {
              event.preventDefault();
              go(results[cursor].href);
            }
          }}
        />
        <kbd className="kbd hide-mobile">/</kbd>
      </label>
      {open && query.trim().length >= 2 && (
        <div className="popover search-results" id="global-search-results" role="listbox">
          {results.length === 0 ? (
            <p className="popover-empty">No matches for “{query}”.</p>
          ) : (
            results.map((result, index) => (
              <button
                key={result.id}
                type="button"
                role="option"
                aria-selected={index === cursor}
                className={`popover-item ${index === cursor ? "active" : ""}`}
                onMouseEnter={() => setCursor(index)}
                onClick={() => go(result.href)}
              >
                <Icon name={result.icon} size={15} />
                <span>
                  <strong>{result.title}</strong>
                  <small>{result.detail}</small>
                </span>
              </button>
            ))
          )}
        </div>
      )}
    </div>
  );
}

function Notifications() {
  const data = useData();
  const [open, setOpen] = useState(false);
  const ref = useDismiss(open, () => setOpen(false));
  const runs = data.runs.data ?? [];
  const items = [
    { key: "held", count: runs.filter((run) => run.status === "held").length, label: "held by validation rules", href: "/approvals?tab=held", icon: "shield" as IconName },
    { key: "approve", count: runs.filter((run) => run.status === "needs_approval").length, label: "invoices waiting for approval", href: "/approvals?tab=needs_approval", icon: "approvals" as IconName },
    { key: "reminders", count: data.reminders.length, label: "payment reminders to approve", href: "/payments?filter=partial", icon: "bell" as IconName },
    { key: "overpaid", count: data.paymentViews.filter((payment) => payment.state === "overpaid").length, label: "overpayments need reconciliation", href: "/payments?filter=overpaid", icon: "alert" as IconName },
    { key: "unmatched", count: data.paymentViews.filter((payment) => payment.state === "unmatched" || payment.state === "needs_clarification").length, label: "payments not matched", href: "/payments?filter=unmatched", icon: "rupee" as IconName },
    { key: "failed", count: (data.inbox.data ?? []).filter((message) => message.processing_status === "failed").length, label: "WhatsApp messages failed", href: "/inbox", icon: "chat" as IconName },
  ].filter((item) => item.count > 0);
  const total = items.reduce((sum, item) => sum + item.count, 0);

  return (
    <div className="menu-wrap" ref={ref}>
      <button type="button" className="icon-btn topbar-icon" aria-label={`Notifications${total ? `, ${total} items need attention` : ""}`} aria-expanded={open} onClick={() => setOpen(!open)}>
        <Icon name="bell" size={18} />
        {total > 0 && <span className="notification-dot">{total > 99 ? "99+" : total}</span>}
      </button>
      {open && (
        <div className="popover notifications" role="dialog" aria-label="Notifications">
          <div className="popover-head">
            <strong>Needs attention</strong>
            {data.lastUpdated && <span className="muted small">Updated {formatRelative(new Date(data.lastUpdated).toISOString())}</span>}
          </div>
          {data.backendUnavailable && (
            <div className="popover-item static danger">
              <Icon name="database" size={15} />
              <span>
                <strong>Backend unavailable</strong>
                <small>Start the FastAPI server on port 8000.</small>
              </span>
            </div>
          )}
          {items.length === 0 && !data.backendUnavailable ? (
            <p className="popover-empty">You are all caught up.</p>
          ) : (
            items.map((item) => (
              <Link key={item.key} href={item.href} className="popover-item" onClick={() => setOpen(false)}>
                <Icon name={item.icon} size={15} />
                <span>
                  <strong>
                    {item.count} {item.label}
                  </strong>
                </span>
              </Link>
            ))
          )}
        </div>
      )}
    </div>
  );
}

function WorkspaceMenu() {
  const [open, setOpen] = useState(false);
  const ref = useDismiss(open, () => setOpen(false));
  return (
    <div className="menu-wrap workspace" ref={ref}>
      <button type="button" className="workspace-button" aria-expanded={open} onClick={() => setOpen(!open)}>
        <span className="workspace-mark" aria-hidden="true">LW</span>
        <span className="workspace-text">
          <strong>Local workspace</strong>
          <small>Development backend</small>
        </span>
        <Icon name="chevronDown" size={14} />
      </button>
      {open && (
        <div className="popover" role="menu">
          <div className="popover-item static active" role="menuitemradio" aria-checked="true">
            <Icon name="check" size={14} />
            <span>
              <strong>Local workspace</strong>
              <small>Connected through the /backend proxy</small>
            </span>
          </div>
          <p className="popover-empty small">The backend serves a single business. Multi-workspace support needs a tenant model.</p>
        </div>
      )}
    </div>
  );
}

function ProfileMenu() {
  const [open, setOpen] = useState(false);
  const ref = useDismiss(open, () => setOpen(false));
  return (
    <div className="menu-wrap" ref={ref}>
      <button type="button" className="profile-button" aria-label="Profile menu" aria-expanded={open} onClick={() => setOpen(!open)}>
        <span className="avatar avatar-primary" style={{ width: 32, height: 32, fontSize: 12 }} aria-hidden="true">OP</span>
      </button>
      {open && (
        <div className="popover profile" role="menu">
          <div className="popover-head">
            <strong>Local operator</strong>
            <span className="muted small">No sign-in is configured on this backend</span>
          </div>
          <Link href="/settings" role="menuitem" className="popover-item" onClick={() => setOpen(false)}>
            <Icon name="settings" size={15} />
            <span><strong>Settings</strong></span>
          </Link>
          <Link href="/audit" role="menuitem" className="popover-item" onClick={() => setOpen(false)}>
            <Icon name="audit" size={15} />
            <span><strong>Audit trail</strong></span>
          </Link>
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------

export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const nav = useNav();
  const data = useData();
  const { openUpload } = useUpload();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(false);

  useEffect(() => setMobileOpen(false), [pathname]);

  const healthy = data.health.data?.status === "ok" && data.health.data.database === "ok";
  const healthLabel = data.backendUnavailable ? "Backend unavailable" : data.health.loading && !data.health.data ? "Connecting…" : healthy ? "All systems operational" : "Degraded";

  return (
    <div className={`shell ${collapsed ? "collapsed" : ""}`}>
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <aside className={`sidebar ${mobileOpen ? "open" : ""}`} aria-label="Primary">
        <div className="sidebar-brand">
          <span className="brand-mark" aria-hidden="true"><Icon name="check" size={16} strokeWidth={2.6} /></span>
          <span className="brand-name">LedgerFlow</span>
          <button type="button" className="icon-btn sidebar-collapse" aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"} onClick={() => setCollapsed(!collapsed)}>
            <Icon name={collapsed ? "chevronRight" : "chevronLeft"} size={16} />
          </button>
          <button type="button" className="icon-btn sidebar-close" aria-label="Close navigation" onClick={() => setMobileOpen(false)}>
            <Icon name="close" size={18} />
          </button>
        </div>
        <nav className="sidebar-nav">
          {nav.map((item) => {
            const active = isActive(pathname, item.href);
            return (
              <Link key={item.href} href={item.href} className={`nav-link ${active ? "active" : ""}`} aria-current={active ? "page" : undefined} title={collapsed ? item.label : undefined}>
                <Icon name={item.icon} size={17} />
                <span className="nav-label">{item.label}</span>
                {item.badge !== undefined && <span className={`nav-badge ${item.tone ?? ""}`}>{item.badge}</span>}
              </Link>
            );
          })}
        </nav>
        <div className="sidebar-footer">
          <span className={`status-dot ${data.backendUnavailable ? "down" : healthy ? "up" : "warn"}`} aria-hidden="true" />
          <span className="nav-label">{healthLabel}</span>
        </div>
      </aside>
      {mobileOpen && <div className="sidebar-scrim" onClick={() => setMobileOpen(false)} aria-hidden="true" />}

      <div className="main-column">
        <header className="topbar">
          <button type="button" className="icon-btn topbar-menu" aria-label="Open navigation" onClick={() => setMobileOpen(true)}>
            <Icon name="menu" size={20} />
          </button>
          <WorkspaceMenu />
          <GlobalSearch />
          <div className="topbar-actions">
            <button type="button" className="btn btn-ghost btn-sm hide-mobile" onClick={() => void data.refresh()} disabled={data.refreshing} aria-label="Refresh data">
              <Icon name="refresh" size={14} className={data.refreshing ? "spin" : ""} />
              <span className="hide-tablet">{data.refreshing ? "Refreshing" : data.lastUpdated ? `Updated ${new Date(data.lastUpdated).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" })}` : "Refresh"}</span>
            </button>
            <button type="button" className="btn btn-primary btn-sm" onClick={() => openUpload("invoice")}>
              <Icon name="upload" size={14} /> <span className="hide-mobile">Upload</span>
            </button>
            <Notifications />
            <ProfileMenu />
          </div>
        </header>

        {data.backendUnavailable && (
          <div className="backend-banner" role="alert">
            <Icon name="database" size={15} />
            <span>
              <strong>Backend unavailable.</strong> Start the FastAPI server on port 8000. Screens show the last data loaded, and no demo data is substituted.
            </span>
            <button type="button" className="btn btn-sm btn-secondary" onClick={() => void data.refresh()}>
              Retry
            </button>
          </div>
        )}

        <main id="main" className="main-content" tabIndex={-1}>
          {children}
        </main>
      </div>

      <nav className="bottom-nav" aria-label="Primary mobile">
        {nav.filter((item) => ["/", "/inbox", "/approvals", "/payments"].includes(item.href)).map((item) => {
          const active = isActive(pathname, item.href);
          return (
            <Link key={item.href} href={item.href} className={active ? "active" : ""} aria-current={active ? "page" : undefined}>
              <Icon name={item.icon} size={19} />
              <span>{item.label.replace("WhatsApp Simulator", "Chat").replace("Approval Queue", "Approvals")}</span>
              {item.badge !== undefined && <span className="bottom-badge">{item.badge}</span>}
            </Link>
          );
        })}
        <button type="button" onClick={() => setMobileOpen(true)}>
          <Icon name="menu" size={19} />
          <span>More</span>
        </button>
      </nav>
    </div>
  );
}
