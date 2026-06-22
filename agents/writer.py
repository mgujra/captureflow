#!/usr/bin/env python3
"""
Writer + retrieval loop -- drafts a NEW proposal for an RFP from the existing corpus.

For each proposal section it runs: RETRIEVE (hybrid, win-filtered) -> ADAPT -> GROUND
(every claim cites a source chunk id) -> COMPLY (each 'shall' explicitly answered;
[GAP: ...] instead of inventing). The RFP's requirements are the compliance spine.

Mock-first:
  --mode local        retrieve from the offline store (default, no keys)
  --mode live         retrieve from Pinecone
  --provider template default; extractive grounded stitch (deterministic, offline)
  --provider openai   LLM adapts retrieved context into first-person prose (needs key)

Run:
  python3 agents/writer.py                       # drafts the first held-out RFP, offline
  python3 agents/writer.py --notice EFSC-RFP-002
  python3 agents/writer.py --mode live --provider openai --notice EFSC-RFP-001
"""
from __future__ import annotations
import sys, json, re, argparse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "data_gen"))
from retrieval import HybridRetriever
from generate_corpus import DOMAINS

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "data" / "fixtures"
DRAFTS = ROOT / "data" / "drafts"


def ground(text, cid):
    """Attach the citation to every sentence so each claim is attributable."""
    out = []
    for s in re.split(r"(?<=[.!?])\s+", text):
        s = s.strip().rstrip(".!?")
        if s:
            out.append(f"{s} [{cid}].")
    return " ".join(out)

# proposal sections and the past-proposal section_type / namespace each draws from
SECTION_PLAN = ["exec_summary", "technical_approach", "management_approach",
                "staffing", "past_performance", "pricing_summary"]


def first_sentence(text):
    return text.split(". ")[0].rstrip(".") + "."


def short(req_text):
    return req_text.replace("The contractor shall ", "").rstrip(".")


