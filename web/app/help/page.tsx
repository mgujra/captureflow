import AgentIcon from "@/components/AgentIcon";
import WorkflowTrail from "@/components/WorkflowTrail";
import StatusBadge from "@/components/StatusBadge";
import { AGENTS, CROSS_GUARDRAILS, STATUSES } from "@/lib/agents";

export const metadata = { title: "How CaptureFlow works" };

export default function HelpPage() {
  return (
    <>
      <div className="page-head">
        <div>
          <h1>How CaptureFlow works</h1>
          <p className="subtle">
            Meet the agents, see what each is responsible for, and the guardrails that keep them trustworthy.
          </p>
        </div>
      </div>

      <div className="card" style={{ marginBottom: 24 }}>
        <div className="card-head">
          <h2>The agent pipeline</h2>
          <span className="subtle">dashed = human-in-the-loop · hover an icon for its role</span>
        </div>
        <div className="card-body"><WorkflowTrail variant="legend" /></div>
      </div>

      <h2 className="help-h2">The agents</h2>
      <div className="agent-list">
        {AGENTS.map((a) => (
          <div className={`card help-card${a.human ? " human" : ""}`} key={a.key}>
            <div className="card-body">
              <div className="agent-head">
                <span className={`agent-ic${a.human ? " human" : ""}`}><AgentIcon name={a.key} size={22} /></span>
                <div>
                  <div className="agent-name">{a.name}</div>
                  <div className="agent-phase">{a.phase}{a.human ? " · you" : ""}</div>
                </div>
              </div>
              <p className="agent-role">{a.role}</p>
              <div className="resp-cols">
                <div>
                  <div className="rc-h">Responsibilities</div>
                  <ul>{a.responsibilities.map((r, i) => <li key={i}>{r}</li>)}</ul>
                </div>
                <div>
                  <div className="rc-h">Guardrails</div>
                  <ul>{a.guardrails.map((r, i) => <li key={i}>{r}</li>)}</ul>
                </div>
              </div>
            </div>
          </div>
        ))}
      </div>

      <h2 className="help-h2">Opportunity statuses</h2>
      <div className="card" style={{ marginBottom: 8 }}>
        <div className="card-body">
          <p className="subtle" style={{ marginTop: 0 }}>
            An opportunity’s status reflects the last agent (or human) action. Here’s what each means:
          </p>
          <table className="help-table">
            <thead>
              <tr><th>Status</th><th>What it means</th><th>Set by</th></tr>
            </thead>
            <tbody>
              {STATUSES.map((s) => (
                <tr key={s.status}>
                  <td><StatusBadge status={s.status} /></td>
                  <td>{s.meaning}</td>
                  <td className="subtle">{s.by}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <h2 className="help-h2">Guardrails that build trust</h2>
      <div className="guard-grid">
        {CROSS_GUARDRAILS.map((g, i) => (
          <div className="guard-card" key={i}>
            <div className="guard-t">{g.title}</div>
            <p>{g.body}</p>
          </div>
        ))}
      </div>

      <h2 className="help-h2">What the system searches</h2>
      <div className="card">
        <div className="card-body section-prose">
          <p>
            When agents need evidence, they search a knowledge base using <b>hybrid retrieval</b> —
            semantic search (by meaning) combined with keyword search (exact terms like clause numbers
            and NAICS codes), then re-ranked for relevance. Four collections:
          </p>
          <ul className="plain-list">
            <li><b>Past proposals</b> — winning proposals, for proven structure, win themes, and voice.</li>
            <li><b>Past performance</b> — track record the proposal can cite as evidence.</li>
            <li><b>Market tech</b> — legacy → modern technology mappings the Solution Architect uses.</li>
            <li><b>Boilerplate</b> — reusable corporate and qualifications content.</li>
          </ul>
        </div>
      </div>
    </>
  );
}
