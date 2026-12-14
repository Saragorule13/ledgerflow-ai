"use client";

/**
 * Approval mutations shared by the queue, the invoice page, and the chat.
 * Each action is keyed so a second click while a request is in flight is
 * ignored, and every success refreshes the shared data store.
 */
import { useCallback, useRef, useState } from "react";
import { useToast } from "../components/ui/Toast";
import { api } from "./api";
import { useData } from "./data";

export function useApprovalActions() {
  const { refresh } = useData();
  const toast = useToast();
  const inFlight = useRef(new Set<string>());
  const [pending, setPending] = useState<ReadonlySet<string>>(new Set());

  const guard = useCallback(
    async <T,>(key: string, task: () => Promise<T>): Promise<T> => {
      if (inFlight.current.has(key)) throw new Error("This action is already in progress.");
      inFlight.current.add(key);
      setPending(new Set(inFlight.current));
      try {
        return await task();
      } finally {
        inFlight.current.delete(key);
        setPending(new Set(inFlight.current));
      }
    },
    [],
  );

  const approveRun = useCallback(
    (runId: string, label: string) =>
      guard(`run:${runId}`, async () => {
        const result = await api.approveRun(runId);
        const auto = result.auto_export;
        if (auto?.status === "blocked") {
          toast.error(
            "Approved, but the TallyPrime voucher is blocked",
            auto.blockers?.[0] ?? "Review the export panel on the invoice.",
          );
        } else if (auto?.status === "skipped") {
          toast.success("Invoice approved", `${label} was posted. TallyPrime: ${auto.reason ?? "skipped."}`);
        } else if (auto?.file_name) {
          toast.success("Invoice approved", `${label} was posted. TallyPrime voucher ready: ${auto.file_name}`);
        } else {
          toast.success("Invoice approved", `${label} was posted to the ledger.`);
        }
        await refresh();
        return result;
      }),
    [guard, refresh, toast],
  );

  const rejectRun = useCallback(
    (runId: string, label: string) =>
      guard(`run:${runId}`, async () => {
        const result = await api.rejectRun(runId);
        toast.success("Invoice rejected", `${label} will not be posted.`);
        await refresh();
        return result;
      }),
    [guard, refresh, toast],
  );

  /** Override records the reason, then the run needs a normal approval. */
  const overrideRun = useCallback(
    (runId: string, label: string, reason: string, thenApprove: boolean) =>
      guard(`run:${runId}`, async () => {
        await api.overrideRun(runId, reason);
        if (!thenApprove) {
          toast.success("Hold overridden", `${label} moved to Needs approval.`);
          await refresh();
          return null;
        }
        try {
          const result = await api.approveRun(runId);
          toast.success("Invoice approved", `${label} was posted after the override.`);
          return result;
        } finally {
          await refresh();
        }
      }),
    [guard, refresh, toast],
  );

  const decideReminder = useCallback(
    (reminderId: number, decision: "approve" | "reject") =>
      guard(`reminder:${reminderId}`, async () => {
        const result = decision === "approve" ? await api.approveReminder(reminderId) : await api.rejectReminder(reminderId);
        if (decision === "reject") toast.success("Reminder cancelled", "Nothing was sent. Recorded in the audit trail.");
        else if (result.delivery?.status === "delivery_failed") toast.error("Reminder approved but not delivered", result.delivery.error ?? "Delivery failed.");
        else if (result.delivery?.channels?.some((channel) => channel.channel === "email")) toast.success("Reminder sent", "Delivered through the configured channels.");
        else toast.success("Reminder sent", result.delivery?.channel === "whatsapp" ? "Delivered on WhatsApp." : "Delivered to the WhatsApp Simulator.");
        await refresh();
        return result;
      }),
    [guard, refresh, toast],
  );

  const isPending = useCallback((key: string) => pending.has(key), [pending]);

  return { approveRun, rejectRun, overrideRun, decideReminder, isPending };
}
