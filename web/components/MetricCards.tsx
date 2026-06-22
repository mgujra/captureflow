import Link from "next/link";
import { Snapshot } from "@/lib/types";
import Hint from "@/components/Hint";

export default function MetricCards({ metrics }: { metrics: Snapshot["metrics"] }) {
  const cards = [
    { label: "Ingested", value: metrics.ingested, alert: false,
      hint: "Total opportunities the Scout has pulled in and the Qualifier has triaged." },
    { label: "Needs your action", value: metrics.needs_action, alert: metrics.needs_action > 0,
      hint: "Opportunities waiting on a human decision from you — a bid/no-bid or a pricing approval. Click to open your to-do queue." },
    { label: "In pursuit", value: metrics.in_pursuit, alert: false,
      hint: "Opportunities the agents are actively drafting, pricing, or reviewing." },
    { label: "Submitted", value: metrics.submitted, alert: false,
      hint: "Opportunities whose proposal package is complete and ready to deliver." },
  ];
  return (
    <div className="metric-grid">
      {cards.map((c) => {
        const inner = (
          <>
            <div className="label" style={{ display: "flex", alignItems: "center", gap: 5 }}>
              {c.label}
              <Hint text={c.hint} />
            </div>
            <div className="value">{c.value}</div>
            {c.label === "Needs your action" && <div className="metric-cta">View to-dos →</div>}
          </>
        );
        if (c.label === "Needs your action") {
          return (
            <Link key={c.label} href="/todos" data-tour="action"
                  className={`metric-card clickable${c.alert ? " alert" : ""}`}>
              {inner}
            </Link>
          );
        }
        return <div key={c.label} className="metric-card">{inner}</div>;
      })}
    </div>
  );
}
