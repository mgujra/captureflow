"use client";

import { useState } from "react";
import { pursue, revise, withdraw, finalize } from "@/lib/api";
import RunConsole from "@/components/RunConsole";
import EmailButton from "@/components/EmailButton";

type Stage = "bid" | "pricing" | "submitted" | "nobid" | "other";

function stageFor(status: string): Stage {
  if (["Awaiting bid", "New", "Triaged"].includes(status)) return "bid";
  if (status === "Awaiting pricing") return "pricing";
  if (status === "Submitted") return "submitted";
  if (status === "No-bid") return "nobid";
  return "other";
}

export default function ActionsPanel({ noticeId, status }: { noticeId: string; status: string }) {
  const stage = stageFor(status);
  const [runId, setRunId] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [fbMode, setFbMode] = useState<null | "withdraw" | "revise">(null);
  const [feedback, setFeedback] = useState("");
  const [msg, setMsg] = useState<string | null>(null);

  function fail() { alert("Could not reach the backend. Start it: cd server && python -m uvicorn app:app"); }

  async function doPursue() {
    setBusy(true);
    try { setRunId((await pursue(noticeId)).run_id); } catch { fail(); } finally { setBusy(false); }
  }
  async function doRevise() {
    if (!feedback.trim()) return;
    setBusy(true);
    try { setRunId((await revise(noticeId, feedback)).run_id); setFbMode(null); } catch { fail(); } finally { setBusy(false); }
  }
  async function doWithdraw() {
    setBusy(true);
    try { await withdraw(noticeId, feedback); setMsg("Withdrawn (no-bid). Your feedback was captured for the Qualifier; the status updates automatically."); setFbMode(null); }
    catch { fail(); } finally { setBusy(false); }
  }
  async function doFinalize() {
    setBusy(true);
    try { await finalize(noticeId); setMsg("Finalized — proposal & price approved. The status updates automatically; deliver below."); }
    catch { fail(); } finally { setBusy(false); }
  }

  if (runId) {
    return (
      <div>
        <p className="subtle" style={{ margin: "0 0 6px" }}>
          The agents are working. Status, factors, and artifacts on this page update automatically — no refresh needed.
        </p>
        <RunConsole runId={runId} onClose={() => setRunId(null)} />
      </div>
    );
  }

  const feedbackBox = (onSubmit: () => void, label: string, placeholder: string) => (
    <div style={{ marginTop: 8 }}>
      <textarea value={feedback} onChange={(e) => setFeedback(e.target.value)} placeholder={placeholder}
        rows={3} style={{ width: "100%", padding: 8, border: "1px solid #a9aeb1", borderRadius: 4, font: "inherit" }} />
      <div style={{ display: "flex", gap: 8, justifyContent: "flex-end", marginTop: 6 }}>
        <button className="btn" onClick={() => { setFbMode(null); setFeedback(""); }}>Cancel</button>
        <button className="btn btn--primary" onClick={onSubmit} disabled={busy}>{label}</button>
      </div>
    </div>
  );

  return (
    <div>
      {msg && <p className="subtle" style={{ marginTop: 0 }}>{msg}</p>}

      {stage === "bid" && (
        <>
          <p style={{ marginTop: 0, fontSize: 13 }}>
            {status === "Awaiting bid"
              ? "✓ Recommended to bid — the Qualifier’s Pwin cleared your threshold, so this is awaiting your go/no-go decision."
              : status === "Triaged"
              ? "Triaged — scored and ranked, but below the bid-recommendation threshold. Not flagged for action; you can still pursue (override) or pass."
              : "Newly ingested and triaged — not yet a recommended bid. You can pursue early or pass."}
          </p>
          <button className="btn btn--primary" onClick={doPursue} disabled={busy}>{busy ? "Starting…" : "Pursue"}</button>
          <button className="btn" style={{ marginLeft: 8 }} onClick={() => setFbMode(fbMode === "withdraw" ? null : "withdraw")}>Withdraw</button>
          <p className="subtle" style={{ margin: "8px 0 0", fontSize: 13 }}>
            Pursue runs the proposal agents (Analyst → Architect → Writer → Reviewer → Pricing). Withdraw records your reason for the Qualifier.
          </p>
          {fbMode === "withdraw" && feedbackBox(doWithdraw, "Withdraw (no-bid)", "Why are you passing? (captured for the Qualifier, e.g. “incumbent too entrenched”)")}
        </>
      )}

      {stage === "pricing" && (
        <>
          <button className="btn btn--primary" onClick={doFinalize} disabled={busy}>{busy ? "…" : "Finalize"}</button>
          <button className="btn" style={{ marginLeft: 8 }} onClick={() => setFbMode(fbMode === "revise" ? null : "revise")}>Revise</button>
          <p className="subtle" style={{ margin: "8px 0 0", fontSize: 13 }}>
            Finalize approves the proposal & price. Revise sends your notes back to the Writer, which re-drafts and re-prices.
          </p>
          {fbMode === "revise" && feedbackBox(doRevise, "Revise with these notes", "What should change? (the Writer will incorporate this, e.g. “strengthen the data-quality story”)")}
        </>
      )}

      {stage === "submitted" && (
        <>
          <p className="subtle" style={{ marginTop: 0 }}>Package finalized — ready to deliver.</p>
          <div className="k" style={{ marginBottom: 6 }}>Email the proposal documents</div>
          <EmailButton noticeId={noticeId} />
        </>
      )}

      {stage === "nobid" && <p className="subtle" style={{ marginTop: 0 }}>Withdrawn — your feedback was captured for the Qualifier.</p>}
      {stage === "other" && <p className="subtle" style={{ marginTop: 0 }}>No action available at this stage.</p>}
    </div>
  );
}
