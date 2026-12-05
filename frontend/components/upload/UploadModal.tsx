"use client";

import Link from "next/link";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api, errorMessage, type PaymentSubmitResult, type SimulatedUploadResult, type SubmitInvoiceResult } from "../../lib/api";
import { useData } from "../../lib/data";
import { failedRules, ruleLabel, supplierName } from "../../lib/domain";
import { formatBytes, formatINR, humanize } from "../../lib/format";
import { usePreviews } from "../../lib/previews";
import { StatusBadge } from "../ui/Badges";
import { Icon } from "../ui/Icon";
import { useToast } from "../ui/Toast";
import { detectKind, UPLOAD_KINDS, UploadDropzone, type UploadKind } from "./UploadDropzone";

// ---------------------------------------------------------------------------
// Processing stages
// ---------------------------------------------------------------------------

export const INVOICE_STAGES = ["Uploading", "Reading document", "Extracting fields", "Running validation rules", "Creating approval task"];
const PAYMENT_STAGES = ["Uploading", "Parsing CSV", "Matching payments", "Preparing reminders"];
const VOICE_STAGES = ["Uploading", "Converting audio", "Transcribing", "Preparing reply"];

/** Seconds after the upload finishes when each later stage is shown. */
const STAGE_DELAYS = [0, 0, 2.5, 9, 15];

export function stagesFor(kind: UploadKind): string[] {
  return kind === "invoice" ? INVOICE_STAGES : kind === "payments" ? PAYMENT_STAGES : VOICE_STAGES;
}

/**
 * The backend handles each upload in a single request, so stages after
 * "Uploading" advance on a timer and complete when the response arrives.
 */
export function useStageClock(running: boolean, uploaded: boolean, stageCount: number) {
  const [stage, setStage] = useState(0);
  useEffect(() => {
    if (!running) return;
    if (!uploaded) {
      setStage(0);
      return;
    }
    setStage(1);
    const timers = STAGE_DELAYS.slice(2, stageCount).map((delay, index) =>
      window.setTimeout(() => setStage((current) => Math.max(current, index + 2)), delay * 1000),
    );
    return () => timers.forEach((timer) => window.clearTimeout(timer));
  }, [running, uploaded, stageCount]);
  return stage;
}

export function StageList({
  stages,
  active,
  done,
  failed,
  progress,
}: {
  stages: string[];
  active: number;
  done: boolean;
  failed: boolean;
  progress: number;
}) {
  return (
    <ol className="stage-list" aria-label="Processing progress">
      {stages.map((label, index) => {
        const state = done ? "done" : failed && index === active ? "failed" : index < active ? "done" : index === active ? "active" : "waiting";
        return (
          <li key={label} className={`stage stage-${state}`}>
            <span className="stage-dot" aria-hidden="true">
              {state === "done" ? <Icon name="check" size={11} strokeWidth={3} /> : state === "failed" ? <Icon name="close" size={11} strokeWidth={3} /> : null}
            </span>
            <span className="stage-label">
              {label}
              {index === 0 && state === "active" && <span className="stage-progress"> {Math.round(progress * 100)}%</span>}
            </span>
            <span className="visually-hidden">{state}</span>
          </li>
        );
      })}
    </ol>
  );
}

// ---------------------------------------------------------------------------
// Results
// ---------------------------------------------------------------------------

type UploadResult =
  | { kind: "invoice"; body: SubmitInvoiceResult }
  | { kind: "payments"; body: PaymentSubmitResult }
  | { kind: "voice"; body: SimulatedUploadResult };

