import Link from "next/link";
import type { Tone } from "../../lib/domain";
import { formatDateTime, formatRelative } from "../../lib/format";
import { Icon, type IconName } from "../ui/Icon";

export type TimelineEntry = {
  id: string;
  at: string;
  title: string;
  detail?: string;
  tone: Tone;
  icon?: IconName;
  href?: string | null;
  meta?: string;
};

const TONE_ICON: Record<Tone, IconName> = {
  success: "checkCircle",
  warning: "alert",
  danger: "xCircle",
  info: "invoice",
  neutral: "clock",
  primary: "sparkle",
};

export function ActivityTimeline({ entries, relative = true }: { entries: TimelineEntry[]; relative?: boolean }) {
  return (
    <ol className="timeline">
      {entries.map((entry) => {
        const content = (
          <>
            <span className={`timeline-dot tone-${entry.tone}`} aria-hidden="true">
              <Icon name={entry.icon ?? TONE_ICON[entry.tone]} size={12} />
            </span>
            <div className="timeline-body">
              <div className="timeline-title">{entry.title}</div>
              {entry.detail && <div className="timeline-detail">{entry.detail}</div>}
              {entry.meta && <div className="timeline-meta">{entry.meta}</div>}
            </div>
            <time className="timeline-time" dateTime={entry.at} title={formatDateTime(entry.at)}>
              {relative ? formatRelative(entry.at) : formatDateTime(entry.at)}
            </time>
          </>
        );
        return (
          <li key={entry.id} className="timeline-item">
            {entry.href ? (
              <Link href={entry.href} className="timeline-link">
                {content}
              </Link>
            ) : (
              <div className="timeline-link">{content}</div>
            )}
          </li>
        );
      })}
    </ol>
  );
}
