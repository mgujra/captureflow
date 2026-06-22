#!/usr/bin/env python3
"""
Solution Architect agent.

For each technical requirement it retrieves from the `market_tech` knowledge base
(legacy -> modern mappings) and produces a SolutionBlueprint: a recommended modern stack,
the legacy->modern rationale, and a bill of materials (BOM) with rough monthly cloud cost.

The blueprint feeds:
  - the Writer  (technical approach proposes the modern stack, grounded with a market_tech citation)
  - the Pricing agent (ODCs come from the BOM instead of a flat per-domain lookup)

This is what makes the "Hadoop -> modern" modernization story real at runtime.

  python3 agents/architect.py --notice EFSC-RFP-001
"""
from __future__ import annotations
import sys, json, argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "data" / "fixtures"
sys.path.insert(0, str(ROOT / "agents"))
sys.path.insert(0, str(ROOT / "data_gen"))
sys.path.insert(0, str(ROOT / "server"))
from generate_corpus import DOMAINS
try:
    from events import emit
except Exception:
    def emit(*a, **k):
        return None

# nominal monthly cloud cost per component keyword (USD) — used to build the BOM
ARCH_COST = {
    "kinesis": 3500, "glue": 4000, "spark": 4500, "redshift": 6000, "lakehouse": 5000,
    "s3": 1500, "dbt": 1200, "eks": 5000, "kubernetes": 5000, "terraform": 800,
    "ci/cd": 1000, "github actions": 900, "microservices": 3000, "blue/green": 600,
    "siem": 7000, "icam": 4000, "sso": 2000, "microsegmentation": 3500, "ueba": 2500,
    "react": 1500, "api": 2000, "fhir": 3000, "event-driven": 2500, "consent": 1500,
    "geospatial": 6000, "ml": 5500, "detection": 4000, "stac": 2000,
}


def _cost(item: str) -> int:
    il = item.lower()
    for k, v in ARCH_COST.items():
        if k in il:
            return v
    return 2500


class SolutionArchitect:
    def __init__(self, retriever, provider: str = "template"):
        self.r = retriever
        self.provider = provider
        self._mt = {m["id"]: m for m in json.loads((FIX / "market_tech.json").read_text())}

    def build(self, rfp: dict) -> dict:
        nid = rfp.get("notice_id")
        dkey = rfp.get("_domain_key")
        domain = DOMAINS[dkey]["tech_domain"] if dkey else "software_dev"
        legacy_terms = DOMAINS[dkey]["legacy"] if dkey else []
        emit("Supervisor", "handoff", "→ Solution Architect", nid)

        query = f"modernize {' '.join(legacy_terms)} {domain}"
        hits = self.r.search(query, "market_tech", {"tech_domain": domain}, top_k=3)

        stack: list[str] = []
        legacy_to_modern: list[dict] = []
        citation = None
        for h in hits:
            e = self._mt.get(h["id"])
            if not e:
                continue
            citation = citation or e["id"]
            for m in e["modern"]:
                if m not in stack:
                    stack.append(m)
            legacy_to_modern.append({"legacy": e["legacy"], "modern": e["modern"]})
        if not stack and dkey:                      # fallback to the domain's modern list
            stack = list(DOMAINS[dkey]["modern"])

        bom = [{"item": s, "monthly_cost": _cost(s), "source": citation} for s in stack]
        monthly = sum(b["monthly_cost"] for b in bom)
        blueprint = {
            "notice_id": nid, "tech_domain": domain,
            "recommended_stack": stack,
            "legacy_summary": ", ".join(legacy_terms),
            "legacy_to_modern": legacy_to_modern,
            "bom": bom, "monthly_odc": monthly, "citation": citation,
            "security_baseline": rfp.get("security_baseline", ""),
        }
        emit("Solution Architect", "info",
             f"recommended modern stack ({len(stack)} components); BOM ${monthly:,}/mo", nid)
        return blueprint


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--notice", default=None)
    args = ap.parse_args()
    sys.path.insert(0, str(ROOT / "agents"))
    from retrieval import HybridRetriever
    rfps = {r["notice_id"]: r for r in json.loads((FIX / "rfps.json").read_text())}
    notice = args.notice or list(rfps)[0]
    bp = SolutionArchitect(HybridRetriever("local")).build(rfps[notice])
    print(f"[architect] {notice}  domain={bp['tech_domain']}")
    print(f"  recommended stack: {bp['recommended_stack']}")
    print(f"  legacy → modern:")
    for lm in bp["legacy_to_modern"]:
        print(f"    {lm['legacy']}  →  {', '.join(lm['modern'][:3])}…")
    print(f"  BOM monthly ODC: ${bp['monthly_odc']:,}  (citation {bp['citation']})")


if __name__ == "__main__":
    main()
