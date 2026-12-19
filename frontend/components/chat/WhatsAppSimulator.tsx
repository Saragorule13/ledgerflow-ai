"use client";

import Link from "next/link";
import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { InboxMessage } from "../../lib/api";
import { useChat, type ChatMessage, type InvoiceSummary } from "../../lib/chat";
import { useData } from "../../lib/data";
import { invoiceBalance, statusMeta, supplierName } from "../../lib/domain";
import { formatINR, formatRelative, formatTime, maskPhone, toNumber } from "../../lib/format";
import { linkifyText } from "../../lib/linkify";
import type { FilePreview } from "../../lib/previews";
import { InvoiceDetail, InvoicePreview } from "../domain/InvoiceDetail";
import { TallyExportDetails } from "../domain/TallyExport";
import { RuleResultList } from "../domain/RuleResultList";
import { StatusBadge } from "../ui/Badges";
import { ConfirmationDialog, DetailDrawer } from "../ui/Dialogs";
import { EmptyState, InlineNotice } from "../ui/Feedback";
import { Icon } from "../ui/Icon";
import { Avatar } from "../ui/Layout";
import { ChatComposer } from "./ChatComposer";
import { ChatMessageView, TypingIndicator, type ChatMessageHandlers } from "./ChatMessage";

const SIM_ID = "simulator";

type Conversation = {
  id: string;
  name: string;
  identifier: string;
  preview: string;
  at: string | null;
  unread: number;
  processing: boolean;
  status: { label: string; tone: string } | null;
  live: boolean;
};

function previewOf(message: ChatMessage | undefined): string {
  if (!message) return "No messages yet";
  switch (message.kind) {
    case "text":
      return message.text;
    case "attachment":
      return message.fileKind === "voice" ? "🎙️ Voice note" : `📎 ${message.name}`;
    case "invoice":
      return `Invoice ${message.invoice.invoiceNumber} · ${formatINR(message.invoice.total)}`;
    case "approval":
      return "Approval needed";
    case "payment":
      return message.title;
    case "reminder": {
      const status = message.status ?? "needs_approval";
      if (status === "sent" || status === "approved") return "Reminder sent";
      if (status === "needs_approval") return "Reminder waiting for approval";
      return "Reminder decision recorded";
    }
    case "error":
      return "⚠️ " + message.text;
    case "progress":
      return "Processing…";
    case "document":
      return `📄 ${message.fileName}`;
    case "divider":
      return message.text;
  }
}

/** Conversation-list chip from the latest meaningful agent message. */
function threadStatus(messages: ChatMessage[], runStatus: (runId: string | null) => string | null): Conversation["status"] {
  for (let index = messages.length - 1; index >= 0; index -= 1) {
    const message = messages[index];
    if (message.kind === "reminder") {
      const status = message.status ?? "needs_approval";
      if (status === "sent" || status === "approved") return { label: "Reminder sent", tone: "success" };
      if (status === "delivery_failed") return { label: "Reminder failed", tone: "danger" };
      if (status === "needs_approval") return { label: "Reminder pending", tone: "warning" };
      return { label: "Reminder cancelled", tone: "neutral" };
    }
    if (message.kind === "payment") {
      if (message.rows.length === 0) return { label: message.title, tone: "info" };
      const open = message.rows.filter((row) => row.status === "unmatched" || row.status === "needs_clarification").length;
      if (open === message.rows.length) return { label: "Needs matching", tone: "warning" };
      if (open > 0) return { label: `${message.rows.length - open} matched · ${open} open`, tone: "warning" };
      return { label: "Payments matched", tone: "success" };
    }
    if (message.kind === "approval") {
      const status = runStatus(message.invoice.runId) ?? message.invoice.status;
      if (status === "posted") return { label: "Posted", tone: "success" };
      if (status === "rejected") return { label: "Rejected", tone: "danger" };
      if (status === "archived") return { label: "Archived", tone: "neutral" };
      if (status === "held") return { label: "Held for review", tone: "warning" };
      return { label: "Needs approval", tone: "warning" };
    }
    if (message.kind === "attachment") return { label: "Invoice received", tone: "info" };
    if (message.kind === "error") return { label: "Failed", tone: "danger" };
  }
  return null;
}

function searchTextOf(message: ChatMessage): string {
  switch (message.kind) {
    case "text":
      return message.text;
    case "attachment":
      return `${message.name} ${message.caption ?? ""}`;
    case "progress":
      return message.stages.join(" ");
    case "invoice":
      return `${message.invoice.supplier} ${message.invoice.invoiceNumber} ${message.invoice.total ?? ""} ${message.invoice.status}`;
    case "approval":
      return `${message.reply} ${message.invoice.supplier} ${message.invoice.invoiceNumber} ${message.failures.map((failure) => `${failure.rule} ${failure.reason}`).join(" ")}`;
    case "payment":
      return `${message.title} ${message.balance?.invoiceNumber ?? ""} ${message.rows.map((row) => `${row.payer} ${row.utr} ${row.invoiceNumber ?? ""} ${row.status} ${row.reason}`).join(" ")}`;
    case "reminder":
      return `${message.payer} ${message.invoiceNumber ?? ""} ${message.amountDue ?? ""} ${message.message ?? ""}`;
    case "error":
      return message.text;
    case "document":
      return `${message.fileName} ${message.invoiceNumber ?? ""}`;
    case "divider":
      return message.text;
  }
}

