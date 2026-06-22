#!/usr/bin/env python3
"""
Run the agents on real RFPs ingested from documents (Google Drive) — no SAM.gov needed.

Reads data/live/opportunities.json (a list of opportunity dicts produced when the RFP documents
were ingested), fills any missing domain/requirements via enrich(), triages them, and optionally
pursues one through the full agent chain.

  python3 scripts/run_from_docs.py                       # triage all
  python3 scripts/run_from_docs.py --pursue top          # + pursue the top opportunity
  python3 scripts/run_from_docs.py --file data/live/opportunities.json --pursue NOTICE-123
"""
from __future__ import annotations
import os, sys, json, argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for p in ["pipeline", "agents", "data_gen", "graph"]:
    sys.path.insert(0, str(ROOT / p))

from enrich import enrich
from graph import sector_router, qualifier, build_pursuit_graph, get_config


def banner(t):
    print("\n" + "=" * 78 + f"\n{t}\n" + "=" * 78)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", default=str(ROOT / "data" / "live" / "opportunities.json"))
    ap.add_argument("--pursue", default=None, help="'top' or a notice_id")
    args = ap.parse_args()

    opps = json.loads(Path(args.file).read_text())
    print(f"loaded {len(opps)} ingested RFP opportunities from {args.file}")
    print(f"provider={os.environ.get('CAPTUREFLOW_PROVIDER','template')}  "
          f"retriever={os.environ.get('CAPTUREFLOW_RETRIEVER','local')}  "
          f"bid_threshold={get_config()['bid_threshold']}")

    for o in opps:                          # fill gaps (no-op if already enriched)
        enrich(o)

    banner("SECTOR ROUTER + QUALIFIER — triage")
    s = {"opportunities": opps}
    s.update(sector_router(s))
    s.update(qualifier(s))
    ranked = s["ranked"]
    print(f"\n  {'notice':22} {'sector':16} {'domain':16} {'pwin':>5}  rec")
    by_id = {o["notice_id"]: o for o in opps}
    for r in ranked:
        dk = by_id[r["notice_id"]].get("_domain_key", "")
        print(f"  {r['notice_id'][:22]:22} {r['sector']:16} {str(dk):16} {r['pwin']:.2f}  {r['recommendation']}")

    if args.pursue:
        nid = ranked[0]["notice_id"] if args.pursue == "top" else args.pursue
        opp = by_id[nid]
        banner(f"PURSUIT — {nid}: {opp['title'][:50]}")
        st = build_pursuit_graph().invoke(
            {"notice_id": nid, "rfp": opp, "revision_count": 0, "max_revisions": 2},
            {"configurable": {"thread_id": f"docs-{nid}"}})
        for a in st["actions"]:
            print(f"  {a['agent']:18} {a['action']:28} -> {a['outcome']}")
        pkg = st["package"]
        price = f"${pkg['total_evaluated_price']:,.0f}" if pkg.get("total_evaluated_price") else "n/a"
        print(f"\n  => {pkg['status']} (verdict {pkg['verdict']}, coverage {pkg['coverage_pct']}%, price {price})")


if __name__ == "__main__":
    main()
