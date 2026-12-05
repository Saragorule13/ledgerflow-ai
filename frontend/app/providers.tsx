"use client";

import type { ReactNode } from "react";
import { AppShell } from "../components/shell/AppShell";
import { ToastProvider } from "../components/ui/Toast";
import { UploadProvider } from "../components/upload/UploadModal";
import { ChatProvider } from "../lib/chat";
import { DataProvider } from "../lib/data";
import { PreviewProvider } from "../lib/previews";

/**
 * Client providers mounted once in the root layout, so data, the chat
 * session, and previews persist while the user moves between pages.
 */
export function Providers({ children }: { children: ReactNode }) {
  return (
    <ToastProvider>
      <DataProvider>
        <PreviewProvider>
          <ChatProvider>
            <UploadProvider>
              <AppShell>{children}</AppShell>
            </UploadProvider>
          </ChatProvider>
        </PreviewProvider>
      </DataProvider>
    </ToastProvider>
  );
}
