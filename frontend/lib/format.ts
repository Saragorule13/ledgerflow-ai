const inrFormatter = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

const compactInrFormatter = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  notation: "compact",
  maximumFractionDigits: 1,
});

/** Parse a backend decimal string. Returns null for missing or invalid values. */
export function toNumber(value: unknown): number | null {
  if (value === null || value === undefined || value === "") return null;
  const parsed = typeof value === "number" ? value : Number(String(value).replace(/,/g, ""));
  return Number.isFinite(parsed) ? parsed : null;
}

/** Money is summed in paise to avoid binary floating-point drift. */
export function toPaise(value: unknown): number {
  const parsed = toNumber(value);
  return parsed === null ? 0 : Math.round(parsed * 100);
}

export function fromPaise(paise: number): number {
  return paise / 100;
}

/** ₹11,800.00 */
export function formatINR(value: unknown, fallback = "—"): string {
  const parsed = toNumber(value);
  return parsed === null ? fallback : inrFormatter.format(parsed);
}

/** ₹11,800 for whole rupees, ₹11,800.50 otherwise. */
export function formatINRShort(value: unknown, fallback = "—"): string {
  const parsed = toNumber(value);
  if (parsed === null) return fallback;
  return Number.isInteger(Math.round(parsed * 100) / 100) ? inrFormatter.format(parsed).replace(/\.00$/, "") : inrFormatter.format(parsed);
}

export function formatCompactINR(value: unknown, fallback = "—"): string {
  const parsed = toNumber(value);
  return parsed === null ? fallback : compactInrFormatter.format(parsed);
}

export function formatPercent(fraction: number | null | undefined): string {
  if (fraction === null || fraction === undefined || !Number.isFinite(fraction)) return "—";
  return `${Math.round(fraction * 100)}%`;
}

export function formatDate(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
}

export function formatDateTime(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}

export function formatTime(value: string | Date | null | undefined): string {
  if (!value) return "";
  const date = value instanceof Date ? value : new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" });
}

export function formatRelative(value: string | null | undefined, now: number = Date.now()): string {
  if (!value) return "—";
  const time = new Date(value).getTime();
  if (Number.isNaN(time)) return value;
  const seconds = Math.round((now - time) / 1000);
  if (seconds < 45) return "just now";
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.round(hours / 24);
  if (days < 7) return `${days}d ago`;
  return formatDate(value);
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

/** Show only the last 4 digits of a phone number: +91 ••••• •3918 */
export function maskPhone(value: string | null | undefined): string {
  if (!value) return "Unknown sender";
  const digits = value.replace(/\D/g, "");
  if (digits.length < 6) return value;
  const country = digits.length > 10 ? `+${digits.slice(0, digits.length - 10)} ` : "";
  return `${country}••••• •${digits.slice(-4)}`;
}

/** Mask phone numbers inside free text before showing payloads. */
export function redactText(value: string): string {
  return value.replace(/(?<!\d)(?:\+?91[-\s]?)?[6-9]\d{9}(?!\d)/g, "[phone]");
}

export function shortId(value: string | null | undefined): string {
  if (!value) return "—";
  return value.length > 12 ? value.slice(0, 8) : value;
}

export function initials(name: string | null | undefined): string {
  if (!name) return "?";
  const parts = name.replace(/[^\p{L}\p{N}\s]/gu, " ").split(/\s+/).filter(Boolean);
  return (parts[0]?.[0] ?? "?").toUpperCase() + (parts[1]?.[0] ?? "").toUpperCase();
}

export function humanize(value: string | null | undefined): string {
  if (!value) return "—";
  const text = value.replace(/_/g, " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export function plural(count: number, singular: string, pluralForm = `${singular}s`): string {
  return `${count} ${count === 1 ? singular : pluralForm}`;
}
