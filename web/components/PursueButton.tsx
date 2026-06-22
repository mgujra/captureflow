"use client";

import { useState } from "react";
import { pursue } from "@/lib/api";
import RunConsole from "@/components/RunConsole";

export default function PursueButton({
  noticeId, label = "▶ Pursue — run the agents",
}: { noticeId: string; label?: string }) {
  const [runId, setRunId] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function go() {
    setBusy(true);
    try {
      const r = await pursue(noticeId);
      setRunId(r.run_id);
    } catch {
      alert("Could not reach the backend. Start it: uvicorn app:app (see server/).");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <button className="btn btn--primary" onClick={go} disabled={busy || !!runId}>
        {busy ? "Starting…" : label}
      </button>
      {!runId && (
        <p className="subtle" style={{ margin: "8px 0 0", fontSize: 13 }}>
          Approving triggers the downstream agents — Analyst → Solution Architect → Writer ⇄
          Reviewer → Pricing — streamed live below.
        </p>
      )}
      {runId && (
        <>
          <p className="subtle" style={{ margin: "12px 0 6px" }}>
            Live agent activity (refresh the page when complete to see artifacts + status):
          </p>
          <RunConsole runId={runId} />
        </>
      )}
    </div>
  );
}
