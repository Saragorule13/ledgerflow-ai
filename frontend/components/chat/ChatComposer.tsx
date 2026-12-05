"use client";

import { useEffect, useRef, useState } from "react";
import { Icon } from "../ui/Icon";

export const SUGGESTED_PROMPTS = [
  "Show pending invoices",
  "Check payment status",
  "Upload invoice",
  "Show unmatched payments",
  "Explain this invoice",
  "Export to TallyPrime",
  "Set up TallyPrime",
  "Send payment reminder",
] as const;

const EMOJI = ["👍", "🙏", "✅", "📄", "💰", "⏳", "😊", "❓"];

export function ChatComposer({
  disabled,
  busy,
  onSendText,
  onFile,
  onSimulatePayment,
}: {
  disabled?: boolean;
  busy: boolean;
  onSendText: (text: string) => void;
  onFile: (file: File) => void;
  onSimulatePayment: () => void;
}) {
  const [draft, setDraft] = useState("");
  const [menu, setMenu] = useState<"attach" | "emoji" | null>(null);
  const documentInput = useRef<HTMLInputElement>(null);
  const voiceInput = useRef<HTMLInputElement>(null);
  const csvInput = useRef<HTMLInputElement>(null);
  const textInput = useRef<HTMLInputElement>(null);
  const wrapper = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!menu) return;
    const close = (event: MouseEvent | KeyboardEvent) => {
      if (event instanceof KeyboardEvent ? event.key === "Escape" : !wrapper.current?.contains(event.target as Node)) setMenu(null);
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", close);
    };
  }, [menu]);

  function send() {
    const text = draft.trim();
    if (!text || busy || disabled) return;
    onSendText(text);
    setDraft("");
  }

  function picked(input: HTMLInputElement | null) {
    const file = input?.files?.[0];
    if (file) onFile(file);
    if (input) input.value = "";
    setMenu(null);
  }

  return (
    <div className="composer" ref={wrapper}>
      <div className="prompt-row" aria-label="Suggested prompts">
        {SUGGESTED_PROMPTS.map((prompt) => (
          <button
            key={prompt}
            type="button"
            className="prompt-chip"
            disabled={busy || disabled}
            onClick={() => (prompt === "Upload invoice" ? documentInput.current?.click() : onSendText(prompt))}
          >
            {prompt === "Upload invoice" && <Icon name="upload" size={12} />}
            {prompt}
          </button>
        ))}
      </div>

      <div className="composer-bar">
        <div className="composer-tools">
          <button type="button" className="composer-icon" aria-label="Insert emoji" aria-expanded={menu === "emoji"} onClick={() => setMenu(menu === "emoji" ? null : "emoji")} disabled={disabled}>
            <Icon name="smile" size={20} />
          </button>
          <button type="button" className="composer-icon" aria-label="Attach a file" aria-expanded={menu === "attach"} onClick={() => setMenu(menu === "attach" ? null : "attach")} disabled={busy || disabled}>
            <Icon name="paperclip" size={20} />
          </button>
          {menu === "emoji" && (
            <div className="composer-popover emoji-grid" role="menu" aria-label="Emoji">
              {EMOJI.map((emoji) => (
                <button
                  key={emoji}
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setDraft((value) => value + emoji);
                    setMenu(null);
                    textInput.current?.focus();
                  }}
                >
                  {emoji}
                </button>
              ))}
            </div>
          )}
          {menu === "attach" && (
            <div className="composer-popover attach-menu" role="menu" aria-label="Attach">
              <button type="button" role="menuitem" onClick={() => documentInput.current?.click()}>
                <span className="attach-icon doc"><Icon name="file" size={16} /></span> Invoice image or PDF
              </button>
              <button type="button" role="menuitem" onClick={() => voiceInput.current?.click()}>
                <span className="attach-icon voice"><Icon name="mic" size={16} /></span> Voice note
              </button>
              <button type="button" role="menuitem" onClick={() => csvInput.current?.click()}>
                <span className="attach-icon csv"><Icon name="csv" size={16} /></span> Payment CSV
              </button>
              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  setMenu(null);
                  onSimulatePayment();
                }}
              >
                <span className="attach-icon pay"><Icon name="rupee" size={16} /></span> Simulate UPI payment
              </button>
            </div>
          )}
        </div>

        <label className="composer-input">
          <span className="visually-hidden">Message</span>
          <input
            ref={textInput}
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey) {
                event.preventDefault();
                send();
              }
            }}
            placeholder={disabled ? "This thread is read-only" : "Type a message · try “Iska payment pending hai kya?”"}
            disabled={disabled}
          />
        </label>

        <button type="button" className="composer-voice" aria-label="Send a voice note" onClick={() => voiceInput.current?.click()} disabled={busy || disabled} hidden={draft.length > 0}>
          <Icon name="mic" size={20} />
        </button>
        <button type="button" className="composer-send" aria-label="Send message" onClick={send} disabled={busy || disabled || !draft.trim()} hidden={draft.length === 0}>
          <Icon name="send" size={18} />
        </button>
      </div>

      <input ref={documentInput} type="file" className="visually-hidden" accept=".pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png" tabIndex={-1} aria-hidden="true" onChange={(event) => picked(event.currentTarget)} />
      <input ref={voiceInput} type="file" className="visually-hidden" accept=".wav,.mp3,.m4a,.ogg,.opus,audio/*" tabIndex={-1} aria-hidden="true" onChange={(event) => picked(event.currentTarget)} />
      <input ref={csvInput} type="file" className="visually-hidden" accept=".csv,text/csv" tabIndex={-1} aria-hidden="true" onChange={(event) => picked(event.currentTarget)} />
    </div>
  );
}
