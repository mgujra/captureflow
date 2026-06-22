"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { Detail, Opportunity, TimelineEntry, Artifact, SECTOR_LABEL } from "@/lib/types";
import { getOpportunity, API } from "@/lib/api";
import StatusBadge from "@/components/StatusBadge";
import ActionsPanel from "@/components/ActionsPanel";
import WorkflowTrail from "@/components/WorkflowTrail";

// Map the backend timeline rows ({agent,kind,message,ts}) onto the snapshot shape.
function mapTimeline(rows: { agent: string; kind: string; message: string; ts: string }[]): TimelineEntry[] {
  return rows.map((r) => ({ agent: r.agent, action: r.kind, outcome: r.message, at: r.ts }));
}
function mapArtifacts(rows: { kind: string; filename: string }[]): Artifact[] {
  return rows.map((r) => ({ kind: r.kind, url: `${API}/artifacts/${r.filename}` }));
}

export default function LiveDetail({
  id,
  initialOpp,
  initialDetail,
}: {
  id: string;
  initialOpp: Opportunity;
  initialDetail: Detail;
}) {
  const [status, setStatus] = useState(initialOpp.status);
  const [timeline, setTimeline] = useState<TimelineEntry[]>(initialDetail.timeline);
  const [artifacts, setArtifacts] = useState<Artifact[]>(initialDetail.artifacts);
  const [live, setLive] = useState(false);

  useEffect(() => {
    let active = true;
    async function poll() {
      const d = await getOpportunity(id);
      if (!active) return;
      if (d && d.opportunity) {
        setStatus(d.opportunity.status);
        if (Array.isArray(d.timeline) && d.timeline.length) setTimeline(mapTimeline(d.timeline));
        if (Array.isArray(d.artifacts)) setArtifacts(mapArtifacts(d.artifacts));
        setLive(true);
      } else {
        setLive(false); // backend unreachable -> keep snapshot detail
      }
    }
    poll();
    const iv = setInterval(poll, 4000);
    return () => { active = false; clearInterval(iv); };
  }, [id]);

  const m = initialDetail.meta;
  const factorEntries = Object.entries(initialDetail.factors || {});
  const pkg = initialDetail.package;

  return (
    <>
      <div className="breadcrumb">
        <Link href="/">Dashboard</Link> › {initialOpp.notice_id}
      </div>
      <div className="page-head">
        <div>
          <h1>{initialOpp.title}</h1>
          <p className="subtle">
            {m.agency} ({m.agency_abbr}) · Solicitation {m.solicitation_no}
          </p>
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <span className={`badge ${live ? "success" : "neutral"}`}>{live ? "● Live" : "Snapshot"}</span>
          <StatusBadge status={status} />
        </div>
      </div>

      <div className="card" style={{ marginBottom: 20 }}>
        <div className="card-body">
          <div className="meta-grid">
            <div><div className="k">Sector</div><div className="v">{SECTOR_LABEL[m.sector] || m.sector}</div></div>
            <div><div className="k">NAICS</div><div className="v">{m.naics}</div></div>
            <div><div className="k">Contract type</div><div className="v">{m.contract_type}</div></div>
            <div><div className="k">Set-aside</div><div className="v">{m.set_aside}</div></div>
            <div><div className="k">Posted</div><div className="v">{m.posted_date}</div></div>
            <div><div className="k">Response due</div><div className="v">{m.due_date}</div></div>
            <div><div className="k">Security baseline</div><div className="v">{m.security_baseline}</div></div>
            <div><div className="k">Pwin</div><div className="v">{Math.round(initialDetail.pwin * 100)}%</div></div>
            <div><div className="k">Recommendation</div><div className="v">{initialDetail.recommendation}</div></div>
          </div>
        </div>
      </div>

      <div className="card" style={{ marginBottom: 20 }}>
        <div className="card-head">
          <h2>Where this opportunity is</h2>
          <StatusBadge status={status} />
        </div>
        <div className="card-body">
          <WorkflowTrail variant="status" status={status} />
          <div className="trail-legend">
            <span><span className="dot done" />Complete</span>
            <span><span className="dot current" />In progress / action needed</span>
            <span><span className="dot pending" />Pending</span>
            <span><span className="dot you" />Human-in-the-loop</span>
          </div>
        </div>
      </div>

      <div className="grid-2">
        <div className="card">
          <div className="card-head"><h2>Agent activity</h2></div>
          <div className="card-body">
            <ul className="timeline">
              {timeline.map((t, i) => (
                <li key={i}>
                  <span className="marker" />
                  <div className="agent">{t.agent}</div>
                  <div className="meta">{t.action} — {t.outcome}</div>
                  <div className="when">{(t.at || "").replace("T", " ")}</div>
                </li>
              ))}
            </ul>
          </div>
        </div>

        <div style={{ display: "flex", flexDirection: "column", gap: 20 }}>
          <div className="card">
            <div className="card-head"><h2>Pwin factors</h2></div>
            <div className="card-body">
              <ul className="factors">
                {factorEntries.map(([k, v]) => (
                  <li key={k}><span>{k.replace(/_/g, " ")}</span><span className="fv">{v.toFixed(2)}</span></li>
                ))}
              </ul>
            </div>
          </div>

          <div className="card">
            <div className="card-head"><h2>Actions</h2></div>
            <div className="card-body">
              <ActionsPanel noticeId={initialOpp.notice_id} status={status} />
            </div>
          </div>

          <div className="card">
            <div className="card-head"><h2>Artifacts</h2></div>
            <div className="card-body">
              {artifacts.length === 0 && (
                <p className="subtle" style={{ margin: 0 }}>No artifacts yet — generated once the opportunity is pursued.</p>
              )}
              {artifacts.map((a) => (
                <div className="artifact" key={a.url}>
                  <span className="name">{a.kind}</span>
                  <a className="btn" href={a.url} download>Download</a>
                </div>
              ))}
            </div>
          </div>

          {pkg && (
            <div className="card">
              <div className="card-head"><h2>Package</h2></div>
              <div className="card-body">
                <p style={{ marginTop: 0 }}><StatusBadge status={status} /></p>
                <ul className="factors">
                  <li><span>Review verdict</span><span className="fv">{pkg.verdict}</span></li>
                  <li><span>Compliance coverage</span><span className="fv">{pkg.coverage_pct}%</span></li>
                  <li><span>Grounding</span><span className="fv">{pkg.grounding_pct}</span></li>
                  {pkg.total_evaluated_price != null && (
                    <li><span>Total evaluated price</span><span className="fv">${pkg.total_evaluated_price.toLocaleString()}</span></li>
                  )}
                  {pkg.price_competitiveness != null && (
                    <li><span>Price competitiveness</span><span className="fv">{pkg.price_competitiveness}</span></li>
                  )}
                </ul>
              </div>
            </div>
          )}
        </div>
      </div>
    </>
  );
}
