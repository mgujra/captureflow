import { getSnapshot } from "@/lib/data";
import LiveDashboard from "@/components/LiveDashboard";
import SyncPanel from "@/components/SyncPanel";
import WorkflowTrail from "@/components/WorkflowTrail";
import GuidedTour from "@/components/GuidedTour";

export default function DashboardPage() {
  const snap = getSnapshot();
  return (
    <>
      <section className="hero" data-tour="hero">
        <div className="hero-h">AI agents do the capture work — <span className="accent">in minutes, not weeks.</span></div>
        <p className="hero-sub">
          CaptureFlow’s agents scout, qualify, draft, price, and compliance-check every solicitation
          end-to-end. You step in for just two decisions — the agents handle the rest.
        </p>
        <div className="hero-stats">
          <span><b>Weeks → minutes</b>time to first proposal</span>
          <span><b>9</b>specialized AI agents</span>
          <span><b>2</b>human decisions</span>
        </div>
      </section>

      <div className="page-head">
        <div>
          <h1>Opportunity dashboard</h1>
          <p className="subtle">
            Pipeline view across ingested federal opportunities · snapshot {snap.generated.replace("T", " ")}
          </p>
        </div>
        <div className="toolbar">
          <GuidedTour />
          <SyncPanel />
        </div>
      </div>

      <LiveDashboard initial={snap}>
        <div className="card" style={{ marginBottom: 24 }} data-tour="workflow">
          <div className="card-head">
            <h2>How an opportunity flows through CaptureFlow</h2>
            <span className="subtle">dashed = human-in-the-loop</span>
          </div>
          <div className="card-body">
            <WorkflowTrail variant="legend" />
          </div>
        </div>
      </LiveDashboard>
    </>
  );
}
