"use client";

import { useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { Opportunity, SECTOR_LABEL } from "@/lib/types";
import StatusBadge from "@/components/StatusBadge";
import Hint from "@/components/Hint";

export default function OpportunityTable({ opportunities }: { opportunities: Opportunity[] }) {
  const [q, setQ] = useState("");
  const router = useRouter();

  const rows = useMemo(() => {
    const needle = q.trim().toLowerCase();
    if (!needle) return opportunities;
    return opportunities.filter(
      (o) =>
        o.title.toLowerCase().includes(needle) ||
        o.agency.toLowerCase().includes(needle) ||
        (SECTOR_LABEL[o.sector] || o.sector).toLowerCase().includes(needle) ||
        o.naics.includes(needle)
    );
  }, [q, opportunities]);

  return (
    <div className="card" data-tour="table">
      <div className="card-head">
        <h2 style={{ display: "flex", alignItems: "center", gap: 6 }}>
          Opportunities ({rows.length})
          <Hint text="Every opportunity the Scout has ingested. Click a row to see its agent activity and documents." />
        </h2>
        <div style={{ display: "flex", alignItems: "center", gap: 8 }} data-tour="search">
          <div className="search">
            <span aria-hidden style={{ color: "#71767a", marginRight: 6 }}>⌕</span>
            <input
              placeholder="Search title, agency, sector, NAICS…"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              aria-label="Search opportunities"
            />
          </div>
          <Hint text="Searches across the opportunity title, federal agency, sector, and NAICS code. It filters this list instantly — it does not start a new SAM.gov run." side="bottom" />
        </div>
      </div>
      <div className="table-scroll">
        <table className="opps">
          <thead>
            <tr>
              <th><Hint text="The solicitation title and its notice ID." side="bottom">Opportunity</Hint></th>
              <th><Hint text="The federal agency that issued the opportunity." side="bottom">Agency</Hint></th>
              <th><Hint text="Defense, National Security, or Civil — classified automatically by the Sector Router." side="bottom">Sector</Hint></th>
              <th><Hint text="Response deadline — your clock for the bid decision." side="bottom">Due</Hint></th>
              <th><Hint text="Probability of win: a sector-weighted 0–100% score the Qualifier computes (math done in code, not guessed)." side="bottom">Pwin</Hint></th>
              <th><Hint text="Where the opportunity is in the agent pipeline. Amber rows need a decision from you." side="bottom">Status</Hint></th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {rows.map((o) => (
              <tr
                key={o.notice_id}
                className={o.action_needed ? "action" : ""}
                onClick={() => router.push(`/opportunities/${o.notice_id}`)}
              >
                <td>
                  <div className="opp-title">{o.title}</div>
                  <div className="sector-tag">{o.notice_id}</div>
                </td>
                <td>{o.agency}</td>
                <td className="sector-tag">{SECTOR_LABEL[o.sector] || o.sector}</td>
                <td className="sector-tag">{o.due_date}</td>
                <td>
                  <div className="pwin">
                    <span className="track">
                      <span className="fill" style={{ width: `${Math.round(o.pwin * 100)}%` }} />
                    </span>
                    <span className="num">{Math.round(o.pwin * 100)}%</span>
                  </div>
                </td>
                <td>
                  <StatusBadge status={o.status} />
                </td>
                <td style={{ textAlign: "right", color: "#c2850c" }}>{o.action_needed ? "● action" : "›"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
