"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

export default function ZohoConnectedPage() {
  const [status, setStatus] = useState<"connected" | "error" | null>(null);

  useEffect(() => {
    const value = new URLSearchParams(window.location.search).get("status");
    setStatus(value === "error" ? "error" : "connected");
  }, []);

  return (
    <main
      style={{
        minHeight: "100vh",
        display: "grid",
        placeItems: "center",
        padding: "24px",
      }}
    >
      <section
        style={{
          maxWidth: 460,
          width: "100%",
          border: "1px solid var(--border, #d9dee7)",
          borderRadius: 16,
          padding: 28,
          textAlign: "center",
          background: "var(--surface, #fff)",
        }}
      >
        <h1 style={{ fontSize: 22, marginBottom: 10 }}>
          {status === "error" ? "Zoho Books connection failed" : "Zoho Books connected"}
        </h1>
        <p style={{ marginBottom: 18, lineHeight: 1.5 }}>
          {status === "error"
            ? "Return to WhatsApp, reply RESEND for a new link, or choose another booking option."
            : "Return to WhatsApp and reply DONE to finish setting up Zoho Books."}
        </p>
        <Link href="/settings#zoho" className="text-link small">
          Open Zoho Books settings
        </Link>
      </section>
    </main>
  );
}
