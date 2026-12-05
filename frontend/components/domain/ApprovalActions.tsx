"use client";

import { useState } from "react";
import type { ApprovalRun } from "../../lib/api";
import { useApprovalActions } from "../../lib/actions";
import { failedRules, ruleLabel, supplierName } from "../../lib/domain";
import { formatINR } from "../../lib/format";
import { ConfirmationDialog } from "../ui/Dialogs";
import { Icon } from "../ui/Icon";

type Pending = "approve" | "reject" | "override" | null;

/**
 * Approve, reject, and override controls for one invoice run. Every action
 * goes through a confirmation dialog. Held runs need an override reason first.
 */
export function RunActions({
  run,
  size = "md",
  layout = "row",
  onDone,
}: {
  run: ApprovalRun;
  size?: "sm" | "md";
  layout?: "row" | "stack";
  onDone?: (action: "approve" | "reject" | "override") => void;
}) {
  const actions = useApprovalActions();
  const [dialog, setDialog] = useState<Pending>(null);
  const busy = actions.isPending(`run:${run.run_id}`);
  const label = `${run.candidate?.invoice_number ?? "Invoice"} from ${supplierName(run.candidate)}`;
  const failures = failedRules(run.rule_results);
  const sizeClass = size === "sm" ? "btn-sm" : "";

  if (run.status !== "needs_approval" && run.status !== "held") return null;

  const summary = (
    <dl className="dialog-summary">
      <div>
        <dt>Invoice</dt>
        <dd>{run.candidate?.invoice_number ?? "—"}</dd>
      </div>
      <div>
        <dt>Supplier</dt>
        <dd>{supplierName(run.candidate)}</dd>
      </div>
      <div>
        <dt>Total</dt>
        <dd>{formatINR(run.candidate?.total_amount)}</dd>
      </div>
    </dl>
  );

  return (
    <>
      <div className={`action-group ${layout}`}>
        {run.status === "held" ? (
          <button type="button" className={`btn btn-warning ${sizeClass}`} disabled={busy} onClick={() => setDialog("override")}>
            <Icon name="shield" size={14} /> Override hold
          </button>
        ) : (
          <button type="button" className={`btn btn-primary ${sizeClass}`} disabled={busy} onClick={() => setDialog("approve")}>
            <Icon name="check" size={14} /> {busy ? "Working…" : "Approve"}
          </button>
        )}
        <button type="button" className={`btn btn-danger-ghost ${sizeClass}`} disabled={busy} onClick={() => setDialog("reject")}>
          <Icon name="close" size={14} /> Reject
        </button>
      </div>

      <ConfirmationDialog
        open={dialog === "approve"}
        title="Approve and post this invoice?"
        description="It will be written to the ledger and recorded in the audit trail. Duplicate invoices are blocked by the database."
        confirmLabel="Approve and post"
        onClose={() => setDialog(null)}
        onConfirm={async () => {
          await actions.approveRun(run.run_id, label);
          onDone?.("approve");
        }}
      >
        {summary}
      </ConfirmationDialog>

      <ConfirmationDialog
        open={dialog === "reject"}
        title="Reject this invoice?"
        description="It will not be posted. The rejection is recorded in the audit trail."
        confirmLabel="Reject invoice"
        tone="danger"
        onClose={() => setDialog(null)}
        onConfirm={async () => {
          await actions.rejectRun(run.run_id, label);
          onDone?.("reject");
        }}
      >
        {summary}
      </ConfirmationDialog>

      <ConfirmationDialog
        open={dialog === "override"}
        title="Override the validation hold?"
        description="The invoice moves to Needs approval. It is not posted until someone approves it."
        confirmLabel="Override hold"
        tone="warning"
        requireReason
        reasonLabel="Why is it safe to override?"
        reasonPlaceholder="e.g. Supplier confirmed the GSTIN by phone"
        onClose={() => setDialog(null)}
        onConfirm={async (reason) => {
          await actions.overrideRun(run.run_id, label, reason, false);
          onDone?.("override");
        }}
      >
        {failures.length > 0 && (
          <ul className="dialog-rules">
            {failures.map((rule, index) => (
              <li key={index}>
                <Icon name="alert" size={13} /> <b>{ruleLabel(rule)}:</b> {rule.reason}
              </li>
            ))}
          </ul>
        )}
      </ConfirmationDialog>
    </>
  );
}

export function ReminderActions({
  reminderId,
  message,
  payer,
  amountDue,
  size = "md",
  onDone,
}: {
  reminderId: number;
  message?: string;
  payer?: string;
  amountDue?: unknown;
  size?: "sm" | "md";
  onDone?: (decision: "approve" | "reject") => void;
}) {
  const actions = useApprovalActions();
  const [dialog, setDialog] = useState<"approve" | "reject" | null>(null);
  const busy = actions.isPending(`reminder:${reminderId}`);
  const sizeClass = size === "sm" ? "btn-sm" : "";

  const preview = message ? (
    <blockquote className="reminder-preview">
      <Icon name="chat" size={14} />
      <p>{message}</p>
    </blockquote>
  ) : null;

  return (
    <>
      <div className="action-group row">
        <button type="button" className={`btn btn-primary ${sizeClass}`} disabled={busy} onClick={() => setDialog("approve")}>
          <Icon name="check" size={14} /> {busy ? "Working…" : "Approve reminder"}
        </button>
        <button type="button" className={`btn btn-ghost ${sizeClass}`} disabled={busy} onClick={() => setDialog("reject")}>
          Reject
        </button>
      </div>
      <ConfirmationDialog
        open={dialog === "approve"}
        title="Approve this payment reminder?"
        description={`${payer ?? "The payer"} still owes ${formatINR(amountDue)}. Approval is recorded in the audit trail.`}
        confirmLabel="Approve reminder"
        onClose={() => setDialog(null)}
        onConfirm={async () => {
          await actions.decideReminder(reminderId, "approve");
          onDone?.("approve");
        }}
      >
        {preview}
      </ConfirmationDialog>
      <ConfirmationDialog
        open={dialog === "reject"}
        title="Reject this reminder?"
        description="The reminder will not be sent. The decision is recorded in the audit trail."
        confirmLabel="Reject reminder"
        tone="danger"
        onClose={() => setDialog(null)}
        onConfirm={async () => {
          await actions.decideReminder(reminderId, "reject");
          onDone?.("reject");
        }}
      >
        {preview}
      </ConfirmationDialog>
    </>
  );
}
