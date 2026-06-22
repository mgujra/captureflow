"use client";

import { useState } from "react";
import { startRun } from "@/lib/api";
import RunConsole from "@/components/RunConsole";

export default function KickoffButton() {
  const [open, setOpen] = useState(false);
  const [naics, setNaics] = useState("541512");
  const [keyword, setKeyword] = useState("");
  const [runId, setRunId] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function run() {
    setBusy(true);
    try {
      const params = {
        naics: naics.split(",").map((s) => s.trim()).filter(Boolean),
        keyword: keyword || undefined,
      };
      const r = await startRun(params);
      setRunId(r.run_id);
    } catch {
      alert("Could not reach the backend. Start it first: cd server && uvicorn app:app");
    } finally {
      setBusy(false);
    }
  }

  function close() {
    setOpen(false);
    setRunId(null);
  }

  return (
    <>
      <button className="btn btn--primary" onClick={() => setOpen(true)} data-tour="newrun">▶ New run</button>
      {open && (
        <div
          role="dialog"
          aria-modal="true"
          style={{ position: "fixed", inset: 0, background: "rgba(0,0,0,0.45)", display: "flex",
            alignItems: "center", justifyContent: "center", zIndex: 50 }}
          onClick={close}
        >
          <div className="card" style={{ width: 560, maxWidth: "92vw" }} onClick={(e) => e.stopPropagation()}>
            <div className="card-head"><h2>Kick off the supervisor (intake → triage)</h2></div>
            <div className="card-body">
              {!runId ? (
                <>
                  <label style={{ display: "block", fontSize: 13, color: "#565c65" }}>NAICS code(s), comma-separated</label>
                  <input value={naics} onChange={(e) => setNaics(e.target.value)}
                    style={{ width: "100%", padding: 8, margin: "4px 0 12px", border: "1px solid #a9aeb1", borderRadius: 4 }} />
                  <label style={{ display: "block", fontSize: 13, color: "#565c65" }}>Keyword (optional)</label>
                  <input value={keyword} onChange={(e) => setKeyword(e.target.value)} placeholder="e.g. zero trust"
                    style={{ width: "100%", padding: 8, margin: "4px 0 16px", border: "1px solid #a9aeb1", borderRadius: 4 }} />
                </>
              ) : (
                <>
                  <p className="subtle" style={{ marginTop: 0 }}>
                    Watch the agents hand off control. Refresh the dashboard when complete to see the triaged opportunities.
                  </p>
                  <RunConsole runId={runId} />
                </>
              )}
              <div style={{ display: "flex", gap: 8, justifyContent: "flex-end", marginTop: 16 }}>
                <button className="btn" onClick={close}>Close</button>
                {!runId && <button className="btn btn--primary" onClick={run} disabled={busy}>{busy ? "Starting…" : "Run now"}</button>}
              </div>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
