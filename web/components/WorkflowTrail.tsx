// Icon-based agent workflow "breadcrumb".
//   variant="legend"  -> generic pipeline (dashboard), human gates highlighted
//   variant="status"  -> per-opportunity tracker (detail), done/current/pending + human gates
// Pure presentational component (no client hooks needed).
import AgentIcon from "@/components/AgentIcon";
import { AGENT_ROLE } from "@/lib/agents";

type StepKey =
  | "scout" | "router" | "qualifier" | "bid"
  | "analyst" | "architect" | "writer" | "reviewer" | "pricing" | "final" | "email";

type Step = { key: StepKey; label: string; human?: boolean };

const STEPS: Step[] = [
  { key: "scout", label: "Scout" },
  { key: "router", label: "Sector" },
  { key: "qualifier", label: "Qualify" },
  { key: "bid", label: "Bid / no-bid", human: true },
  { key: "analyst", label: "Analyst" },
  { key: "architect", label: "Architect" },
  { key: "writer", label: "Writer" },
  { key: "reviewer", label: "Reviewer" },
  { key: "pricing", label: "Pricing" },
  { key: "final", label: "Final review", human: true },
  { key: "email", label: "Deliver" },
];

const INTAKE: StepKey[] = ["scout", "router", "qualifier"];

type State = "done" | "current" | "pending" | "stopped" | "idle";

function statesFor(status: string): Record<string, State> {
  const s: Record<string, State> = {};
  STEPS.forEach((st) => (s[st.key] = "pending"));
  const n = (status || "").toLowerCase();
  INTAKE.forEach((k) => (s[k] = "done"));

  if (n === "no-bid") { s.bid = "stopped"; return s; }
  if (["new", "triaged", "awaiting bid"].includes(n)) { s.bid = "current"; return s; }

  s.bid = "done"; // bid approved -> in pursuit or beyond
  if (["drafting", "in pursuit"].includes(n)) {
    s.analyst = "done"; s.architect = "done"; s.writer = "current"; return s;
  }
  if (n === "awaiting pricing") {
    ["analyst", "architect", "writer", "reviewer", "pricing"].forEach((k) => (s[k] = "done"));
    s.final = "current"; return s;
  }
  if (n === "submitted") {
    ["analyst", "architect", "writer", "reviewer", "pricing", "final", "email"].forEach((k) => (s[k] = "done"));
    return s;
  }
  s.bid = "current"; return s; // fallback
}

export default function WorkflowTrail({ variant, status }: { variant: "legend" | "status"; status?: string }) {
  const states = variant === "status" ? statesFor(status || "") : null;

  return (
    <div className="trail">
      {STEPS.map((st, i) => {
        const state: State = states ? states[st.key] : "idle";
        const cls = ["ticon", state, st.human ? "human" : ""].join(" ");
        const prev = i > 0 ? STEPS[i - 1] : null;
        const connDone = states && prev && states[prev.key] === "done";
        const badge = state === "done" ? "✓" : state === "current" ? "•" : state === "stopped" ? "✕" : "";
        return (
          <div className="trail-row" key={st.key}>
            {i > 0 && <span className={`tconn${connDone ? " done" : ""}`} />}
            <div className="tstep">
              <div className="ticon-wrap">
                <div className={cls} title={AGENT_ROLE[st.key] || st.label}><AgentIcon name={st.key} /></div>
                {badge && <span className={`tbadge b-${state}`}>{badge}</span>}
              </div>
              <div className="tlabel">{st.label}</div>
              {st.human && <div className="tyou">human</div>}
            </div>
          </div>
        );
      })}
    </div>
  );
}
