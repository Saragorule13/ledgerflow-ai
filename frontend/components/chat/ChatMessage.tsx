"use client";

import { memo, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import type { ChatMessage as Message, Delivery, InvoiceSummary } from "../../lib/chat";
import { useChat } from "../../lib/chat";
import { useData } from "../../lib/data";
import { statusMeta } from "../../lib/domain";
import { formatBytes, formatINR, formatINRShort, formatPercent, formatTime, humanize, toNumber } from "../../lib/format";
import type { FilePreview } from "../../lib/previews";
import { StatusBadge } from "../ui/Badges";
import { Icon } from "../ui/Icon";

// ---------------------------------------------------------------------------
// Bubble chrome
// ---------------------------------------------------------------------------

function Ticks({ delivery }: { delivery: Delivery }) {
  if (delivery === "sending") return <Icon name="clock" size={12} className="tick sending" aria-label="Sending" />;
  if (delivery === "failed") return <Icon name="alertCircle" size={12} className="tick failed" aria-label="Not delivered" />;
  const double = delivery === "delivered" || delivery === "read";
  return (
    <svg className={`tick ${delivery}`} width="16" height="11" viewBox="0 0 16 11" role="img" aria-label={humanize(delivery)}>
      <path d="M1 6l3 3 6-7" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
      {double && <path d="M6 9l1 0 7-7" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />}
    </svg>
  );
}

const LANGUAGE_LABEL: Record<string, string> = { english: "EN", hinglish: "Hinglish", hindi: "हिन्दी" };

function Meta({ at, delivery, language, demo }: { at: string; delivery?: Delivery; language?: string; demo?: boolean }) {
  return (
    <span className="bubble-meta">
      {demo && <span className="demo-flag">Demo data</span>}
      {language && <span className="lang-chip" title={`Reply language: ${humanize(language)}`}>{LANGUAGE_LABEL[language] ?? language}</span>}
      <time dateTime={at}>{formatTime(at)}</time>
      {delivery && <Ticks delivery={delivery} />}
    </span>
  );
}

function Bubble({
  side,
  children,
  wide = false,
  tone,
}: {
  side: "out" | "in";
  children: ReactNode;
  wide?: boolean;
  tone?: "error" | "card";
}) {
  return (
    <div className={`msg-row ${side}`}>
      <div className={`bubble ${side} ${wide ? "wide" : ""} ${tone ? `bubble-${tone}` : ""}`}>{children}</div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Attachments
// ---------------------------------------------------------------------------

function Waveform({ seed, playing, progress }: { seed: string; playing: boolean; progress: number }) {
  const bars = useMemo(() => {
    let hash = 0;
    for (const char of seed) hash = (hash * 31 + char.charCodeAt(0)) >>> 0;
    return Array.from({ length: 32 }, (_, index) => {
      hash = (hash * 1103515245 + 12345) >>> 0;
      return 25 + ((hash >> 8) % 70) * (index % 6 === 0 ? 0.6 : 1);
    });
  }, [seed]);
  return (
    <span className={`waveform ${playing ? "playing" : ""}`} aria-hidden="true">
      {bars.map((height, index) => (
        <span key={index} style={{ height: `${Math.min(height, 100)}%` }} className={index / bars.length <= progress ? "played" : ""} />
      ))}
    </span>
  );
}

function VoiceAttachment({ name, preview }: { name: string; preview: FilePreview | null }) {
  const audio = useRef<HTMLAudioElement | null>(null);
  const [playing, setPlaying] = useState(false);
  const [progress, setProgress] = useState(0);
  const [duration, setDuration] = useState<number | null>(null);

  useEffect(() => {
    if (!preview) return;
    const element = new Audio(preview.url);
    audio.current = element;
    element.onloadedmetadata = () => setDuration(Number.isFinite(element.duration) ? element.duration : null);
    element.ontimeupdate = () => setProgress(element.duration ? element.currentTime / element.duration : 0);
    element.onended = () => {
      setPlaying(false);
      setProgress(0);
    };
    return () => {
      element.pause();
      audio.current = null;
    };
  }, [preview]);

  return (
    <div className="voice-note">
      <button
        type="button"
        className="voice-play"
        disabled={!preview}
        aria-label={playing ? "Pause voice note" : "Play voice note"}
        onClick={() => {
          const element = audio.current;
          if (!element) return;
          if (playing) element.pause();
          else void element.play();
          setPlaying(!playing);
        }}
      >
        <Icon name={playing ? "pause" : "play"} size={14} />
      </button>
      <Waveform seed={name} playing={playing} progress={progress} />
      <span className="voice-duration">{duration ? `${Math.floor(duration / 60)}:${String(Math.round(duration % 60)).padStart(2, "0")}` : "Voice"}</span>
    </div>
  );
}

function Attachment({ message, onOpen }: { message: Extract<Message, { kind: "attachment" }>; onOpen: (preview: FilePreview | null, name: string) => void }) {
  const { getFilePreview } = useChat();
  const preview = getFilePreview(message.fileId);

  if (message.fileKind === "voice") return <VoiceAttachment name={message.name} preview={preview} />;

  if (message.fileKind === "image" && preview) {
    return (
      <button type="button" className="image-attachment" onClick={() => onOpen(preview, message.name)} aria-label={`Open ${message.name}`}>
        {/* Local blob URL preview; next/image does not apply. */}
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={preview.url} alt="" />
      </button>
    );
  }

  const isCsv = message.fileKind === "csv";
  return (
    <button type="button" className="doc-attachment" onClick={() => onOpen(preview, message.name)} aria-label={`Open ${message.name}`}>
      <span className={`doc-icon ${isCsv ? "csv" : "pdf"}`} aria-hidden="true">
        {isCsv ? "CSV" : message.fileKind === "image" ? "IMG" : "PDF"}
      </span>
      <span className="doc-text">
        <span className="doc-name">{message.name}</span>
        <span className="doc-meta">
          {isCsv ? "Spreadsheet" : message.fileKind === "image" ? "Image" : "Document"} · {formatBytes(message.size)}
        </span>
      </span>
    </button>
  );
}

// ---------------------------------------------------------------------------
// Agent cards
// ---------------------------------------------------------------------------

function ProgressCard({ message }: { message: Extract<Message, { kind: "progress" }> }) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    if (message.state !== "running") return;
    const timer = window.setInterval(() => setNow(Date.now()), 500);
    return () => window.clearInterval(timer);
  }, [message.state]);

  const elapsed = ((message.finishedAt ?? now) - message.startedAt) / 1000;
  // Stages after upload are estimated; the request completes them all at once.
  const thresholds = [0, 1.5, 4, 10];
  const active = message.state === "done" ? message.stages.length : Math.min(message.stages.length - 1, thresholds.filter((value) => elapsed >= value).length - 1);

  if (message.state === "done") {
    return (
      <div className="progress-done">
        <Icon name="checkCircle" size={14} /> Processed in {elapsed.toFixed(1)}s
      </div>
    );
  }
  return (
    <div className="chat-progress" aria-live="polite">
      <ol>
        {message.stages.map((stage, index) => {
          const state = message.state === "failed" && index === active ? "failed" : index < active ? "done" : index === active ? "active" : "waiting";
          return (
            <li key={stage} className={`stage-${state}`}>
              <span className="stage-dot" aria-hidden="true">
                {state === "done" ? <Icon name="check" size={10} strokeWidth={3} /> : state === "failed" ? <Icon name="close" size={10} strokeWidth={3} /> : null}
              </span>
              {stage}
              {state === "active" && <span className="dots" aria-hidden="true"><i /><i /><i /></span>}
            </li>
          );
        })}
      </ol>
      {message.state === "failed" && <p className="chat-progress-failed">Processing stopped.</p>}
    </div>
  );
}

