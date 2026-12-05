"use client";

import { useId, useRef, useState } from "react";
import { formatBytes } from "../../lib/format";
import { Icon, type IconName } from "../ui/Icon";

export const MAX_UPLOAD_BYTES = 10 * 1024 * 1024;

export type UploadKind = "invoice" | "payments" | "voice";

/** Accepted types mirror the backend validators (file_upload.py, payment_csv.py, voice_notes.py). */
export const UPLOAD_KINDS: Record<UploadKind, { label: string; icon: IconName; extensions: string[]; accept: string; hint: string }> = {
  invoice: {
    label: "Invoice image or PDF",
    icon: "invoice",
    extensions: [".jpg", ".jpeg", ".png", ".pdf"],
    accept: ".jpg,.jpeg,.png,.pdf,image/jpeg,image/png,application/pdf",
    hint: "JPG, PNG, or PDF up to 10 MB",
  },
  payments: {
    label: "Payment CSV",
    icon: "csv",
    extensions: [".csv"],
    accept: ".csv,text/csv",
    hint: "Columns: transaction_date, utr, payer_name, amount, narration",
  },
  voice: {
    label: "Voice note",
    icon: "mic",
    extensions: [".wav", ".mp3", ".m4a", ".ogg", ".opus"],
    accept: ".wav,.mp3,.m4a,.ogg,.opus,audio/*",
    hint: "WAV, MP3, M4A, OGG. Non-WAV needs ffmpeg on the server",
  },
};

const INVOICE_MIME: Record<string, string> = { ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".pdf": "application/pdf" };

export function detectKind(file: File): UploadKind | null {
  const extension = `.${file.name.toLowerCase().split(".").pop() ?? ""}`;
  return (Object.keys(UPLOAD_KINDS) as UploadKind[]).find((kind) => UPLOAD_KINDS[kind].extensions.includes(extension)) ?? null;
}

/** Returns a friendly validation error, or null when the file can be sent. */
export function validateFile(file: File, allowed: UploadKind[]): string | null {
  const kind = detectKind(file);
  if (!kind || !allowed.includes(kind)) {
    const accepted = allowed.flatMap((item) => UPLOAD_KINDS[item].extensions).join(", ");
    return `“${file.name}” is not a supported file. Use ${accepted}.`;
  }
  if (file.size === 0) return `“${file.name}” is empty.`;
  if (file.size > MAX_UPLOAD_BYTES) return `“${file.name}” is ${formatBytes(file.size)}. The limit is 10 MB.`;
  if (kind === "invoice") {
    const extension = `.${file.name.toLowerCase().split(".").pop()}`;
    if (file.type && file.type !== INVOICE_MIME[extension]) {
      return `“${file.name}” looks like ${file.type}, which does not match its extension.`;
    }
  }
  return null;
}

export function UploadDropzone({
  kinds,
  onFile,
  disabled = false,
  compact = false,
}: {
  kinds: UploadKind[];
  onFile: (file: File) => void;
  disabled?: boolean;
  compact?: boolean;
}) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const inputId = useId();
  const accept = kinds.map((kind) => UPLOAD_KINDS[kind].accept).join(",");

  function handle(files: FileList | null) {
    const file = files?.[0];
    if (!file) return;
    const problem = validateFile(file, kinds);
    setError(problem);
    if (!problem) onFile(file);
  }

  return (
    <div>
      <div
        className={`dropzone ${dragging ? "dragging" : ""} ${disabled ? "disabled" : ""} ${compact ? "compact" : ""}`}
        onDragOver={(event) => {
          event.preventDefault();
          if (!disabled) setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(event) => {
          event.preventDefault();
          setDragging(false);
          if (!disabled) handle(event.dataTransfer.files);
        }}
      >
        <span className="dropzone-icon" aria-hidden="true">
          <Icon name="upload" size={20} />
        </span>
        <div>
          <p className="dropzone-title">
            Drag a file here or{" "}
            <label htmlFor={inputId} className="text-link">
              browse
            </label>
          </p>
          <p className="dropzone-hint">{kinds.map((kind) => UPLOAD_KINDS[kind].hint).join(" · ")}</p>
        </div>
        <input
          ref={inputRef}
          id={inputId}
          type="file"
          className="visually-hidden"
          accept={accept}
          disabled={disabled}
          onChange={(event) => {
            handle(event.target.files);
            event.currentTarget.value = "";
          }}
        />
      </div>
      {error && (
        <p className="field-error" role="alert">
          <Icon name="alertCircle" size={13} /> {error}
        </p>
      )}
    </div>
  );
}
