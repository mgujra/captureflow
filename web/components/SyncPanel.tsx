"use client";

import { useState } from "react";
import { syncDrive } from "@/lib/api";
import RunConsole from "@/components/RunConsole";

export default function SyncPanel() {
  const [open, setOpen] = useState(false);
  const [runId, setRunId] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function go() {
    setBusy(true);
    try {
      setRunId((await syncDrive()).run_id);
    } catch {
      alert("Could not reach the backend. Start it: cd server && python -m uvicorn app:app");
    } finally {
      setBusy(false);
    }
  }
  function close() { setOpen(false); setRunId(null); }

  const srcRow = (active: boolean, name: string, detail: string, badge: string) => (
    <div style={{
      display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12,
      padding: "12px 14px", border: "1px solid var(--color-border-tertiary, #dfe1e2)",
      borderRadius: 8, marginBottom: 10, opacity: active ? 1 : 0.55,
      background: active ? "var(--info-bg, #e7f6f8)" : "#fafbfc",
    }}>
      <div>
        <div style={{ fontWeight: 600 }}>{name}</div>
        <div className="subtle" style={{ fontSize: 13 }}>{detail}</div>
      </div>
      <span className={`badge ${active ? "info" : "neutral"}`}>{badge}</span>
    </div>
  );

  return (
    <>
      <button className="btn btn--primary" data-tour="newrun" onClick={() => setOpen(true)}>⟳ Synchronize</button>
      {open && (
        <div role="dialog" aria-modal="true"
          style={{ position: "fixed", inset: 0, background: "rgba(0,0,0,0.45)", display: "flex",
            alignItems: "center", justifyContent: "center", zIndex: 50 }}
          onClick={close}>
          <div className="card" style={{ width: 560, maxWidth: "92vw" }} onClick={(e) => e.stopPropagation()}>
            <div className="card-head"><h2>Synchronize opportunities</h2></div>
            <div className="card-body">
              {!runId ? (
                <>
                  <p className="subtle" style={{ marginTop: 0 }}>Choose a source to pull opportunities from.</p>
                  {srcRow(false, "SAM.gov API", "Federal opportunity feed — requires an API key", "Coming soon")}
                  {srcRow(true, "Google Drive", "Folder “CaptureFlow RFPs” — RFP documents", "Connected")}
                  <p className="subtle" style={{ fontSize: 13 }}>
                    Synchronize reads the RFP documents from Google Drive, then the Scout → Sector Router →
                    Qualifier triage them. Run it again anytime you add more RFPs to the folder.
                  </p>
                </>
              ) : (
                <>
                  <p className="subtle" style={{ marginTop: 0 }}>
                    Pulling from Google Drive and triaging — refresh the dashboard when complete.
                  </p>
                  <RunConsole runId={runId} />
                </>
              )}
              <div style={{ display: "flex", gap: 8, justifyContent: "flex-end", marginTop: 16 }}>
                <button className="btn" onClick={close}>Close</button>
                {!runId && <button className="btn btn--primary" onClick={go} disabled={busy}>
                  {busy ? "Starting…" : "⟳ Synchronize from Google Drive"}</button>}
              </div>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