function inboxTextOf(message: InboxMessage): string {
  return `${message.text ?? ""} ${message.response_text ?? ""} ${message.filename ?? ""}`;
}

const UNREGISTERED_BUSINESS_NAMES = [
  "Kaveri Traders",
  "Sunrise Enterprises",
  "Metro Supplies",
  "Anand Distributors",
  "Blue Leaf Trading",
  "Galaxy Traders",
  "Shreeji Enterprises",
  "Prime Distributors",
];

function businessNameFor(sender: string): string {
  let hash = 0;
  for (const char of sender) hash = (hash * 31 + char.charCodeAt(0)) >>> 0;
  return UNREGISTERED_BUSINESS_NAMES[hash % UNREGISTERED_BUSINESS_NAMES.length];
}

function dayKey(value: string): string {
  const date = new Date(value);
  return `${date.getFullYear()}-${date.getMonth()}-${date.getDate()}`;
}

function dayLabel(value: string): string {
  const date = new Date(value);
  const today = new Date();
  const yesterday = new Date();
  yesterday.setDate(today.getDate() - 1);
  if (dayKey(value) === dayKey(today.toISOString())) return "Today";
  if (dayKey(value) === dayKey(yesterday.toISOString())) return "Yesterday";
  return date.toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
}

function groupInbox(inbox: InboxMessage[]): Map<string, InboxMessage[]> {
  const threads = new Map<string, InboxMessage[]>();
  for (const message of inbox) {
    const list = threads.get(message.sender_id) ?? [];
    list.push(message);
    threads.set(message.sender_id, list);
  }
  for (const list of threads.values()) list.sort((a, b) => new Date(a.received_at).getTime() - new Date(b.received_at).getTime());
  return threads;
}

// ---------------------------------------------------------------------------