function InvoiceResult({ body, onClose }: { body: SubmitInvoiceResult; onClose: () => void }) {
  const failures = failedRules(body.rule_results);
  return (
    <div className="upload-result">
      <div className="upload-result-head">
        <StatusBadge status={body.status} />
        <strong>{supplierName(body.candidate)}</strong>
        <span className="mono muted">{body.candidate.invoice_number}</span>
        <strong className="upload-result-amount">{formatINR(body.candidate.total_amount)}</strong>
      </div>
      <p className="muted small">
        {body.rule_results.length - failures.length}/{body.rule_results.length} checks passed.
        {body.status === "held" ? " The invoice is held until the issues below are resolved or overridden." : " The invoice is waiting for approval."}
      </p>
      {failures.length > 0 && (
        <ul className="dialog-rules">
          {failures.map((rule, index) => (
            <li key={index}>
              <Icon name="alert" size={13} /> <b>{ruleLabel(rule)}:</b> {rule.reason}
            </li>
          ))}
        </ul>
      )}
      <Link className="btn btn-primary" href={`/approvals?run=${encodeURIComponent(body.run_id)}`} onClick={onClose}>
        Open approval item <Icon name="arrowRight" size={14} />
      </Link>
    </div>
  );
}

function PaymentsResult({ body, onClose }: { body: PaymentSubmitResult; onClose: () => void }) {
  const counts = body.payments.reduce<Record<string, number>>((acc, row) => {
    acc[row.match.status] = (acc[row.match.status] ?? 0) + 1;
    return acc;
  }, {});
  const reminders = body.payments.filter((row) => row.reminder_id).length;
  const unmatched = (counts.unmatched ?? 0) + (counts.needs_clarification ?? 0);
  return (
    <div className="upload-result">
      <div className="result-counts">
        {Object.entries(counts).map(([status, count]) => (
          <div key={status}>
            <strong>{count}</strong>
            <StatusBadge status={status} size="sm" />
          </div>
        ))}
      </div>
      <ul className="result-rows">
        {body.payments.map((row) => (
          <li key={row.payment_id}>
            <span className="mono">{row.payment.utr}</span>
            <span>{row.payment.payer_name}</span>
            <strong>{formatINR(row.payment.amount)}</strong>
            <StatusBadge status={row.match.status} size="sm" />
          </li>
        ))}
      </ul>
      <p className="muted small">
        {reminders > 0 ? `${reminders} reminder draft${reminders === 1 ? "" : "s"} created for approval.` : "No reminders were needed."}
      </p>
      <div className="action-group row">
        <Link className="btn btn-primary" href="/payments" onClick={onClose}>
          View payments
        </Link>
        {unmatched > 0 && (
          <Link className="btn btn-secondary" href="/payments?filter=unmatched" onClick={onClose}>
            Review {unmatched} unmatched
          </Link>
        )}
      </div>
    </div>
  );
}