class Writer:
    def __init__(self, retriever: HybridRetriever, provider="template"):
        self.r = retriever
        self.provider = provider
        self._oai = None
        if provider == "openai":
            from openai import OpenAI
            self._oai = OpenAI()

    # retrieval with a soft sector preference (fall back if the filter empties)
    def _retrieve(self, query, namespace, section_type=None, sector=None, win_only=True, top_k=3):
        filt = {}
        if section_type:
            filt["section_type"] = section_type
        if win_only and namespace == "past_proposals":
            filt["win_loss"] = "win"
        if sector:
            hits = self.r.search(query, namespace, {**filt, "sector": sector}, top_k)
            if hits:
                return hits
        return self.r.search(query, namespace, filt, top_k)

    # technical-approach retrieval prioritizes the solution DOMAIN, with graceful fallback
    def _retrieve_tech(self, query, tech_domain, sector, top_k=2):
        base = {"section_type": "technical_approach", "win_loss": "win"}
        for filt in ({**base, "tech_domain": tech_domain, "sector": sector},
                     {**base, "tech_domain": tech_domain},
                     {**base, "sector": sector},
                     base):
            hits = self.r.search(query, "past_proposals", filt, top_k)
            if hits:
                return hits
        return []

    def _synthesize(self, instruction, contexts, voice="offeror"):
        """contexts = [{id,text}]. template: grounded extractive stitch; openai: LLM adapt."""
        if self.provider != "openai":
            return None  # template sections are composed inline (see below)
        ctx = "\n".join(f"[{c['id']}] {c['text']}" for c in contexts)
        sys_p = ("You are an offeror writing a federal PROPOSAL section in first-person active voice "
                 "('We will...'). Ground every claim in the provided sources and cite them inline as "
                 "[source_id]. Do not invent facts. If a required point is unsupported, write "
                 "'[GAP: ...]'. 4-7 sentences.")
        msg = f"{instruction}\n\nSOURCES:\n{ctx}"
        resp = self._oai.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "system", "content": sys_p}, {"role": "user", "content": msg}],
            temperature=0.4,
        )
        return resp.choices[0].message.content.strip()

    def draft(self, rfp, blueprint=None, feedback=None):
        sector = rfp["sector"]
        domain_hint = rfp["title"]
        sections, citations, gaps = {}, {}, []
        addressed = set()

        # ---- technical_approach: the compliance spine (one grounded response per 'shall') ----
        reqs = rfp["requirements"]
        tech_domain = DOMAINS[rfp["_domain_key"]]["tech_domain"]
        ta_ctx, ta_lines, ta_cites = [], [], []
        for req in reqs:
            hits = self._retrieve_tech(req["text"], tech_domain, sector, top_k=2)
            if not hits:
                gaps.append(req["id"])
                ta_lines.append(f"[GAP: no grounded source for requirement {req['id']} ({short(req['text'])})]")
                continue
            top = hits[0]
            ta_ctx.append({"id": top["id"], "text": top["text"]})
            ta_cites.append(top["id"])
            addressed.add(req["id"])
            frag = first_sentence(top["text"]).rstrip(".")
            frag = (frag[0].lower() + frag[1:]) if frag else frag
            ta_lines.append(
                f"In response to requirement {req['id']} ({short(req['text'])}), "
                f"we apply a proven approach: {frag} [{top['id']}]."
            )
        # Solution Architect blueprint -> modernization statement grounded in market_tech
        if blueprint and blueprint.get("recommended_stack"):
            stack = ", ".join(blueprint["recommended_stack"][:4])
            cid = blueprint.get("citation")
            cite_tok = f" [{cid}]" if cid else ""
            legacy = blueprint.get("legacy_summary", "")
            ta_lines.append(
                f"Per the Solution Architect's blueprint, we deliver on a modern, managed stack "
                f"({stack})" + (f", replacing legacy approaches such as {legacy}" if legacy else "")
                + f"{cite_tok}.")
            if cid:
                ta_cites.append(cid)

        # incorporate capture-manager feedback from a Revise action
        if feedback:
            ta_lines.append(
                f"In response to capture-manager feedback (“{feedback}”), we have revised "
                f"this approach to address the noted concerns.")

        if self.provider == "openai":
            instr = (f"Write the Technical Approach for an {rfp['agency_abbr']} proposal titled "
                     f"'{rfp['title']}'. Explicitly address each requirement: "
                     + "; ".join(f"{r['id']} {short(r['text'])}" for r in reqs)
                     + (f". Propose this modern stack: {', '.join(blueprint['recommended_stack'])}." if blueprint else "")
                     + (f" Incorporate this capture-manager feedback: {feedback}." if feedback else ""))
            sections["technical_approach"] = self._synthesize(instr, ta_ctx) or " ".join(ta_lines)
        else:
            sections["technical_approach"] = " ".join(ta_lines)
        citations["technical_approach"] = ta_cites

        # ---- narrative sections adapted from matching won-proposal section types ----
        for stype, query in [
            ("exec_summary", f"executive summary win themes {domain_hint}"),
            ("management_approach", f"agile management approach risk staffing {domain_hint}"),
            ("staffing", f"key personnel staffing labor categories {domain_hint}"),
        ]:
            hits = self._retrieve(query, "past_proposals", section_type=stype, sector=sector, top_k=2)
            if not hits:
                gaps.append(stype)
                sections[stype] = f"[GAP: no grounded source for {stype}]"
                citations[stype] = []
                continue
            top = hits[0]
            if self.provider == "openai":
                instr = f"Write the {stype.replace('_',' ')} for '{rfp['title']}' ({rfp['agency_abbr']})."
                sections[stype] = self._synthesize(instr, [{"id": h["id"], "text": h["text"]} for h in hits])
            else:
                sections[stype] = ground(top["text"], top["id"])
            citations[stype] = [h["id"] for h in hits]

        # ---- past_performance: cite from the past_performance namespace ----
        pp = self._retrieve(f"{domain_hint} {sector} past performance", "past_performance",
                            sector=sector, win_only=False, top_k=2)
        if pp:
            sections["past_performance"] = " ".join(ground(h["text"], h["id"]) for h in pp)
            citations["past_performance"] = [h["id"] for h in pp]
        else:
            sections["past_performance"] = "[GAP: no relevant past performance found]"
            citations["past_performance"] = []
            gaps.append("past_performance")

        # ---- pricing_summary: placeholder; the Pricing agent owns real numbers ----
        sections["pricing_summary"] = ("[Pricing volume generated separately by the Pricing agent; "
                                       f"contract type {rfp['contract_type']}.]")
        citations["pricing_summary"] = []

        coverage = round(100 * len(addressed) / max(len(reqs), 1), 1)
        return {
            "notice_id": rfp["notice_id"], "title": rfp["title"], "agency": rfp["agency_abbr"],
            "sector": sector, "contract_type": rfp["contract_type"],
            "retrieval_mode": self.r.mode, "provider": self.provider,
            "sections": sections, "citations": citations,
            "compliance": {
                "requirements_total": len(reqs),
                "requirements_addressed": sorted(addressed),
                "coverage_pct": coverage,
                "gaps": gaps,
            },
        }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--notice", help="RFP notice_id (default: first held-out)")
    ap.add_argument("--mode", choices=["local", "live"], default="local")
    ap.add_argument("--provider", choices=["template", "openai"], default="template")
    args = ap.parse_args()

    rfps = {r["notice_id"]: r for r in json.loads((FIX / "rfps.json").read_text())}
    split = json.loads((FIX / "split.json").read_text())
    notice = args.notice or split["held_out"][0]
    if notice not in rfps:
        raise SystemExit(f"unknown notice {notice}")
    if notice not in split["held_out"]:
        print(f"  note: {notice} is in the corpus (not held out) -- its own proposal may be retrievable")

    writer = Writer(HybridRetriever(mode=args.mode), provider=args.provider)
    draft = writer.draft(rfps[notice])

    DRAFTS.mkdir(parents=True, exist_ok=True)
    out = DRAFTS / f"{notice}.json"
    out.write_text(json.dumps(draft, indent=2))

    c = draft["compliance"]
    print(f"[writer] drafted {notice} ({draft['title']} / {draft['agency']})  mode={args.mode} provider={args.provider}")
    print(f"  compliance coverage: {c['coverage_pct']}%  ({len(c['requirements_addressed'])}/{c['requirements_total']} requirements)")
    print(f"  gaps: {c['gaps'] or 'none'}")
    print(f"  citations: " + ", ".join(f"{k}={len(v)}" for k, v in draft['citations'].items()))
    print(f"  saved -> {out}")
    print("\n  --- technical_approach (excerpt) ---")
    print("  " + draft["sections"]["technical_approach"][:500])


if __name__ == "__main__":
    main()