function useLiveRunStatus(invoice: InvoiceSummary) {
  const { runs } = useData();
  if (!invoice.runId) return invoice.status;
  return runs.data?.find((run) => run.run_id === invoice.runId)?.status ?? invoice.status;
}

function InvoiceCard({ message, onView, onReview }: { message: Extract<Message, { kind: "invoice" }>; onView: () => void; onReview: () => void }) {
  const { invoice } = message;
  const status = useLiveRunStatus(invoice);
  return (
    <div className="chat-card">
      <div className="chat-card-head">
        <Icon name="invoice" size={15} />
        <span>Invoice details extracted</span>
        <StatusBadge status={status} size="sm" />
      </div>
      <dl className="chat-fields">
        <div><dt>Supplier</dt><dd>{invoice.supplier}</dd></div>
        <div><dt>Invoice number</dt><dd className="mono">{invoice.invoiceNumber}</dd></div>
        <div><dt>Total</dt><dd className="strong">{formatINR(invoice.total)}</dd></div>
        <div><dt>GST</dt><dd>{formatINR(invoice.tax)}</dd></div>
        <div><dt>Confidence</dt><dd>{formatPercent(invoice.confidence)}</dd></div>
        {invoice.checks.total > 0 && <div><dt>Checks</dt><dd>{invoice.checks.passed}/{invoice.checks.total} passed</dd></div>}
      </dl>
      <div className="chat-card-actions">
        <button type="button" className="chat-btn" onClick={onView} disabled={message.demo}>
          <Icon name="eye" size={14} /> View invoice
        </button>
        <button type="button" className="chat-btn" onClick={onReview} disabled={message.demo || !invoice.runId}>
          <Icon name="approvals" size={14} /> Review details
        </button>
      </div>
    </div>
  );
}

