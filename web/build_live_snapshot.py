#!/usr/bin/env python3
"""
Build web/data/snapshot.json from the INGESTED REAL RFPs (data/live/opportunities.json),
so the dashboard shows the real opportunities. Source is Google Drive (ingested), not SAM.gov.

Runs Sector Router + Qualifier on all RFPs, assigns status from the recommendation, and pursues
the top 2 bid-recommended ones (template mode) to produce real agent timelines + artifacts.
"""
from __future__ import annotations
import sys, json, shutil
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
for p in ["agents", "data_gen", "graph", "pipeline"]:
    sys.path.insert(0, str(ROOT / p))
from graph import sector_router, qualifier, build_pursuit_graph, SECTOR_PROFILES
from enrich import enrich
import export_docx

ARTIFACTS = WEB / "public" / "artifacts"
DATA_OUT = WEB / "data"
BASE_TS = datetime(2026, 6, 21, 9, 0, 0)


def _ts(i):
    return (BASE_TS + timedelta(minutes=7 * i)).isoformat(timespec="minutes")


def main():
    opps = json.loads((ROOT / "data" / "live" / "opportunities.json").read_text())
    for o in opps:
        enrich(o)
    s = {"opportunities": opps}
    s.update(sector_router(s))
    s.update(qualifier(s))
    ranked = s["ranked"]
    by_id = {o["notice_id"]: o for o in opps}

    bids = [r["notice_id"] for r in ranked if r["recommendation"] == "bid"]
    pursued = bids[:2]

    status_plan = {}
    for r in ranked:
        nid, rec = r["notice_id"], r["recommendation"]
        if rec == "no_bid_ineligible":
            status_plan[nid] = "No-bid"
        elif rec == "bid":
            if pursued and nid == pursued[0]:
                status_plan[nid] = "Submitted"
            elif len(pursued) > 1 and nid == pursued[1]:
                status_plan[nid] = "Awaiting pricing"
            else:
                status_plan[nid] = "Awaiting bid"
        else:
            status_plan[nid] = "Triaged"

    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    DATA_OUT.mkdir(parents=True, exist_ok=True)
    pursuit = build_pursuit_graph()

    def base_timeline(n):
        return [
            {"agent": "Scout", "action": "ingested from Google Drive", "outcome": f"{n} RFP documents", "at": _ts(0)},
            {"agent": "Sector Router", "action": "classify sector + load profile", "outcome": "tagged", "at": _ts(1)},
            {"agent": "Qualifier", "action": "sector-weighted Pwin", "outcome": "scored + ranked", "at": _ts(2)},
        ]

    details = {}
    for r in ranked:
        nid = r["notice_id"]
        rfp = by_id[nid]
        d = {
            "meta": {"agency": rfp["agency"], "agency_abbr": rfp.get("agency_abbr", ""), "sector": r["sector"],
                     "naics": rfp.get("naics", ""), "set_aside": rfp.get("set_aside", ""),
                     "contract_type": rfp.get("contract_type", "TBD"), "solicitation_no": nid,
                     "posted_date": rfp.get("posted_date", ""), "due_date": rfp.get("due_date", ""),
                     "security_baseline": SECTOR_PROFILES[r["sector"]]["security_baseline"]},
            "pwin": r["pwin"], "recommendation": r["recommendation"], "factors": r["factors"],
            "background": rfp.get("background", ""), "timeline": base_timeline(len(ranked)),
            "artifacts": [], "package": None, "source_url": rfp.get("source_url", ""),
        }
        if nid in pursued:
            st = pursuit.invoke({"notice_id": nid, "rfp": rfp, "revision_count": 0, "max_revisions": 2},
                                {"configurable": {"thread_id": f"snap-{nid}"}})
            pm = st["price_model"]
            docx_path = export_docx.build(nid, st["draft"], rfp, pm)
            arts = []
            for src in (docx_path, pm.get("workbook_path")):
                if src and Path(src).exists():
                    dst = ARTIFACTS / Path(src).name
                    shutil.copy(src, dst)
                    kind = "Proposal (Word)" if dst.suffix == ".docx" else "Price volume (Excel)"
                    arts.append({"kind": kind, "url": f"/artifacts/{dst.name}"})
            d["artifacts"] = arts
            for i, a in enumerate(st["actions"], start=3):
                d["timeline"].append({"agent": a["agent"], "action": a["action"], "outcome": a["outcome"], "at": _ts(i)})
            d["package"] = st["package"]
        details[nid] = d

    opportunities = [{
        "notice_id": r["notice_id"], "title": r["title"], "agency": by_id[r["notice_id"]]["agency"],
        "sector": r["sector"], "naics": by_id[r["notice_id"]].get("naics", ""), "due_date": r["due_date"],
        "pwin": r["pwin"], "status": status_plan[r["notice_id"]],
        "action_needed": status_plan[r["notice_id"]] in ("Awaiting bid", "Awaiting pricing"),
    } for r in ranked]

    todos = []
    for r in ranked:
        st = status_plan[r["notice_id"]]
        if st == "Awaiting bid":
            todos.append({"id": f"todo-{r['notice_id']}", "notice_id": r["notice_id"], "title": r["title"],
                          "type": "Bid / no-bid decision", "created": _ts(3), "pwin": r["pwin"]})
        elif st == "Awaiting pricing":
            todos.append({"id": f"todo-{r['notice_id']}", "notice_id": r["notice_id"], "title": r["title"],
                          "type": "Pricing / final approval", "created": _ts(8), "pwin": r["pwin"]})

    metrics = {
        "ingested": len(opportunities),
        "needs_action": len(todos),
        "in_pursuit": sum(1 for o in opportunities if o["status"] in ("Drafting", "Awaiting pricing")),
        "submitted": sum(1 for o in opportunities if o["status"] == "Submitted"),
    }
    snapshot = {"generated": BASE_TS.isoformat(timespec="minutes"), "source": "Google Drive",
                "metrics": metrics, "opportunities": opportunities, "todos": todos, "details": details}
    (DATA_OUT / "snapshot.json").write_text(json.dumps(snapshot, indent=2))
    print(f"[live snapshot] {len(opportunities)} real RFPs  metrics={metrics}  pursued={pursued}")


if __name__ == "__main__":
    main()
