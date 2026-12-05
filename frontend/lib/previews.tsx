"use client";

/**
 * Local previews for files uploaded in this browser session.
 *
 * The backend does not expose stored media, so the original document can
 * only be previewed for files this tab uploaded. Object URLs stay in memory
 * and are never sent anywhere.
 */
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";

export type FilePreview = { url: string; mime: string; name: string; size: number };

type PreviewApi = {
  register: (runId: string, file: File) => FilePreview;
  createPreview: (file: File) => FilePreview;
  get: (runId: string | null | undefined) => FilePreview | null;
};

const PreviewContext = createContext<PreviewApi | null>(null);

export function PreviewProvider({ children }: { children: ReactNode }) {
  const [byRun, setByRun] = useState<Record<string, FilePreview>>({});
  const urls = useRef<string[]>([]);

  useEffect(() => () => urls.current.forEach((url) => URL.revokeObjectURL(url)), []);

  const createPreview = useCallback((file: File): FilePreview => {
    const url = URL.createObjectURL(file);
    urls.current.push(url);
    return { url, mime: file.type || guessMime(file.name), name: file.name, size: file.size };
  }, []);

  const register = useCallback(
    (runId: string, file: File) => {
      const preview = createPreview(file);
      setByRun((current) => ({ ...current, [runId]: preview }));
      return preview;
    },
    [createPreview],
  );

  const get = useCallback((runId: string | null | undefined) => (runId ? byRun[runId] ?? null : null), [byRun]);

  const value = useMemo(() => ({ register, createPreview, get }), [register, createPreview, get]);
  return <PreviewContext.Provider value={value}>{children}</PreviewContext.Provider>;
}

export function usePreviews(): PreviewApi {
  const context = useContext(PreviewContext);
  if (!context) throw new Error("usePreviews must be used inside PreviewProvider");
  return context;
}

export function guessMime(name: string): string {
  const extension = name.toLowerCase().split(".").pop() ?? "";
  const map: Record<string, string> = {
    pdf: "application/pdf",
    png: "image/png",
    jpg: "image/jpeg",
    jpeg: "image/jpeg",
    csv: "text/csv",
    wav: "audio/wav",
    mp3: "audio/mpeg",
    m4a: "audio/mp4",
    ogg: "audio/ogg",
    opus: "audio/ogg",
  };
  return map[extension] ?? "application/octet-stream";
}