function ApprovalRequestCard({
  message,
  onApprove,
  onReject,
  onReview,
  onExportTally,
}: {
  message: Extract<Message, { kind: "approval" }>;
  onApprove: (invoice: InvoiceSummary, held: boolean) => void;
  onReject: (invoice: InvoiceSummary) => void;
  onReview: (invoice: InvoiceSummary) => void;
  onExportTally: (invoice: InvoiceSummary) => void;
}) {
  const { isActionPending } = useChat();
  const status = useLiveRunStatus(message.invoice);
  const pending = message.invoice.runId ? isActionPending(`run:${message.invoice.runId}`) : false;
  const decided = status !== "needs_approval" && status !== "held";
  const disabled = Boolean(message.demo) || pending || decided || !message.invoice.runId;

  return (
    <div className="chat-card">
      <div className="chat-card-head">
        <Icon name={status === "held" ? "shield" : "approvals"} size={15} />
        <span>{status === "held" ? "Held for review" : decided ? "Decision recorded" : "Approval needed"}</span>
        <StatusBadge status={status} size="sm" />
      </div>
      <p className="chat-card-text">{message.reply}</p>
      {message.failures.length > 0 && (
        <ul className="chat-failures">
          {message.failures.map((failure, index) => (
            <li key={index}>
              <Icon name="alert" size={12} /> <b>{failure.rule}:</b> {failure.reason}
            </li>
          ))}
        </ul>
      )}
      {decided ? (
        <>
          <p className={`chat-decision tone-${statusMeta(status).tone}`}>
            <Icon name={status === "posted" ? "checkCircle" : "xCircle"} size={14} /> {status === "posted" ? "Approved and posted to the ledger" : `Invoice ${statusMeta(status).label.toLowerCase()}`}
          </p>
          {status === "posted" && (
            <div className="chat-card-actions">
              <button
                type="button"
                className="chat-btn primary"
                disabled={Boolean(message.demo) || !message.invoice.runId || isActionPending(`tally:${message.invoice.runId}`)}
                onClick={() => onExportTally(message.invoice)}
              >
                <Icon name="download" size={14} /> Export approved invoice to TallyPrime
              </button>
            </div>
          )}
        </>
      ) : (
        <div className="chat-card-actions">
          <button type="button" className="chat-btn primary" disabled={disabled} onClick={() => onApprove(message.invoice, status === "held")}>
            <Icon name={status === "held" ? "shield" : "check"} size={14} /> {pending ? "Working…" : status === "held" ? "Approve with override" : "Approve"}
          </button>
          <button type="button" className="chat-btn danger" disabled={disabled} onClick={() => onReject(message.invoice)}>
            <Icon name="close" size={14} /> Reject
          </button>
          <button type="button" className="chat-btn" disabled={Boolean(message.demo) || !message.invoice.runId} onClick={() => onReview(message.invoice)}>
            Review
          </button>
        </div>
      )}
    </div>
  );
}

