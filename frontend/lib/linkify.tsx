import type { ReactNode } from "react";

const URL_PATTERN = /(https?:\/\/[^\s<>"']+)/gi;
const TRAILING_PUNCTUATION = /[.,;:!?]+$/;

function trimUrl(raw: string): { url: string; trailing: string } {
  let url = raw;
  let trailing = "";
  const punctuation = url.match(TRAILING_PUNCTUATION);
  if (punctuation) {
    trailing = punctuation[0] + trailing;
    url = url.slice(0, -punctuation[0].length);
  }
  while (url.endsWith(")") && !url.includes("(")) {
    trailing = ")" + trailing;
    url = url.slice(0, -1);
  }
  return { url, trailing };
}

function withHighlight(text: string, highlight?: string, keyPrefix = ""): ReactNode[] {
  if (!highlight) return [text];
  const lower = text.toLowerCase();
  const needle = highlight.toLowerCase();
  const nodes: ReactNode[] = [];
  let cursor = 0;
  let index = lower.indexOf(needle);
  while (index >= 0) {
    if (index > cursor) nodes.push(text.slice(cursor, index));
    nodes.push(<mark key={`${keyPrefix}-mark-${index}`}>{text.slice(index, index + highlight.length)}</mark>);
    cursor = index + highlight.length;
    index = lower.indexOf(needle, cursor);
  }
  if (cursor < text.length) nodes.push(text.slice(cursor));
  return nodes;
}

export function linkifyText(text: string, highlight?: string): ReactNode[] {
  const source = text ?? "";
  const nodes: ReactNode[] = [];
  let cursor = 0;
  let match: RegExpExecArray | null;
  URL_PATTERN.lastIndex = 0;
  while ((match = URL_PATTERN.exec(source)) !== null) {
    const start = match.index;
    if (start > cursor) {
      nodes.push(...withHighlight(source.slice(cursor, start), highlight, `t-${cursor}`));
    }
    const { url, trailing } = trimUrl(match[0]);
    if (url) {
      nodes.push(
        <a
          key={`url-${start}`}
          className="chat-link"
          href={url}
          target="_blank"
          rel="noopener noreferrer"
        >
          {url}
        </a>,
      );
    }
    if (trailing) nodes.push(trailing);
    cursor = start + match[0].length;
  }
  if (cursor < source.length) {
    nodes.push(...withHighlight(source.slice(cursor), highlight, `t-${cursor}`));
  }
  return nodes.length > 0 ? nodes : [source];
}
