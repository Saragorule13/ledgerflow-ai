"use client";

/**
 * Shared data store. Each backend list is fetched once per refresh cycle
 * and shared by every screen, so switching views does not refetch.
 * Polling pauses while the tab is hidden.
 */
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import {
  api,
  ApiError,
  errorMessage,
  type Approval,
  type ApprovalRun,
  type AuditEvent,
  type Health,
  type InboxMessage,
  type LedgerInvoice,
  type Payment,
  type ReminderApproval,
  type WhatsAppContact,
} from "./api";
import { derivePayments, type PaymentView } from "./domain";

export const POLL_INTERVAL_MS = 15_000;

type ResourceMap = {
  health: Health;
  approvals: Approval[];
  runs: ApprovalRun[];
  invoices: LedgerInvoice[];
  payments: Payment[];
  inbox: InboxMessage[];
  contacts: WhatsAppContact[];
  audit: AuditEvent[];
};

export type ResourceKey = keyof ResourceMap;

export type Resource<T> = {
  data: T | null;
  error: string | null;
  loading: boolean;
  updatedAt: number | null;
};

const LOADERS: { [K in ResourceKey]: () => Promise<ResourceMap[K]> } = {
  health: api.health,
  approvals: api.pendingApprovals,
  runs: () => api.runs(500),
  invoices: api.invoices,
  payments: api.payments,
  inbox: api.inbox,
  contacts: api.contacts,
  audit: api.auditEvents,
};

const KEYS = Object.keys(LOADERS) as ResourceKey[];

type State = { [K in ResourceKey]: Resource<ResourceMap[K]> };

const initialState = Object.fromEntries(
  KEYS.map((key) => [key, { data: null, error: null, loading: true, updatedAt: null }]),
) as State;

type DataContextValue = State & {
  /** True when the backend cannot be reached at all. */
  backendUnavailable: boolean;
  refreshing: boolean;
  lastUpdated: number | null;
  refresh: (keys?: ResourceKey[]) => Promise<void>;
  paymentViews: PaymentView[];
  reminders: ReminderApproval[];
};

const DataContext = createContext<DataContextValue | null>(null);

export function DataProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<State>(initialState);
  const [backendUnavailable, setBackendUnavailable] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const inFlight = useRef(new Map<ResourceKey, Promise<void>>());
  const activeRefreshes = useRef(0);

  const refresh = useCallback(async (keys: ResourceKey[] = KEYS) => {
    const requested = Array.from(new Set(keys));
    const pending = requested
      .map((key) => inFlight.current.get(key))
      .filter((run): run is Promise<void> => Boolean(run));
    const toLoad = requested.filter((key) => !inFlight.current.has(key));
    if (toLoad.length === 0) {
      await Promise.allSettled(pending);
      return;
    }
    activeRefreshes.current += 1;
    setRefreshing(true);
    const run = (async () => {
      const results = await Promise.allSettled(toLoad.map((key) => LOADERS[key]()));
      const networkFailures = results.filter(
        (result) => result.status === "rejected" && result.reason instanceof ApiError && result.reason.backendUnavailable,
      ).length;
      const now = Date.now();
      setState((current) => {
        const next = { ...current };
        results.forEach((result, index) => {
          const key = toLoad[index];
          if (result.status === "fulfilled") {
            next[key] = { data: result.value, error: null, loading: false, updatedAt: now } as never;
          } else {
            // Keep the last good data so a transient failure does not blank the screen.
            next[key] = { ...current[key], error: errorMessage(result.reason), loading: false } as never;
          }
        });
        return next;
      });
      setBackendUnavailable(networkFailures === toLoad.length);
    })();
    toLoad.forEach((key) => inFlight.current.set(key, run));
    try {
      await Promise.allSettled([...pending, run]);
    } finally {
      toLoad.forEach((key) => inFlight.current.delete(key));
      activeRefreshes.current -= 1;
      if (activeRefreshes.current === 0) setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
    const tick = () => {
      if (document.visibilityState === "visible") void refresh();
    };
    const interval = window.setInterval(tick, POLL_INTERVAL_MS);
    document.addEventListener("visibilitychange", tick);
    return () => {
      window.clearInterval(interval);
      document.removeEventListener("visibilitychange", tick);
    };
  }, [refresh]);

  const paymentViews = useMemo(() => derivePayments(state.payments.data ?? []), [state.payments.data]);
  const reminders = useMemo(
    () => (state.approvals.data ?? []).filter((item): item is ReminderApproval => item.kind === "payment_reminder"),
    [state.approvals.data],
  );
  const lastUpdated = useMemo(
    () => Math.max(0, ...KEYS.map((key) => state[key].updatedAt ?? 0)) || null,
    [state],
  );

  const value = useMemo<DataContextValue>(
    () => ({ ...state, backendUnavailable, refreshing, lastUpdated, refresh, paymentViews, reminders }),
    [state, backendUnavailable, refreshing, lastUpdated, refresh, paymentViews, reminders],
  );

  return <DataContext.Provider value={value}>{children}</DataContext.Provider>;
}

export function useData(): DataContextValue {
  const context = useContext(DataContext);
  if (!context) throw new Error("useData must be used inside DataProvider");
  return context;
}

/** Combined loading/error state for a screen that needs several resources. */
export function useResources(keys: ResourceKey[]) {
  const data = useData();
  const loading = keys.some((key) => data[key].loading && data[key].data === null);
  const firstError = keys.map((key) => data[key].error).find(Boolean) ?? null;
  const missing = keys.some((key) => data[key].data === null);
  return { loading, error: missing ? firstError : null, staleError: missing ? null : firstError, unavailable: data.backendUnavailable };
}
