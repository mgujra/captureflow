"use client";

import { useEffect, useState } from "react";
import { Snapshot, Opportunity } from "@/lib/types";
import { getOpportunities, getTodos } from "@/lib/api";
import MetricCards from "@/components/MetricCards";
import OpportunityTable from "@/components/OpportunityTable";

function metricsFrom(opps: Opportunity[], todoCount: number): Snapshot["metrics"] {
  return {
    ingested: opps.length,
    needs_action: todoCount,
    in_pursuit: opps.filter((o) => ["Drafting", "Awaiting pricing"].includes(o.status)).length,
    submitted: opps.filter((o) => o.status === "Submitted").length,
  };
}

export default function LiveDashboard({ initial, children }: { initial: Snapshot; children?: React.ReactNode }) {
  const [opps, setOpps] = useState<Opportunity[]>(initial.opportunities);
  const [metrics, setMetrics] = useState<Snapshot["metrics"]>(initial.metrics);
  const [live, setLive] = useState(false);

  useEffect(() => {
    let active = true;
    async function poll() {
      const [o, t] = await Promise.all([getOpportunities(), getTodos()]);
      if (!active) return;
      if (Array.isArray(o) && o.length) {
        setOpps(o as Opportunity[]);
        setMetrics(metricsFrom(o as Opportunity[], Array.isArray(t) ? t.length : 0));
        setLive(true);
      } else {
        setLive(false); // backend not reachable -> keep snapshot
      }
    }
    poll();
    const id = setInterval(poll, 4000);
    return () => { active = false; clearInterval(id); };
  }, []);

  return (
    <>
      <div style={{ display: "flex", justifyContent: "flex-end", marginBottom: 8 }}>
        <span className={`badge ${live ? "success" : "neutral"}`}>
          {live ? "● Live — backend connected" : "Snapshot — start the backend for live updates"}
        </span>
      </div>
      <MetricCards metrics={metrics} />
      {children}
      <OpportunityTable opportunities={opps} />
    </>
  );
}
