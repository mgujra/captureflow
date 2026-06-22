#!/usr/bin/env python3
"""
End-to-end CaptureFlow run (offline, mock-first).

  1. Portfolio graph runs intake -> triage and PAUSES at the bid/no-bid interrupt.
  2. We show the ranked opportunities (what the human/UI to-do queue would display).
  3. We simulate the human decision and RESUME the graph.
  4. For each selected RFP we run an isolated Pursuit graph (own thread_id):
       analyst -> writer <-> reviewer -> package.

Demonstrates: state machine, checkpointer persistence, interrupt/resume HITL,
the Writer<->Reviewer gate, and per-RFP pursuit threads.

  python3 graph/run_graph.py
  python3 graph/run_graph.py --max-bids 2 --naics 541512
"""
from __future__ import annotations
import sys, json, argparse
from pathlib import Path

from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "graph"))
from graph import build_portfolio_graph, build_pursuit_graph

FIX = ROOT / "data" / "fixtures"


def banner(t):
    print("\n" + "=" * 74 + f"\n{t}\n" + "=" * 74)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--naics", action="append", default=[], help="filter NAICS (repeatable)")
    ap.add_argument("--keyword", default=None)
    ap.add_argument("--max-bids", type=int, default=3, help="cap simulated bids")
    args = ap.parse_args()

    rfps = {r["notice_id"]: r for r in json.loads((FIX / "rfps.json").read_text())}

    # ---------- Portfolio loop ----------
    banner("PORTFOLIO LOOP  (intake -> triage -> bid/no-bid gate)")
    portfolio = build_portfolio_graph(MemorySaver())
    cfg = {"configurable": {"thread_id": "portfolio-2026-06-20"}}
    sp = {"naics": args.naics, "keyword": args.keyword}
    state = portfolio.invoke({"search_params": sp}, cfg)

    assert "__interrupt__" in state, "expected an interrupt at the bid gate"
    payload = state["__interrupt__"][0].value
    ranked = payload["ranked"]
    print(f"\nScout+Router+Qualifier complete. Graph PAUSED at bid gate ({len(ranked)} opportunities).\n")
    print(f"  {'notice':14} {'sector':16} {'agency':7} {'pwin':>5}  recommendation")
    for r in ranked:
        print(f"  {r['notice_id']:14} {r['sector']:16} {str(r['agency']):7} {r['pwin']:.2f}  {r['recommendation']}")

    # ---------- simulate the human decision ----------
    decisions, bids = {}, 0
    for r in ranked:
        if r["recommendation"] == "bid" and bids < args.max_bids:
            decisions[r["notice_id"]] = "bid"; bids += 1
        else:
            decisions[r["notice_id"]] = "no_bid"
    print(f"\n[human] bidding {bids} opportunities: {[n for n,d in decisions.items() if d=='bid']}")

    # ---------- resume the graph past the interrupt ----------
    final = portfolio.invoke(Command(resume=decisions), cfg)
    selected = final["selected"]
    print("\n  portfolio audit trail:")
    for a in final["actions"]:
        print(f"    - {a['agent']:12} {a['action']:32} -> {a['outcome']}")

    # ---------- Pursuit threads (one per selected RFP) ----------
    banner(f"PURSUIT PIPELINES  ({len(selected)} isolated threads)")
    pursuit = build_pursuit_graph(MemorySaver())
    packages = []
    for nid in selected:
        pcfg = {"configurable": {"thread_id": f"pursuit-{nid}"}}
        pstate = pursuit.invoke(
            {"notice_id": nid, "rfp": rfps[nid], "revision_count": 0, "max_revisions": 2}, pcfg)
        pkg = pstate["package"]
        packages.append(pkg)
        print(f"\n  -- {nid}: {pkg['title']} --")
        for a in pstate["actions"]:
            print(f"    - {a['agent']:12} {a['action']:24} -> {a['outcome']}")
        price = f"${pkg['total_evaluated_price']:,.0f}" if pkg.get("total_evaluated_price") else "n/a"
        print(f"    => package: {pkg['status']} (verdict {pkg['verdict']}, coverage {pkg['coverage_pct']}%, "
              f"grounding {pkg['grounding_pct']}, price {price}, PTW {pkg.get('price_competitiveness')})")

    banner("SUMMARY")
    print(f"  opportunities triaged : {len(ranked)}")
    print(f"  bid decisions (human) : {bids} bid / {len(ranked)-bids} no-bid")
    print(f"  pursuits completed    : {len(packages)}")
    ready = sum(1 for p in packages if p["status"].startswith("ready"))
    print(f"  ready for pricing/final review: {ready}/{len(packages)}")


if __name__ == "__main__":
    main()
