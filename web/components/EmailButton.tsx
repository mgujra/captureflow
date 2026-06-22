"use client";

import { useState } from "react";
import { sendEmail } from "@/lib/api";

export default function EmailButton({ noticeId }: { noticeId: string }) {
  const [address, setAddress] = useState("");
  const [result, setResult] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function go() {
    if (!address) return;
    setBusy(true);
    setResult(null);
    try {
      const r = await sendEmail(noticeId, address);
      setResult(`Sent via ${r.transport} to ${r.to} — ${(r.attachments || []).join(", ")}`);
    } catch (e: any) {
      setResult(`Error: ${e.message}`);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <div style={{ display: "flex", gap: 8 }}>
        <input
          type="email"
          placeholder="recipient@example.com"
          value={address}
          onChange={(e) => setAddress(e.target.value)}
          style={{ flex: 1, padding: 8, border: "1px solid #a9aeb1", borderRadius: 4 }}
        />
        <button className="btn" onClick={go} disabled={busy || !address}>
          ✉ Email documents
        </button>
      </div>
      {result && <p className="subtle" style={{ margin: "10px 0 0" }}>{result}</p>}
    </div>
  );
}
