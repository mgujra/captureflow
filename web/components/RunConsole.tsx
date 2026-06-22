"use client";

import { useEffect, useRef, useState } from "react";
import { streamUrl } from "@/lib/api";

type Ev = { agent?: string; kind?: string; message?: string; ts?: string };

export default function RunConsole({ runId, onClose }: { runId: string; onClose?: () => void }) {
  const [events, setEvents] = useState<Ev[]>([]);
  const [done, setDone] = useState(false);
  const [minimized, setMinimized] = useState(false);
  const [maximized, setMaximized] = useState(false);
  const boxRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const es = new EventSource(streamUrl(runId));
    es.onmessage = (e) => {
      try {
        const ev = JSON.parse(e.data) as Ev;
        setEvents((prev) => [...prev, ev]);
        if (ev.kind === "done") { setDone(true); es.close(); }
      } catch { /* ignore keepalives */ }
    };
    es.onerror = () => { es.close(); setDone(true); };
    return () => es.close();
  }, [runId]);

  useEffect(() => {
    if (boxRef.current && !minimized) boxRef.current.scrollTop = boxRef.current.scrollHeight;
  }, [events, minimized]);

  return (
    <>
      {maximized && <div className="console-backdrop" onClick={() => setMaximized(false)} />}
      <div className={`console-wrap${maximized ? " is-max" : ""}`}>
        <div className="console-bar">
          <span className="console-title">
            <span className={`console-status ${done ? "ok" : "live"}`} />
            {done ? "Agent run complete" : "Live agent activity"}
          </span>
          <span className="console-btns">
            <button title={minimized ? "Expand" : "Minimize"} onClick={() => setMinimized((m) => !m)}>
              {minimized ? "▢" : "—"}
            </button>
            <button title={maximized ? "Restore" : "Maximize"} onClick={() => setMaximized((m) => !m)}>
              {maximized ? "❐" : "⤢"}
            </button>
            {onClose && <button title="Close" onClick={onClose}>✕</button>}
          </span>
        </div>
        {!minimized && (
          <div className="console" ref={boxRef} aria-live="polite">
            {events.map((e, i) => (
              <div className="cline" key={i}>
                <span className={`ckind k-${e.kind}`}>{e.kind}</span>
                <span className="cagent">{e.agent}</span>
                <span className="cmsg">{e.message}</span>
              </div>
            ))}
            {!done && <div className="cline running">▌ running…</div>}
            {done && <div className="cline cdone">✓ complete — the status and artifacts update automatically.</div>}
          </div>
        )}
      </div>
    </>
  );
}
