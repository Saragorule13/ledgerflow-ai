import type { ReactNode } from "react";
import { statusMeta, type Tone } from "../../lib/domain";
import { formatPercent } from "../../lib/format";
import { Icon, type IconName } from "./Icon";

const TONE_ICON: Record<Tone, IconName> = {
  success: "check",
  warning: "clock",
  danger: "xCircle",
  info: "info",
  neutral: "info",
  primary: "sparkle",
};

/** Status pill with an icon, so state never depends on colour alone. */
export function StatusBadge({
  status,
  label,
  tone,
  size = "md",
  showIcon = true,
}: {
  status?: string | null;
  label?: string;
  tone?: Tone;
  size?: "sm" | "md";
  showIcon?: boolean;
}) {
  const meta = statusMeta(status);
  const resolvedTone = tone ?? meta.tone;
  return (
    <span className={`badge badge-${resolvedTone} badge-${size}`} title={meta.hint}>
      {showIcon && <Icon name={TONE_ICON[resolvedTone]} size={size === "sm" ? 11 : 12} strokeWidth={2.4} />}
      {label ?? meta.label}
    </span>
  );
}

export function confidenceTone(value: number | null | undefined): Tone {
  if (value === null || value === undefined) return "neutral";
  if (value >= 0.9) return "success";
  if (value >= 0.85) return "info";
  return "warning";
}

export function ConfidenceBadge({ value, compact = false }: { value: number | null | undefined; compact?: boolean }) {
  const tone = confidenceTone(value);
  const text = value === null || value === undefined ? "No score" : formatPercent(value);
  const qualifier = tone === "success" ? "High" : tone === "info" ? "OK" : tone === "warning" ? "Low" : "";
  return (
    <span className={`confidence confidence-${tone}`} aria-label={`Confidence ${text}${qualifier ? `, ${qualifier}` : ""}`}>
      <span className="confidence-meter" aria-hidden="true">
        <span style={{ width: `${Math.round((value ?? 0) * 100)}%` }} />
      </span>
      <span className="confidence-value">{text}</span>
      {!compact && qualifier && <span className="confidence-qualifier">{qualifier}</span>}
    </span>
  );
}

export function Tag({ children, tone = "neutral", icon }: { children: ReactNode; tone?: Tone; icon?: IconName }) {
  return (
    <span className={`tag tag-${tone}`}>
      {icon && <Icon name={icon} size={12} />}
      {children}
    </span>
  );
}