function VoiceResult({ body }: { body: SimulatedUploadResult }) {
  return (
    <div className="upload-result">
      <p className="label">Transcript · {humanize(body.language)}</p>
      <blockquote className="reminder-preview">
        <Icon name="mic" size={14} />
        <p>{body.message}</p>
      </blockquote>
      <p className="label">LedgerFlow reply</p>
      <p>{body.reply}</p>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Modal + provider
// ---------------------------------------------------------------------------

type UploadContextValue = { openUpload: (kind?: UploadKind) => void };
const UploadContext = createContext<UploadContextValue | null>(null);

export function useUpload(): UploadContextValue {
  const context = useContext(UploadContext);
  if (!context) throw new Error("useUpload must be used inside UploadProvider");
  return context;
}

export function UploadProvider({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const [initialKind, setInitialKind] = useState<UploadKind>("invoice");
  const openUpload = useCallback((kind: UploadKind = "invoice") => {
    setInitialKind(kind);
    setOpen(true);
  }, []);
  const value = useMemo(() => ({ openUpload }), [openUpload]);
  return (
    <UploadContext.Provider value={value}>
      {children}
      <UploadModal open={open} initialKind={initialKind} onClose={() => setOpen(false)} />
    </UploadContext.Provider>
  );
}

function UploadModal({ open, initialKind, onClose }: { open: boolean; initialKind: UploadKind; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  const { refresh } = useData();
  const previews = usePreviews();
  const toast = useToast();
  const [kind, setKind] = useState<UploadKind>(initialKind);
  const [file, setFile] = useState<File | null>(null);
  const [progress, setProgress] = useState(0);
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<UploadResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const stages = stagesFor(kind);
  const stage = useStageClock(running, progress >= 1, stages.length);

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) {
      setKind(initialKind);
      setFile(null);
      setResult(null);
      setError(null);
      setProgress(0);
      dialog.showModal();
    }
    if (!open && dialog.open) dialog.close();
  }, [open, initialKind]);

  async function start(selected: File) {
    const detected = detectKind(selected) ?? kind;
    setKind(detected);
    setFile(selected);
    setResult(null);
    setError(null);
    setProgress(0);
    setRunning(true);
    try {
      if (detected === "invoice") {
        const body = await api.submitInvoice(selected, setProgress);
        previews.register(body.run_id, selected);
        setResult({ kind: "invoice", body });
        toast.success(body.status === "held" ? "Invoice held for review" : "Approval task created", `${body.candidate.invoice_number} · ${formatINR(body.candidate.total_amount)}`);
      } else if (detected === "payments") {
        const body = await api.submitPayments(selected, setProgress);
        setResult({ kind: "payments", body });
        toast.success("Payments matched", `${body.payments.length} payment${body.payments.length === 1 ? "" : "s"} processed.`);
      } else {
        const body = await api.simulateUpload(selected, setProgress);
        setResult({ kind: "voice", body });
      }
      await refresh();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setRunning(false);
    }
  }

  const done = Boolean(result);
  const failed = Boolean(error);

  return (
    <dialog
      ref={ref}
      className="dialog dialog-wide"
      aria-labelledby="upload-title"
      onCancel={(event) => {
        if (running) event.preventDefault();
        else onClose();
      }}
    >
      <div className="dialog-body">
        <div className="dialog-header-row">
          <h2 id="upload-title">Upload to LedgerFlow</h2>
          <button type="button" className="icon-btn" aria-label="Close upload" onClick={onClose} disabled={running}>
            <Icon name="close" size={18} />
          </button>
        </div>

        <div className="kind-picker" role="radiogroup" aria-label="What are you uploading?">
          {(Object.keys(UPLOAD_KINDS) as UploadKind[]).map((option) => (
            <button
              key={option}
              type="button"
              role="radio"
              aria-checked={kind === option}
              className={`kind-option ${kind === option ? "active" : ""}`}
              onClick={() => !running && setKind(option)}
              disabled={running}
            >
              <Icon name={UPLOAD_KINDS[option].icon} size={18} />
              <span>{UPLOAD_KINDS[option].label}</span>
            </button>
          ))}
        </div>

        {!running && !done && <UploadDropzone kinds={[kind]} onFile={(selected) => void start(selected)} />}

        {file && (running || done || failed) && (
          <div className="upload-file">
            <Icon name={UPLOAD_KINDS[kind].icon} size={18} />
            <div>
              <strong>{file.name}</strong>
              <span className="muted small">{formatBytes(file.size)}</span>
            </div>
            {progress < 1 && running && (
              <div className="progress" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(progress * 100)} aria-label="Upload progress">
                <span style={{ width: `${Math.round(progress * 100)}%` }} />
              </div>
            )}
          </div>
        )}

        {file && (running || done || failed) && <StageList stages={stages} active={stage} done={done} failed={failed} progress={progress} />}
        {running && progress >= 1 && <p className="muted small">Stages after upload are estimated. The backend processes the file in one request.</p>}

        {error && (
          <div className="inline-notice inline-notice-danger" role="alert">
            <Icon name="alertCircle" size={14} />
            <span>{error}</span>
          </div>
        )}

        {result?.kind === "invoice" && <InvoiceResult body={result.body} onClose={onClose} />}
        {result?.kind === "payments" && <PaymentsResult body={result.body} onClose={onClose} />}
        {result?.kind === "voice" && <VoiceResult body={result.body} />}

        {(done || failed) && (
          <div className="dialog-actions">
            <button type="button" className="btn btn-ghost" onClick={() => { setFile(null); setResult(null); setError(null); setProgress(0); }}>
              Upload another
            </button>
            <button type="button" className="btn btn-secondary" onClick={onClose}>
              Done
            </button>
          </div>
        )}
      </div>
    </dialog>
  );
}