function PaymentCard({ message }: { message: Extract<Message, { kind: "payment" }> }) {
  return (
    <div className="chat-card">
      <div className="chat-card-head">
        <Icon name="rupee" size={15} />
        <span>{message.title}</span>
      </div>
      {message.balance && (
        <div className="chat-balance">
          <div><span>Invoice total</span><strong>{formatINR(message.balance.total)}</strong></div>
          <div><span>Received</span><strong>{formatINR(message.balance.paid)}</strong></div>
          {toNumber(message.balance.excess)! > 0 ? (
            <div className="excess"><span>Excess · needs reconciliation</span><strong>+{formatINR(message.balance.excess)}</strong></div>
          ) : (
            <div className="due"><span>Remaining</span><strong>{formatINR(message.balance.due)}</strong></div>
          )}
        </div>
      )}
      <ul className="chat-payments">
        {message.rows.map((row) => (
          <li key={row.utr}>
            <div>
              <strong>{formatINR(row.amount)}</strong> <span className="muted">from {row.payer}</span>
              <div className="mono muted small">{row.utr}{row.invoiceNumber ? ` → ${row.invoiceNumber}` : ""}</div>
            </div>
            <div className="chat-payment-status">
              <StatusBadge status={row.status} size="sm" label={row.status === "overpaid" ? "Overpaid · reconcile" : undefined} />
              {row.status === "partial" && row.amountDue && <span className="small due-text">{formatINR(row.amountDue)} due</span>}
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}

function ReminderCard({
  message,
  onApprove,
  onCancel,
}: {
  message: Extract<Message, { kind: "reminder" }>;
  onApprove: (reminderId: number, payer: string) => void;
  onCancel: (reminderId: number) => void;
}) {
  const { reminders, paymentViews } = useData();
  const { isActionPending } = useChat();
  const pendingReminder = message.reminderId ? reminders.find((item) => item.reminder_id === message.reminderId) : undefined;
  const settledStatus = message.reminderId ? paymentViews.find((payment) => payment.reminder_id === message.reminderId)?.reminder_status : undefined;
  // The chat's own record of the decision wins; then the live queue; then payments.
  const status = message.demo ? "needs_approval" : message.status && message.status !== "needs_approval" ? message.status : pendingReminder ? "needs_approval" : settledStatus ?? message.status ?? "needs_approval";
  const text = message.message ?? pendingReminder?.message;
  const busy = message.reminderId ? isActionPending(`reminder:${message.reminderId}`) : false;
  const decided = status !== "needs_approval";
  const sent = status === "sent" || status === "approved";

  return (
    <div className="chat-card">
      <div className="chat-card-head">
        <Icon name="bell" size={15} />
        <span>Payment reminder</span>
        <StatusBadge status={decided ? status : "reminder_pending"} size="sm" />
      </div>
      <p className="chat-card-text">
        <strong>{formatINRShort(message.amountDue)}</strong> due from {message.payer}
        {message.invoiceNumber ? ` on ${message.invoiceNumber}` : ""}.
      </p>
      {text && <p className="chat-reminder-draft">“{text}”</p>}
      {decided ? (
        <p className={`chat-decision tone-${statusMeta(status).tone}`}>
          <Icon name={sent ? "checkCircle" : "xCircle"} size={14} /> {status === "sent" ? "Reminder sent" : `Reminder ${statusMeta(status).label.toLowerCase()}`}
        </p>
      ) : (
        <div className="chat-card-actions">
          <button
            type="button"
            className="chat-btn primary"
            disabled={Boolean(message.demo) || busy || !message.reminderId}
            onClick={() => message.reminderId && onApprove(message.reminderId, message.payer)}
          >
            <Icon name="check" size={14} /> {busy ? "Sending…" : "Approve reminder"}
          </button>
          <button
            type="button"
            className="chat-btn danger"
            disabled={Boolean(message.demo) || busy || !message.reminderId}
            onClick={() => message.reminderId && onCancel(message.reminderId)}
          >
            <Icon name="close" size={14} /> Cancel
          </button>
        </div>
      )}
    </div>
  );
}
function DocumentCard({ message, onViewExport }: { message: Extract<Message, { kind: "document" }>; onViewExport: (exportId: number) => void }) {
  const isJson = message.fileType === "application/json";
  const downloadable = Boolean(message.downloadUrl) && !message.demo;
  return (
    <div className="chat-document">
      <a
        className={`doc-attachment ${downloadable ? "" : "static"}`}
        href={downloadable ? message.downloadUrl : undefined}
        download={downloadable ? message.fileName : undefined}
        aria-label={downloadable ? `Download ${message.fileName}` : message.fileName}
        onClick={(event) => {
          if (!downloadable) event.preventDefault();
        }}
      >
        <span className={`doc-icon ${isJson ? "json" : "xml"}`} aria-hidden="true">{isJson ? "JSON" : "XML"}</span>
        <span className="doc-text">
          <span className="doc-name">{message.fileName}</span>
          <span className="doc-meta">
            TallyPrime voucher · {formatBytes(message.fileSize)}
            {message.invoiceNumber ? ` · ${message.invoiceNumber}` : ""}
          </span>
        </span>
        {downloadable && <Icon name="download" size={18} className="doc-download" />}
      </a>
      <div className="chat-card-actions">
        {downloadable ? (
          <a className="chat-btn primary" href={message.downloadUrl} download={message.fileName}>
            <Icon name="download" size={14} /> Download file
          </a>
        ) : (
          <button type="button" className="chat-btn primary" disabled>
            <Icon name="download" size={14} /> Download file
          </button>
        )}
        <button type="button" className="chat-btn" disabled={!message.exportId || message.demo} onClick={() => message.exportId && onViewExport(message.exportId)}>
          <Icon name="eye" size={14} /> View export details
        </button>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Dispatcher
// ---------------------------------------------------------------------------

export type ChatMessageHandlers = {
  onOpenFile: (preview: FilePreview | null, name: string) => void;
  onViewInvoice: (invoice: InvoiceSummary, fileId: string | null) => void;
  onReviewInvoice: (invoice: InvoiceSummary) => void;
  onApprove: (invoice: InvoiceSummary, held: boolean) => void;
  onReject: (invoice: InvoiceSummary) => void;
  onApproveReminder: (reminderId: number, payer: string) => void;
  onPreviewReminder: (text: string) => void;
  onCancelReminder: (reminderId: number) => void;
  onRetry: (messageId: string) => void;
  onExportTally: (invoice: InvoiceSummary) => void;
  onViewExport: (exportId: number) => void;
};

export const ChatMessageView = memo(function ChatMessageView({ message, handlers, highlight }: { message: Message; handlers: ChatMessageHandlers; highlight?: string }) {
  const mark = (text: string) => {
    if (!highlight) return text;
    const index = text.toLowerCase().indexOf(highlight.toLowerCase());
    if (index < 0) return text;
    return (
      <>
        {text.slice(0, index)}
        <mark>{text.slice(index, index + highlight.length)}</mark>
        {text.slice(index + highlight.length)}
      </>
    );
  };

  switch (message.kind) {
    case "divider":
      return (
        <div className={`chat-divider ${message.tone}`} role="separator">
          <span>{message.tone === "demo" && <Icon name="info" size={12} />} {message.text}</span>
        </div>
      );
    case "text":
      if (message.from === "vendor") {
        return (
          <Bubble side="out">
            <p className="bubble-text">{mark(message.text)}</p>
            <Meta at={message.at} delivery={message.delivery} demo={message.demo} />
          </Bubble>
        );
      }
      return (
        <Bubble side={message.outbound ? "out" : "in"}>
          <p className="bubble-text">{mark(message.text)}</p>
          <Meta at={message.at} delivery={message.outbound ? message.delivery : undefined} language={message.language} demo={message.demo} />
        </Bubble>
      );
    case "attachment":
      return (
        <Bubble side="out" wide={message.fileKind === "image"}>
          <Attachment message={message} onOpen={handlers.onOpenFile} />
          {message.caption && <p className="bubble-text">{message.caption}</p>}
          <Meta at={message.at} delivery={message.delivery} demo={message.demo} />
        </Bubble>
      );
    case "progress":
      return (
        <Bubble side="in">
          <ProgressCard message={message} />
        </Bubble>
      );
    case "invoice":
      return (
        <Bubble side="in" wide tone="card">
          <InvoiceCard message={message} onView={() => handlers.onViewInvoice(message.invoice, message.fileId)} onReview={() => handlers.onReviewInvoice(message.invoice)} />
          <Meta at={message.at} demo={message.demo} />
        </Bubble>
      );
    case "approval":
      return (
        <Bubble side="in" wide tone="card">
          <ApprovalRequestCard message={message} onApprove={handlers.onApprove} onReject={handlers.onReject} onReview={handlers.onReviewInvoice} onExportTally={handlers.onExportTally} />
          <Meta at={message.at} language={message.language} demo={message.demo} />
        </Bubble>
      );
    case "payment":
      return (
        <Bubble side="in" wide tone="card">
          <PaymentCard message={message} />
          <Meta at={message.at} demo={message.demo} />
        </Bubble>
      );
    case "reminder":
      return (
        <Bubble side="in" wide tone="card">
          <ReminderCard message={message} onApprove={handlers.onApproveReminder} onCancel={handlers.onCancelReminder} />
          <Meta at={message.at} demo={message.demo} />
        </Bubble>
      );
    case "document":
      return (
        <Bubble side="in" wide tone="card">
          <DocumentCard message={message} onViewExport={handlers.onViewExport} />
          <Meta at={message.createdAt} demo={message.demo} />
        </Bubble>
      );
    case "error":
      return (
        <Bubble side="in" tone="error">
          <div className="chat-error" role="alert">
            <Icon name={message.unavailable ? "database" : "alertCircle"} size={15} />
            <p>{message.text}</p>
          </div>
          {message.retry && (
            <button type="button" className="chat-btn" onClick={() => handlers.onRetry(message.id)}>
              <Icon name="refresh" size={13} /> Retry
            </button>
          )}
          <Meta at={message.at} />
        </Bubble>
      );
  }
});

export function TypingIndicator() {
  return (
    <div className="msg-row in" aria-live="polite">
      <div className="bubble in typing" aria-label="LedgerFlow is typing">
        <span className="dots" aria-hidden="true"><i /><i /><i /></span>
      </div>
    </div>
  );
}
