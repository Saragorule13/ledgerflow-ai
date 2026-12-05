import type { ReactNode } from "react";
import { Icon, type IconName } from "./Icon";

export function EmptyState({
  icon = "checkCircle",
  title,
  message,
  action,
  compact = false,
}: {
  icon?: IconName;
  title: string;
  message?: string;
  action?: ReactNode;
  compact?: boolean;
}) {
  return (
    <div className={`empty-state ${compact ? "compact" : ""}`}>
      <span className="empty-state-icon">
        <Icon name={icon} size={compact ? 18 : 22} />
      </span>
      <h3>{title}</h3>
      {message && <p>{message}</p>}
      {action && <div className="empty-state-action">{action}</div>}
    </div>
  );
}

export function ErrorState({
  title = "Could not load data",
  message,
  onRetry,
  compact = false,
}: {
  title?: string;
  message: string;
  onRetry?: () => void;
  compact?: boolean;
}) {
  return (
    <div className={`error-state ${compact ? "compact" : ""}`} role="alert">
      <span className="error-state-icon">
        <Icon name="alertCircle" size={compact ? 18 : 22} />
      </span>
      <div>
        <h3>{title}</h3>
        <p>{message}</p>
      </div>
      {onRetry && (
        <button type="button" className="btn btn-secondary btn-sm" onClick={onRetry}>
          <Icon name="refresh" size={14} /> Retry
        </button>
      )}
    </div>
  );
}

export function Skeleton({ width, height = 14, radius = 6, className = "" }: { width?: number | string; height?: number; radius?: number; className?: string }) {
  return <span className={`skeleton ${className}`} style={{ width, height, borderRadius: radius }} aria-hidden="true" />;
}

export function LoadingSkeleton({ rows = 4, variant = "list" }: { rows?: number; variant?: "list" | "cards" | "table" | "detail" }) {
  if (variant === "cards") {
    return (
      <div className="skeleton-cards" aria-busy="true" aria-label="Loading">
        {Array.from({ length: rows }, (_, index) => (
          <div className="card skeleton-card" key={index}>
            <Skeleton width="40%" height={11} />
            <Skeleton width="60%" height={26} />
            <Skeleton width="80%" height={10} />
          </div>
        ))}
      </div>
    );
  }
  if (variant === "detail") {
    return (
      <div className="skeleton-detail" aria-busy="true" aria-label="Loading">
        <Skeleton width="45%" height={22} />
        <Skeleton width="30%" height={12} />
        <div className="skeleton-grid">
          {Array.from({ length: 6 }, (_, index) => (
            <Skeleton key={index} height={44} radius={10} />
          ))}
        </div>
        <Skeleton height={160} radius={12} />
      </div>
    );
  }
  return (
    <div className={`skeleton-list ${variant}`} aria-busy="true" aria-label="Loading">
      {Array.from({ length: rows }, (_, index) => (
        <div className="skeleton-row" key={index}>
          <Skeleton width={32} height={32} radius={10} />
          <div>
            <Skeleton width="55%" height={12} />
            <Skeleton width="35%" height={10} />
          </div>
          <Skeleton width={70} height={20} radius={20} />
        </div>
      ))}
    </div>
  );
}

export function Spinner({ size = 14, label }: { size?: number; label?: string }) {
  return (
    <span className="spinner-wrap" role={label ? "status" : undefined}>
      <span className="spinner" style={{ width: size, height: size }} aria-hidden="true" />
      {label && <span className="visually-hidden">{label}</span>}
    </span>
  );
}

/** Banner for a stale-but-usable screen, e.g. the last poll failed. */
export function InlineNotice({ tone = "warning", children }: { tone?: "warning" | "danger" | "info"; children: ReactNode }) {
  return (
    <div className={`inline-notice inline-notice-${tone}`} role={tone === "danger" ? "alert" : "status"}>
      <Icon name={tone === "info" ? "info" : "alert"} size={14} />
      <span>{children}</span>
    </div>
  );
}
