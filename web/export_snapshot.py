#!/usr/bin/env python3
"""
Export a UI snapshot (web/data/snapshot.json) from the real pipeline.

Runs intake+triage, marks a few opportunities through pursuit (so the UI shows real agent
timelines + downloadable artifacts), and synthesizes statuses/todos for a realistic dashboard.
Generated .docx/.xlsx are copied into web/public/artifacts so the site can serve them.
"""
from __future__ import annotations
import sys, json, shutil
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
FIX = ROOT / "data" / "fixtures"
for p in ["agents", "data_gen", "graph", "pipeline"]:
    sys.path.insert(0, str(ROOT / p))

from graph import scout, sector_router, qualifier, build_pursuit_graph, SECTOR_PROFILES  # noqa
from writer import Writer
from retrieval import HybridRetriever
from pricing import PricingAgent
import export_docx
from generate_corpus import DOMAINS

ARTIFACTS = WEB / "public" / "artifacts"
DATA_OUT = WEB / "data"
BASE_TS = datetime(2026, 6, 20, 9, 0, 0)


def _ts(i):
    return (BASE_TS + timedelta(minutes=7 * i)).isoformat(timespec="minutes")


def main():
    rfps = {r["notice_id"]: r for r in json.loads((FIX / "rfps.json").read_text())}

    # intake -> triage (call nodes directly)
    s = {}
    s.update(scout({"search_params": {}}))
    s.update(sector_router(s))
    s.update(qualifier(s))
    ranked = s["ranked"]

    portfolio_actions = [a for a in (s.get("actions") or [])]

    # status follows the recommendation; the top 2 are shown as already-pursued for the demo
    status_plan = {}
    for idx, r in enumerate(ranked):
        if idx == 0:
            status_plan[r["notice_id"]] = "Submitted"
        elif idx == 1:
            status_plan[r["notice_id"]] = "Awaiting pricing"
        else:
            rec = r["recommendation"]
            status_plan[r["notice_id"]] = (
                "No-bid" if rec == "no_bid_ineligible"
                else "Awaiting bid" if rec == "bid"
                else "Triaged")   # review / no_bid (below the recommend-to-bid threshold)

    pursued = [r["notice_id"] for r in ranked[:2]]   # full pursuit (artifacts + timeline)
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    DATA_OUT.mkdir(parents=True, exist_ok=True)

    pursuit = build_pursuit_graph()
    details = {}

    def base_timeline():
        return [
            {"agent": "Scout", "action": "SAM.gov intake", "outcome": f"{len(ranked)} opportunities", "at": _ts(0)},
            {"agent": "Sector Router", "action": "classify sector + load profile", "outcome": "tagged", "at": _ts(1)},
            {"agent": "Qualifier", "action": "sector-weighted Pwin", "outcome": "scored + ranked", "at": _ts(2)},
        ]

    for r in ranked:
        nid = r["notice_id"]
        rfp = rfps[nid]
        d = {
            "meta": {"agency": rfp["agency"], "agency_abbr": rfp["agency_abbr"], "sector": r["sector"],
                     "naics": rfp["naics"], "set_aside": rfp["set_aside"], "contract_type": rfp["contract_type"],
                     "solicitation_no": nid, "posted_date": rfp["posted_date"], "due_date": rfp["due_date"],
                     "security_baseline": SECTOR_PROFILES[r["sector"]]["security_baseline"]},
            "pwin": r["pwin"], "recommendation": r["recommendation"], "factors": r["factors"],
            "background": rfp["background"], "timeline": base_timeline(), "artifacts": [], "package": None,
        }
        if nid in pursued:
            st = pursuit.invoke({"notice_id": nid, "rfp": rfp, "revision_count": 0, "max_revisions": 2},
                                {"configurable": {"thread_id": f"snap-{nid}"}})
            # build docx artifact too
            draft = Writer(HybridRetriever("local"), provider="template").draft(rfp)
            pm = PricingAgent().build(rfp, write_xlsx=True)
            docx_path = export_docx.build(nid, draft, rfp, pm)
            xlsx_path = pm.get("workbook_path")
            arts = []
            for src in (docx_path, xlsx_path):
                if src and Path(src).exists():
                    dst = ARTIFACTS / Path(src).name
                    shutil.copy(src, dst)
                    kind = "Proposal (Word)" if dst.suffix == ".docx" else "Price volume (Excel)"
                    arts.append({"kind": kind, "url": f"/artifacts/{dst.name}"})
            d["artifacts"] = arts
            # extend timeline with pursuit actions
            for i, a in enumerate(st["actions"], start=3):
                d["timeline"].append({"agent": a["agent"], "action": a["action"], "outcome": a["outcome"], "at": _ts(i)})
            d["package"] = st["package"]
        details[nid] = d

    # opportunities list for the table
    opportunities = []
    for r in ranked:
        nid = r["notice_id"]
        status = status_plan.get(nid, "New")
        opportunities.append({
            "notice_id": nid, "title": r["title"], "agency": r["agency"], "sector": r["sector"],
            "naics": rfps[nid]["naics"], "due_date": r["due_date"], "pwin": r["pwin"],
            "status": status, "action_needed": status in ("Awaiting bid", "Awaiting pricing"),
        })

    todos = []
    for r in ranked:
        st = status_plan.get(r["notice_id"])
        if st == "Awaiting bid":
            todos.append({"id": f"todo-{r['notice_id']}", "notice_id": r["notice_id"], "title": r["title"],
                          "type": "Bid / no-bid decision", "created": _ts(3), "pwin": r["pwin"]})
        if st == "Awaiting pricing":
            todos.append({"id": f"todo-{r['notice_id']}", "notice_id": r["notice_id"], "title": r["title"],
                          "type": "Pricing / final approval", "created": _ts(8), "pwin": r["pwin"]})

    metrics = {
        "ingested": len(opportunities),
        "needs_action": len(todos),
        "in_pursuit": sum(1 for o in opportunities if o["status"] in ("Drafting", "Awaiting pricing", "In pursuit")),
        "submitted": sum(1 for o in opportunities if o["status"] == "Submitted"),
    }

    snapshot = {"generated": BASE_TS.isoformat(timespec="minutes"),
                "metrics": metrics, "opportunities": opportunities, "todos": todos, "details": details}
    (DATA_OUT / "snapshot.json").write_text(json.dumps(snapshot, indent=2))
    print(f"[snapshot] opportunities={len(opportunities)} todos={len(todos)} pursued={pursued}")
    print(f"  metrics={metrics}")
    print(f"  artifacts copied to {ARTIFACTS}")
    print(f"  wrote {DATA_OUT/'snapshot.json'}")


if __name__ == "__main__":
    main()