export function WhatsAppSimulator() {
  const chat = useChat();
  const data = useData();
  const [active, setActive] = useState<string>(SIM_ID);
  const [mobilePane, setMobilePane] = useState<"list" | "thread">("thread");
  const [showContext, setShowContext] = useState(true);
  const [search, setSearch] = useState<string | null>(null);
  const [menuOpen, setMenuOpen] = useState(false);
  const [fullScreen, setFullScreen] = useState(false);

  // F toggles full screen (outside text fields); Esc leaves it unless a
  // dialog or drawer is open, since Esc closes those first.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement;
      const typing = ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName) || target.isContentEditable;
      const overlayOpen = Boolean(document.querySelector("dialog[open], .drawer-layer"));
      if (event.key === "Escape" && fullScreen && !overlayOpen) {
        setFullScreen(false);
      } else if ((event.key === "f" || event.key === "F") && !typing && !overlayOpen && !event.ctrlKey && !event.metaKey && !event.altKey) {
        setFullScreen((value) => !value);
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [fullScreen]);

  // Stop the page behind the overlay from scrolling.
  useEffect(() => {
    if (!fullScreen) return;
    const previous = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = previous;
    };
  }, [fullScreen]);
  const [listQuery, setListQuery] = useState("");
  const [seen, setSeen] = useState<Record<string, number>>({});
  const [atBottom, setAtBottom] = useState(true);

  const [filePreview, setFilePreview] = useState<{ preview: FilePreview | null; name: string } | null>(null);
  const [reviewRunId, setReviewRunId] = useState<string | null>(null);
  const [exportId, setExportId] = useState<number | null>(null);
  const [rejecting, setRejecting] = useState<InvoiceSummary | null>(null);
  const [overriding, setOverriding] = useState<InvoiceSummary | null>(null);
  const [reminderText, setReminderText] = useState<string | null>(null);
  const [payment, setPayment] = useState<{ payer: string; amount: string; invoiceNumber: string } | null>(null);

  const scroller = useRef<HTMLDivElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const { setViewing } = chat;

  useEffect(() => {
    setViewing(active === SIM_ID);
    return () => setViewing(false);
  }, [active, setViewing]);

  // Always start on the simulator thread so the text composer is available.
  useEffect(() => {
    setActive(SIM_ID);
  }, []);

  // Real WhatsApp messages arrive through WAHA and are persisted by the
  // backend. Keep the simulator as a live mirror while this screen is open.
  useEffect(() => {
    const refreshLiveWhatsApp = () => {
      if (document.visibilityState === "visible") {
        void data.refresh(["inbox", "contacts", "runs", "approvals"]);
      }
    };
    refreshLiveWhatsApp();
    const interval = window.setInterval(refreshLiveWhatsApp, 2000);
    return () => window.clearInterval(interval);
  }, [data.refresh]);

  useEffect(() => {
    if (window.innerWidth <= 1280) setShowContext(false);
  }, []);

  useEffect(() => {
    if (!menuOpen) return;
    const close = (event: MouseEvent) => {
      if (!menuRef.current?.contains(event.target as Node)) setMenuOpen(false);
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [menuOpen]);

  const runStatus = useCallback(
    (runId: string | null) => (runId ? data.runs.data?.find((run) => run.run_id === runId)?.status ?? null : null),
    [data.runs.data],
  );

  const threads = useMemo(() => groupInbox(data.inbox.data ?? []), [data.inbox.data]);
  const contacts = useMemo(() => new Map((data.contacts.data ?? []).map((contact) => [contact.phone_number, contact])), [data.contacts.data]);
  // For the demo, merge the most recently active real WhatsApp thread into
  // the main simulator conversation. This keeps the presentation in one chat
  // while still showing the backend's live WhatsApp activity.
  const liveThread = useMemo(() => {
    return [...threads.values()]
      .sort((a, b) => new Date(b[b.length - 1]?.received_at ?? 0).getTime() - new Date(a[a.length - 1]?.received_at ?? 0).getTime())[0] ?? [];
  }, [threads]);
  const liveSender = liveThread[0]?.sender_id ?? null;
  const focusRun = chat.focus ? data.runs.data?.find((run) => run.run_id === chat.focus!.runId) ?? null : null;

  const conversations = useMemo<Conversation[]>(() => {
    const visible = chat.messages.filter((message) => message.kind !== "divider");
    const last = visible[visible.length - 1];
    const liveLast = liveThread[liveThread.length - 1];
    const simulator: Conversation = {
      id: SIM_ID,
      name: focusRun ? supplierName(focusRun.candidate) : "LedgerFlow",
      identifier: liveThread.length ? "Live WhatsApp mirror" : "Simulator session",
      preview: chat.busy
        ? "Processing…"
        : last
          ? previewOf(last)
          : liveLast
            ? liveLast.text || liveLast.response_text || `${liveLast.message_type} message`
            : "No messages yet",
      at: last?.at ?? liveLast?.received_at ?? null,
      unread: active === SIM_ID ? 0 : chat.unread,
      processing: chat.busy,
      status: threadStatus(chat.messages, runStatus),
      live: true,
    };
    const recorded: Conversation[] = [...threads.entries()].filter(([sender]) => sender !== liveSender).map(([sender, messages]) => {
      const lastMessage = messages[messages.length - 1];
      const contact = contacts.get(sender);
      const lastSeen = seen[sender] ?? 0;
      const meta = statusMeta(lastMessage.processing_status);
      return {
        id: `wa:${sender}`,
        name: contact?.party_name || businessNameFor(sender),
        identifier: maskPhone(sender),
        preview: lastMessage.response_text ? `LedgerFlow: ${lastMessage.response_text}` : lastMessage.text || lastMessage.filename || lastMessage.message_type,
        at: lastMessage.received_at,
        unread: active === `wa:${sender}` ? 0 : messages.filter((message) => new Date(message.received_at).getTime() > lastSeen).length,
        processing: lastMessage.processing_status === "queued",
        status: { label: meta.label, tone: meta.tone },
        live: false,
      };
    });
    const outbound = [...chat.outboundReminders.map((item) => ({ ...item, kind: "reminder" as const })), ...chat.outboundVendorReports.map((item) => ({ ...item, kind: "report" as const }))];
    const recipientChats: Conversation[] = [...new Map(outbound.map((message) => [message.supplier, message])).values()].map((message) => ({
      id: `recipient:${message.supplier}`,
      name: message.supplier,
      identifier: "Mock WhatsApp recipient",
      preview: message.text,
      at: message.at,
      unread: 0,
      processing: false,
      status: { label: message.kind === "report" ? "Issue reported" : "Reminder sent", tone: "success" },
      live: true,
    }));
    recorded.sort((a, b) => new Date(b.at ?? 0).getTime() - new Date(a.at ?? 0).getTime());
    return [simulator, ...recipientChats, ...recorded];
  }, [chat.messages, chat.busy, chat.unread, chat.outboundReminders, chat.outboundVendorReports, focusRun, runStatus, threads, contacts, seen, active, liveThread, liveSender]);

  const filtered = conversations.filter((conversation) => !listQuery || `${conversation.name} ${conversation.preview}`.toLowerCase().includes(listQuery.toLowerCase()));
  const current = conversations.find((conversation) => conversation.id === active) ?? conversations[0];

  // Keep the active thread valid: if the previously-selected conversation
  // disappears (e.g. inbox refresh), fall back to the simulator so the text
  // composer stays available instead of landing on a read-only view.
  useEffect(() => {
    if (!conversations.some((conversation) => conversation.id === active)) {
      setActive(SIM_ID);
    }
  }, [conversations, active]);
  const recordedMessages = active.startsWith("wa:") ? threads.get(active.slice(3)) ?? [] : [];
  const recipient = active.startsWith("recipient:") ? active.slice("recipient:".length) : null;
  const recipientMessages = recipient
    ? [...chat.outboundReminders.map((item) => ({ ...item, kind: "reminder" as const })), ...chat.outboundVendorReports.map((item) => ({ ...item, kind: "report" as const }))]
      .filter((message) => message.supplier === recipient)
      .filter((message) => !search || message.text.toLowerCase().includes(search.toLowerCase()))
      .sort((a, b) => new Date(a.at).getTime() - new Date(b.at).getTime())
      .map((message) => ({
        id: message.id,
        at: message.at,
        from: "agent" as const,
        kind: "text" as const,
        outbound: true,
        delivery: "read" as const,
        text: message.text,
      }))
    : [];

  function openConversation(id: string) {
    setActive(id);
    setMobilePane("thread");
    setSearch(null);
    setAtBottom(true);
    if (id.startsWith("wa:")) setSeen((value) => ({ ...value, [id.slice(3)]: Date.now() }));
  }

  // Keep the newest message in view while the reader is at the bottom.
  const scrollToBottom = useCallback(() => {
    const element = scroller.current;
    if (!element) return;
    element.scrollTo({ top: element.scrollHeight, behavior: "smooth" });
    setAtBottom(true);
  }, []);

  useEffect(() => {
    const element = scroller.current;
    if (element && atBottom) element.scrollTo({ top: element.scrollHeight, behavior: "smooth" });
  }, [chat.messages.length, chat.typing, active, recordedMessages.length, atBottom]);

  const handlers = useMemo<ChatMessageHandlers>(
    () => ({
      onOpenFile: (preview, name) => setFilePreview({ preview, name }),
      onViewInvoice: (invoice, fileId) => {
        if (invoice.runId) {
          chat.setFocus({ runId: invoice.runId, invoiceNumber: invoice.invoiceNumber, total: invoice.total });
          setReviewRunId(invoice.runId);
        } else setFilePreview({ preview: chat.getFilePreview(fileId), name: invoice.invoiceNumber });
      },
      onReviewInvoice: (invoice) => {
        if (!invoice.runId) return;
        chat.setFocus({ runId: invoice.runId, invoiceNumber: invoice.invoiceNumber, total: invoice.total });
        setReviewRunId(invoice.runId);
      },
      onApprove: (invoice, held) => {
        if (held) setOverriding(invoice);
        else void chat.approveInvoice(invoice).catch(() => undefined);
      },
      onReject: (invoice) => setRejecting(invoice),
      onApproveReminder: (reminderId, payer) => void chat.approveReminder(reminderId, payer),
      onCancelReminder: (reminderId) => void chat.cancelReminder(reminderId),
      onPreviewReminder: (text) => setReminderText(text),
      onRetry: (messageId) => void chat.retry(messageId),
      onExportTally: (invoice) => void chat.exportToTally(invoice, "xml"),
      onViewExport: (exportId) => setExportId(exportId),
    }),
    [chat],
  );

  function openPaymentDialog() {
    const focus = chat.focus;
    const total = toNumber(focus?.total) ?? 0;
    const balance = focus ? invoiceBalance(focus.invoiceNumber, focus.total, data.paymentViews) : null;
    const suggested = balance && balance.due > 0 ? Math.max(Math.round((balance.due * 0.4) / 100) * 100, 1) : Math.round(total * 0.4) || 500;
    setPayment({
      payer: focusRun ? supplierName(focusRun.candidate) : "",
      amount: suggested.toFixed(2),
      invoiceNumber: focus?.invoiceNumber ?? "",
    });
  }

  const visibleMessages = search ? chat.messages.filter((message) => searchTextOf(message).toLowerCase().includes(search.toLowerCase())) : chat.messages;
  const liveVisible = search ? liveThread.filter((message) => inboxTextOf(message).toLowerCase().includes(search.toLowerCase())) : liveThread;
  const isSimulator = current.id === SIM_ID;
  const isRecipient = current.id.startsWith("recipient:");
  const totalUnread = conversations.reduce((sum, conversation) => sum + conversation.unread, 0);

  return (
    <div className={`wa-shell ${fullScreen ? "wa-fullscreen" : ""}`} role={fullScreen ? "region" : undefined} aria-label={fullScreen ? "WhatsApp Simulator, full screen" : undefined}>
      <div className="wa-banner">
        <div className="wa-banner-title">
          <span className="wa-logo" aria-hidden="true">
            <Icon name="chat" size={16} />
          </span>
          <div>
            <h1>WhatsApp</h1>
            <p>LedgerFlow simulator</p>
          </div>
        </div>
        <div className="wa-banner-status">
          <span className={`wa-live-pill ${data.backendUnavailable ? "down" : "up"}`}>
            <span className="wa-live-dot" aria-hidden="true" />
            {data.backendUnavailable ? "Backend offline" : "Live backend"}
          </span>
          <span className="demo-env-badge">Demo environment</span>
        </div>
        <div className="wa-banner-actions">
          <button type="button" className="btn btn-ghost btn-sm" onClick={chat.reset} disabled={chat.busy || chat.messages.length === 0} aria-label="Reset conversation" title="Reset conversation">
            <Icon name="reset" size={15} />
          </button>
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={() => setFullScreen(!fullScreen)}
            aria-pressed={fullScreen}
            aria-label={fullScreen ? "Exit full screen" : "Full screen"}
            title={fullScreen ? "Exit full screen (Esc)" : "Full screen (F)"}
          >
            <Icon name={fullScreen ? "close" : "expand"} size={15} />
          </button>
        </div>
      </div>

      <div className={`wa-app pane-${mobilePane} ${showContext && isSimulator ? "with-context" : ""}`}>
        <nav className="wa-rail" aria-hidden="true">
          <span className={`wa-rail-item ${isSimulator ? "active" : ""}`}>
            <Icon name="chat" size={21} />
            {totalUnread > 0 && <span className="wa-rail-badge">{totalUnread}</span>}
          </span>
          <span className="wa-rail-item"><Icon name="phone" size={20} /></span>
          <span className="wa-rail-item"><Icon name="clock" size={20} /></span>
          <span className="wa-rail-spacer" />
          <span className="wa-rail-item"><Icon name="settings" size={20} /></span>
          <span className="wa-rail-avatar"><Avatar name="Operator" size={30} /></span>
        </nav>
        {/* Conversation list */}
        <aside className="wa-list" aria-label="Conversations">
          <div className="wa-list-head">
            <h2>Chats</h2>
            <button
              type="button"
              className="wa-icon-btn"
              onClick={() => { openConversation(SIM_ID); chat.loadDemo(); }}
              disabled={chat.busy}
              aria-label={chat.hasDemo ? "Reload demo conversation" : "Load demo conversation"}
              title={chat.hasDemo ? "Reload demo conversation" : "Load demo conversation"}
            >
              <Icon name="edit" size={18} />
            </button>
          </div>
          <label className="wa-search">
            <Icon name="search" size={14} />
            <span className="visually-hidden">Search conversations</span>
            <input type="search" placeholder="Search or start a new chat" value={listQuery} onChange={(event) => setListQuery(event.target.value)} />
          </label>
          <ul className="wa-conversations">
            {filtered.map((conversation) => (
              <li key={conversation.id}>
                <button
                  type="button"
                  className={`wa-conversation ${conversation.id === active ? "active" : ""}`}
                  onClick={() => openConversation(conversation.id)}
                  aria-current={conversation.id === active ? "true" : undefined}
                >
                  <span className="wa-avatar-wrap">
                    <Avatar name={conversation.name} tone={conversation.live ? "whatsapp" : "neutral"} size={48} />
                    {conversation.live && <span className="wa-online-dot" aria-label="Live session" />}
                  </span>
                  <span className="wa-conversation-body">
                    <span className="wa-conversation-top">
                      <span className="wa-conversation-name">{conversation.name}</span>
                      <span className={`wa-conversation-time ${conversation.unread ? "unread" : ""}`}>{conversation.at ? formatTime(conversation.at) : ""}</span>
                    </span>
                    <span className="wa-conversation-preview">
                      {conversation.processing && <span className="wa-processing" aria-label="Processing" />}
                      <span className="truncate">{conversation.preview}</span>
                      {conversation.unread > 0 && <span className="wa-unread" aria-label={`${conversation.unread} unread`}>{conversation.unread}</span>}
                    </span>
                    <span className="wa-conversation-tags">
                      {conversation.live ? <span className="wa-tag live">Simulator</span> : <span className="wa-tag">WhatsApp record</span>}
                      {conversation.status && <span className={`wa-tag tone-${conversation.status.tone}`}>{conversation.status.label}</span>}
                    </span>
                  </span>
                </button>
              </li>
            ))}
            {filtered.length === 0 && <li className="wa-list-note">No conversations match “{listQuery}”.</li>}
          </ul>
          {data.inbox.error && !data.inbox.data && <p className="wa-list-note">Recorded WhatsApp threads are unavailable: {data.inbox.error}</p>}
        </aside>

        {/* Thread */}
        <section className="wa-thread" aria-label={`Conversation with ${current.name}`}>
          <header className="wa-thread-head">
            <button type="button" className="icon-btn wa-back" aria-label="Back to chats" onClick={() => setMobilePane("list")}>
              <Icon name="chevronLeft" size={20} />
            </button>
            <span className="wa-avatar-wrap wa-thread-avatar">
              <Avatar name={current.name} tone={current.live ? "whatsapp" : "neutral"} size={40} />
              {current.live && <span className="wa-online-dot" aria-hidden="true" />}
            </span>
            <div className="wa-thread-title">
              <strong>{current.name}</strong>
              <span>
                {isSimulator ? (
                  data.backendUnavailable ? (
                    <span className="wa-conn down">offline</span>
                  ) : chat.typing ? (
                    <span className="wa-conn typing">typing…</span>
                  ) : (
                    <span className="wa-conn up">online</span>
                  )
                ) : isRecipient ? (
                  <>Mock recipient thread · messages LedgerFlow sent here</>
                ) : (
                  <>{current.identifier} · recorded WhatsApp thread</>
                )}
              </span>
            </div>
            <div className="wa-thread-actions">
              <button type="button" className="icon-btn" aria-label="Search messages" aria-pressed={search !== null} onClick={() => setSearch(search === null ? "" : null)}>
                <Icon name="search" size={18} />
              </button>
              {isSimulator && (
                <button type="button" className="wa-context-button" aria-label="Toggle invoice context" aria-pressed={showContext} onClick={() => setShowContext(!showContext)}>
                  <Icon name="info" size={16} />
                  <span>Context</span>
                </button>
              )}
              <div className="menu-wrap" ref={menuRef}>
                <button type="button" className="icon-btn" aria-label="More actions" aria-expanded={menuOpen} onClick={() => setMenuOpen(!menuOpen)}>
                  <Icon name="more" size={18} />
                </button>
                {menuOpen && (
                  <div className="menu" role="menu">
                    <button type="button" role="menuitem" onClick={() => { setMenuOpen(false); openConversation(SIM_ID); chat.loadDemo(); }}>
                      <Icon name="sparkle" size={14} /> Load demo conversation
                    </button>
                    <button type="button" role="menuitem" onClick={() => { setMenuOpen(false); openPaymentDialog(); }} disabled={!isSimulator}>
                      <Icon name="rupee" size={14} /> Simulate UPI payment
                    </button>
                    <Link role="menuitem" href="/approvals" onClick={() => setMenuOpen(false)}>
                      <Icon name="approvals" size={14} /> Open approval queue
                    </Link>
                    <button type="button" role="menuitem" className="danger" onClick={() => { setMenuOpen(false); chat.reset(); }} disabled={chat.busy}>
                      <Icon name="reset" size={14} /> Reset conversation
                    </button>
                  </div>
                )}
              </div>
            </div>
          </header>

          {search !== null && (
            <div className="wa-thread-search">
              <Icon name="search" size={14} />
              <label className="visually-hidden" htmlFor="wa-thread-search">Search this conversation</label>
              <input id="wa-thread-search" autoFocus value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search this conversation" />
              <button type="button" className="icon-btn" aria-label="Close search" onClick={() => setSearch(null)}>
                <Icon name="close" size={14} />
              </button>
            </div>
          )}

          <div
            className="wa-messages"
            ref={scroller}
            role="log"
            aria-live="polite"
            aria-relevant="additions"
            onScroll={(event) => {
              const element = event.currentTarget;
              setAtBottom(element.scrollHeight - element.scrollTop - element.clientHeight < 90);
            }}
          >
            {isSimulator ? (
              <>
                {chat.messages.length === 0 && liveThread.length === 0 && (
                  <div className="wa-empty">
                    <div className="wa-empty-card">
                      <span className="wa-empty-icon" aria-hidden="true"><Icon name="shield" size={20} /></span>
                      <h3>Start a conversation</h3>
                      <p>Send an invoice PDF or photo, ask “Show pending invoices”, or load the demo conversation to see the full flow.</p>
                      <div className="wa-empty-actions">
                        <button type="button" className="btn btn-primary btn-sm" onClick={chat.loadDemo}>
                          <Icon name="sparkle" size={14} /> Load demo conversation
                        </button>
                        <button type="button" className="btn btn-secondary btn-sm" disabled={chat.busy} onClick={() => void chat.sendText("Show pending invoices")}>
                          <Icon name="approvals" size={14} /> Show pending invoices
                        </button>
                      </div>
                    </div>
                  </div>
                )}
                {liveVisible.length > 0 && (
                  <>
                    <div className="wa-live-divider"><span>Live WhatsApp activity</span></div>
                    <RecordedThread messages={liveVisible} search={search} />
                  </>
                )}
                {visibleMessages.map((message, index) => {
                  const previous = visibleMessages[index - 1];
                  const showDay = !search && (!previous || dayKey(previous.at) !== dayKey(message.at));
                  return (
                    <Fragment key={message.id}>
                      {showDay && <div className="wa-day" role="separator"><span>{dayLabel(message.at)}</span></div>}
                      <ChatMessageView message={message} handlers={handlers} highlight={search || undefined} />
                    </Fragment>
                  );
                })}
                {chat.typing && <TypingIndicator />}
                {search !== null && visibleMessages.length === 0 && liveVisible.length === 0 && (
                  <EmptyState
                    compact
                    icon="search"
                    title="No matches"
                    message={`Nothing in this conversation matches “${search}”.`}
                    action={<button type="button" className="btn btn-ghost btn-sm" onClick={() => setSearch("")}>Clear search</button>}
                  />
                )}
              </>
            ) : isRecipient ? (
              recipientMessages.length === 0 ? (
                <EmptyState
                  compact
                  icon={search ? "search" : "chat"}
                  title={search ? "No matches" : "No messages"}
                  message={search ? `Nothing in this thread matches “${search}”.` : "Reminders and reports LedgerFlow sends to this recipient appear here."}
                />
              ) : (
                <>{recipientMessages.map((message) => <ChatMessageView key={message.id} message={message} handlers={handlers} highlight={search || undefined} />)}</>
              )
            ) : (
              <RecordedThread messages={recordedMessages} search={search} />
            )}
          </div>
          {!atBottom && (
            <button type="button" className="wa-jump" aria-label="Jump to latest message" onClick={scrollToBottom}>
              <Icon name="chevronDown" size={14} /> Latest
            </button>
          )}

          {isSimulator ? (
            <ChatComposer busy={chat.busy} onSendText={(text) => void chat.sendText(text)} onFile={(file) => void chat.sendFile(file)} onSimulatePayment={openPaymentDialog} />
          ) : (
            <div className="wa-readonly">
              <Icon name="info" size={14} />{" "}
              {isRecipient
                ? "Demo recipient thread. These are the reminders and reports LedgerFlow sent from the simulator."
                : "Recorded WhatsApp threads are read-only. Replies are sent by the backend webhook."}
            </div>
          )}
        </section>

        {/* Context panel */}
        {isSimulator && showContext && (
          <aside className="wa-context" aria-label="Invoice context">
            <div className="wa-context-head">
              <span>Invoice context</span>
              <button type="button" className="icon-btn" aria-label="Close invoice context" onClick={() => setShowContext(false)}>
                <Icon name="close" size={16} />
              </button>
            </div>
            <ContextPanel onReview={(runId) => setReviewRunId(runId)} onSimulatePayment={openPaymentDialog} />
          </aside>
        )}
      </div>

      {/* Overlays */}
      <DetailDrawer open={Boolean(filePreview)} title={filePreview?.name ?? "Attachment"} subtitle="Attachment preview" onClose={() => setFilePreview(null)}>
        <InvoicePreview preview={filePreview?.preview ?? null} />
      </DetailDrawer>

      <DetailDrawer open={exportId !== null} title="TallyPrime export" subtitle="Stored file and the voucher it contains" onClose={() => setExportId(null)}>
        {exportId !== null && <TallyExportDetails exportId={exportId} />}
      </DetailDrawer>

      <DetailDrawer open={Boolean(reviewRunId)} wide title="Invoice review" subtitle="Live data from GET /runs/{run_id}" onClose={() => setReviewRunId(null)}>
        {reviewRunId && <InvoiceDetail runId={reviewRunId} />}
      </DetailDrawer>

      <ConfirmationDialog
        open={Boolean(rejecting)}
        title="Reject this invoice?"
        description={rejecting ? `${rejecting.invoiceNumber} from ${rejecting.supplier} (${formatINR(rejecting.total)}) will not be posted.` : undefined}
        confirmLabel="Reject invoice"
        tone="danger"
        onClose={() => setRejecting(null)}
        onConfirm={async () => {
          if (rejecting) await chat.rejectInvoice(rejecting);
        }}
      />

      <ConfirmationDialog
        open={Boolean(overriding)}
        title="Approve a held invoice?"
        description="This invoice failed at least one validation check. The override reason is recorded, then the invoice is approved and posted."
        confirmLabel="Override and approve"
        tone="warning"
        requireReason
        reasonLabel="Why is it safe to approve?"
        reasonPlaceholder="e.g. Supplier confirmed the HSN code by phone"
        onClose={() => setOverriding(null)}
        onConfirm={async (reason) => {
          if (overriding) await chat.approveInvoice(overriding, reason);
        }}
      />

      <ConfirmationDialog
        open={reminderText !== null}
        title="Reminder message"
        description="This is the draft prepared by the backend. Editing drafts is not supported by the current API."
        confirmLabel="Close"
        onClose={() => setReminderText(null)}
        onConfirm={() => undefined}
      >
        <blockquote className="reminder-preview">
          <Icon name="chat" size={14} />
          <p>{reminderText}</p>
        </blockquote>
      </ConfirmationDialog>

      <ConfirmationDialog
        open={payment !== null}
        title="Simulate a UPI payment"
        description="Creates a one-row payment CSV with a SIM- reference and sends it through the real payment matcher. The payment is saved like any other."
        confirmLabel="Send payment"
        onClose={() => setPayment(null)}
        onConfirm={async () => {
          if (!payment) return;
          if (!payment.payer.trim() || !(Number(payment.amount) > 0)) throw new Error("Enter a payer name and an amount above zero.");
          await chat.simulatePayment(payment);
        }}
      >
        {payment && (
          <div className="form-grid">
            <label className="field-label">
              Payer name
              <input className="input" value={payment.payer} onChange={(event) => setPayment({ ...payment, payer: event.target.value })} required />
            </label>
            <label className="field-label">
              Amount (₹)
              <input className="input" inputMode="decimal" value={payment.amount} onChange={(event) => setPayment({ ...payment, amount: event.target.value.replace(/[^0-9.]/g, "") })} required />
            </label>
            <label className="field-label">
              Invoice reference
              <input className="input mono" value={payment.invoiceNumber} onChange={(event) => setPayment({ ...payment, invoiceNumber: event.target.value })} placeholder="e.g. INV-1042" />
              <span className="field-hint">Put in the narration so the matcher can find the invoice.</span>
            </label>
          </div>
        )}
      </ConfirmationDialog>
    </div>
  );
}

// ---------------------------------------------------------------------------

function RecordedThread({ messages, search }: { messages: InboxMessage[]; search: string | null }) {
  const visible = search ? messages.filter((message) => inboxTextOf(message).toLowerCase().includes(search.toLowerCase())) : messages;
  if (visible.length === 0) {
    return search ? (
      <EmptyState compact icon="search" title="No matches" message={`Nothing in this thread matches “${search}”.`} />
    ) : (
      <EmptyState compact icon="chat" title="No messages" />
    );
  }
  return (
    <>
      {visible.map((message) => {
        const meta = statusMeta(message.processing_status);
        return (
          <div key={message.message_id}>
            <div className="msg-row out">
              <div className="bubble out">
                {message.message_type === "text" ? (
                  <p className="bubble-text">{linkifyText(message.text ?? "", search || undefined)}</p>
                ) : (
                  <div className="doc-attachment static">
                    <span className="doc-icon pdf" aria-hidden="true">{message.message_type === "image" ? "IMG" : message.message_type === "audio" ? "AUD" : "DOC"}</span>
                    <span className="doc-text">
                      <span className="doc-name">{message.filename ?? `${message.message_type} message`}</span>
                      <span className="doc-meta">{message.route ?? "unrouted"}</span>
                    </span>
                  </div>
                )}
                <span className="bubble-meta">
                  <StatusBadge status={message.processing_status} size="sm" label={meta.label} />
                  <time dateTime={message.received_at}>{formatTime(message.received_at)}</time>
                </span>
              </div>
            </div>
            {message.processing_error && message.processing_status === "failed" && (
              <div className="msg-row in">
                <div className="bubble in bubble-error">
                  <div className="chat-error"><Icon name="alertCircle" size={14} /><p>{message.processing_error}</p></div>
                </div>
              </div>
            )}
            {message.response_text && (
              <div className="msg-row in">
                <div className="bubble in">
                  <p className="bubble-text">{linkifyText(message.response_text, search || undefined)}</p>
                  <span className="bubble-meta"><time dateTime={message.received_at}>{formatRelative(message.received_at)}</time></span>
                </div>
              </div>
            )}
          </div>
        );
      })}
    </>
  );
}

function ContextPanel({ onReview, onSimulatePayment }: { onReview: (runId: string) => void; onSimulatePayment: () => void }) {
  const chat = useChat();
  const data = useData();
  const focus = chat.focus;
  const run = focus ? data.runs.data?.find((item) => item.run_id === focus.runId) ?? null : null;

  if (!focus) {
    return (
      <div className="wa-context-empty">
        <EmptyState compact icon="invoice" title="No invoice in focus" message="Upload an invoice in the chat and its live status, checks, and payments appear here." />
        {chat.hasDemo && <InlineNotice tone="info">The demo conversation is sample data, so it has no live context.</InlineNotice>}
      </div>
    );
  }

  const status = run?.status ?? "needs_approval";
  const balance = invoiceBalance(focus.invoiceNumber, focus.total, data.paymentViews);
  const payments = data.paymentViews.filter((payment) => payment.matched_invoice_number?.toUpperCase() === focus.invoiceNumber.toUpperCase());

  return (
    <div className="wa-context-body">
      <p className="eyebrow">Invoice in focus</p>
      <h3>{run ? supplierName(run.candidate) : focus.invoiceNumber}</h3>
      <p className="mono muted small">{focus.invoiceNumber}</p>
      <div className="wa-context-status">
        <StatusBadge status={status} />
        <strong>{formatINR(focus.total)}</strong>
      </div>

      {status === "posted" && (
        <dl className="wa-context-balance">
          <div><dt>Received</dt><dd>{formatINR(balance.paid)}</dd></div>
          {balance.excess > 0 ? (
            <div className="excess"><dt>Excess</dt><dd>+{formatINR(balance.excess)}</dd></div>
          ) : (
            <div className={balance.due > 0 ? "due" : "clear"}><dt>Remaining</dt><dd>{formatINR(balance.due)}</dd></div>
          )}
        </dl>
      )}

      {run && (
        <div className="wa-context-section">
          <p className="label">Validation</p>
          <RuleResultList rules={run.rule_results} compact />
        </div>
      )}

      {payments.length > 0 && (
        <div className="wa-context-section">
          <p className="label">Payments</p>
          <ul className="wa-context-payments">
            {payments.map((payment) => (
              <li key={payment.payment_id}>
                <span className="mono small">{payment.utr}</span>
                <strong>{formatINR(payment.amount)}</strong>
                <StatusBadge status={payment.state} size="sm" />
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="wa-context-actions">
        <button type="button" className="btn btn-secondary btn-sm" onClick={() => onReview(focus.runId)}>
          <Icon name="eye" size={14} /> Review details
        </button>
        {status === "posted" && (
          <button type="button" className="btn btn-ghost btn-sm" onClick={onSimulatePayment} disabled={chat.busy}>
            <Icon name="rupee" size={14} /> Simulate payment
          </button>
        )}
        <Link className="text-link small" href={`/approvals?run=${encodeURIComponent(focus.runId)}`}>
          Open in approval queue →
        </Link>
      </div>
    </div>
  );
}
