#!/usr/bin/env python3
"""
End-to-end LIVE test: pull real opportunities from SAM.gov, enrich them, triage, and pursue one
through the LLM agents — printing how each agent handles it.

Required env:
  SAM_API_KEY            free key from open.gsa.gov  (for the live Scout)
  CAPTUREFLOW_PROVIDER=openai   + OPENAI_API_KEY      (run the agents on the LLM)
  CAPTUREFLOW_RETRIEVER=live    + PINECONE_API_KEY    (use the live Pinecone corpus; or 'local')

Usage:
  export SAM_API_KEY=... OPENAI_API_KEY=... CAPTUREFLOW_PROVIDER=openai CAPTUREFLOW_RETRIEVER=live
  python3 scripts/run_live.py --naics 541512 --limit 10
  python3 scripts/run_live.py --naics 541512 --keyword "zero trust" --pursue top
"""
from __future__ import annotations
import os, sys, json, argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for p in ["pipeline", "agents", "data_gen", "graph", "server"]:
    sys.path.insert(0, str(ROOT / p))

from sam_client import fetch_opportunities
from enrich import enrich
from graph import sector_router, qualifier, build_pursuit_graph, get_config


def banner(t):
    print("\n" + "=" * 78 + f"\n{t}\n" + "=" * 78)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--naics")
    ap.add_argument("--keyword")
    ap.add_argument("--limit", type=int, default=10)
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--pursue", default=None, help="'top' or a notice_id to run the full pursuit")
    args = ap.parse_args()

    print(f"provider={os.environ.get('CAPTUREFLOW_PROVIDER','template')}  "
          f"retriever={os.environ.get('CAPTUREFLOW_RETRIEVER','local')}  "
          f"bid_threshold={get_config()['bid_threshold']}")

    banner(f"SCOUT — pulling up to {args.limit} live opportunities from SAM.gov")
    opps = fetch_opportunities(args.naics, args.keyword, args.limit, args.days)
    print(f"fetched {len(opps)}")

    print("\nENRICH — classifying domain + extracting requirements")
    for o in opps:
        enrich(o)
        print(f"  {o['notice_id'][:18]:18} domain={o['_domain_key']:16} reqs={len(o['requirements'])}  {o['title'][:46]}")

    banner("SECTOR ROUTER + QUALIFIER — triage")
    s = {"opportunities": opps}
    s.update(sector_router(s))
    s.update(qualifier(s))
    ranked = s["ranked"]
    print(f"\n  {'notice':18} {'sector':16} {'pwin':>5}  recommendation")
    for r in ranked:
        print(f"  {r['notice_id'][:18]:18} {r['sector']:16} {r['pwin']:.2f}  {r['recommendation']}")

    if args.pursue:
        nid = ranked[0]["notice_id"] if args.pursue == "top" else args.pursue
        opp = next(o for o in opps if o["notice_id"] == nid)
        banner(f"PURSUIT — {nid}: {opp['title'][:50]}")
        pg = build_pursuit_graph()
        st = pg.invoke({"notice_id": nid, "rfp": opp, "revision_count": 0, "max_revisions": 2},
                       {"configurable": {"thread_id": f"live-{nid}"}})
        for a in st["actions"]:
            print(f"  {a['agent']:18} {a['action']:28} -> {a['outcome']}")
        pkg = st["package"]
        print(f"\n  => {pkg['status']}  (verdict {pkg['verdict']}, coverage {pkg['coverage_pct']}%, "
              f"price ${pkg['total_evaluated_price']:,.0f})" if pkg.get("total_evaluated_price")
              else f"\n  => {pkg['status']}")


if __name__ == "__main__":
    main()
