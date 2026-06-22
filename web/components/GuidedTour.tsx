"use client";

import { useCallback, useEffect, useLayoutEffect, useState } from "react";

type Step = { sel: string; title: string; body: string };

const STEPS: Step[] = [
  { sel: '[data-tour="hero"]', title: "Welcome to CaptureFlow",
    body: "AI agents take a federal opportunity from intake all the way to a drafted proposal — in minutes. Here’s a 60-second tour." },
  { sel: '[data-tour="workflow"]', title: "The agent pipeline",
    body: "Each opportunity flows through these agents. The two dashed icons are the points where you make a decision." },
  { sel: '[data-tour="newrun"]', title: "Synchronize opportunities",
    body: "Synchronize here — the Scout pulls RFP documents from Google Drive and the agents triage them automatically. (SAM.gov is a future source.)" },
  { sel: '[data-tour="action"]', title: "What needs you",
    body: "When agents finish triage or pricing, anything awaiting your decision is counted here." },
  { sel: '[data-tour="search"]', title: "Find opportunities",
    body: "Filter instantly by title, agency, sector, or NAICS. This filters the loaded list — it doesn’t start a new run." },
  { sel: '[data-tour="table"]', title: "Your pipeline",
    body: "Every opportunity with its Pwin and status. Click a row to watch the agents work and download the proposal + price volume." },
  { sel: '[data-tour="help"]', title: "Learn more anytime",
    body: "Open “How it works” for each agent’s role, the statuses, and the guardrails. You’re all set!" },
];

const KEY = "captureflow_tour_v1";

export default function GuidedTour() {
  const [active, setActive] = useState(false);
  const [i, setI] = useState(0);
  const [rect, setRect] = useState<{ top: number; left: number; width: number; height: number } | null>(null);

  const measure = useCallback(() => {
    const el = document.querySelector(STEPS[i]?.sel) as HTMLElement | null;
    if (!el) { setRect(null); return; }
    el.scrollIntoView({ block: "center", behavior: "smooth" });
    const r = el.getBoundingClientRect();
    setRect({ top: r.top, left: r.left, width: r.width, height: r.height });
  }, [i]);

  useEffect(() => {
    try { if (!localStorage.getItem(KEY)) { const t = setTimeout(() => setActive(true), 700); return () => clearTimeout(t); } } catch {}
  }, []);

  useLayoutEffect(() => {
    if (!active) return;
    const t = setTimeout(measure, 250);   // allow smooth-scroll to settle
    return () => clearTimeout(t);
  }, [active, i, measure]);

  useEffect(() => {
    if (!active) return;
    const h = () => measure();
    window.addEventListener("resize", h);
    window.addEventListener("scroll", h, true);
    return () => { window.removeEventListener("resize", h); window.removeEventListener("scroll", h, true); };
  }, [active, measure]);

  function close() { try { localStorage.setItem(KEY, "1"); } catch {} setActive(false); setI(0); }
  function next() { if (i < STEPS.length - 1) setI(i + 1); else close(); }
  function back() { if (i > 0) setI(i - 1); }

  const step = STEPS[i];
  let pop: React.CSSProperties = { top: "38%", left: "50%", transform: "translateX(-50%)" };
  if (rect) {
    const below = rect.top + rect.height + 14;
    const enoughBelow = window.innerHeight - below > 190;
    const top = enoughBelow ? below : Math.max(14, rect.top - 200);
    const left = Math.min(Math.max(14, rect.left), window.innerWidth - 336);
    pop = { top, left };
  }

  return (
    <>
      <button className="tour-launch" onClick={() => { setI(0); setActive(true); }}>
        <span aria-hidden style={{ marginRight: 6 }}>◎</span>Take a tour
      </button>
      {active && (
        <>
          <div className="tour-backdrop" onClick={close} />
          {rect && (
            <div className="tour-ring" style={{ top: rect.top - 6, left: rect.left - 6, width: rect.width + 12, height: rect.height + 12 }} />
          )}
          <div className="tour-pop" style={pop}>
            <div className="tour-step">Step {i + 1} of {STEPS.length}</div>
            <div className="tour-title">{step.title}</div>
            <p className="tour-body">{step.body}</p>
            <div className="tour-actions">
              <button className="tour-skip" onClick={close}>Skip</button>
              <div>
                {i > 0 && <button className="btn" style={{ marginRight: 8 }} onClick={back}>Back</button>}
                <button className="btn btn--primary" onClick={next}>{i < STEPS.length - 1 ? "Next" : "Done"}</button>
              </div>
            </div>
          </div>
        </>
      )}
    </>
  );
}
