#!/usr/bin/env python3
"""
Reviewer agent -- the compliance / color-team gate.

INDEPENDENTLY checks a Writer draft (does not trust the draft's self-reported coverage):
  1. Compliance  -- is every mandatory 'shall' from the RFP addressed in the draft?
  2. Grounding   -- does every claim sentence carry a citation?
  3. Section M   -- does each evaluation factor get substantive, evaluable coverage?

Returns a ReviewResult with findings (severity-tagged) and a verdict {pass, revise}.
Hard gates: cannot 'pass' if mandatory coverage < 100% or grounding < threshold or any
high-severity finding. In a graph, 'revise' loops back to the Writer (up to N rounds).

Modes:
  template (default) deterministic structural checks (offline, no keys)
  openai             adds an LLM-as-judge 0-1 score per Section M factor
"""
from __future__ import annotations
import sys, json, re, argparse, copy
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "data" / "fixtures"
DRAFTS = ROOT / "data" / "drafts"

GROUNDED_SECTIONS = ["exec_summary", "technical_approach", "management_approach",
                     "staffing", "past_performance"]
CITE_RE = re.compile(r"\[(?:ch|pp|bp|mt)_[0-9a-f]+\]")
GROUNDING_MIN = 0.80

# Section M evaluation factor -> proposal section that should satisfy it
FACTOR_SECTION = {
    "Technical Approach": "technical_approach",
    "Management Approach": "management_approach",
    "Past Performance": "past_performance",
    "Price": "pricing_summary",
}


def sentences(text):
    return [s for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]


def toks(text):
    return set(re.findall(r"[a-z0-9]+", text.lower()))


class Reviewer:
    def __init__(self, provider="template", grounding_min=GROUNDING_MIN):
        self.provider = provider
        self.grounding_min = grounding_min
        self._oai = None
        if provider == "openai":
            from openai import OpenAI
            self._oai = OpenAI()

    # a requirement counts as addressed if the draft references its id or enough of its terms
    @staticmethod
    def _addressed(req, blob):
        if req["id"].lower() in blob.lower():
            return True
        terms = {t for t in toks(req["text"]) if len(t) > 3} - {"contractor", "shall", "with", "from"}
        hit = len(terms & toks(blob))
        return hit >= max(2, int(0.5 * len(terms)))

    def review(self, draft, rfp):
        findings = []
        blob = " ".join(draft["sections"].get(s, "") for s in GROUNDED_SECTIONS)

        # 1. compliance (independent of draft self-report)
        mand = [r for r in rfp["requirements"] if r.get("mandatory")]
        matrix = []
        for r in mand:
            ok = self._addressed(r, blob)
            matrix.append({"id": r["id"], "addressed": ok})
            if not ok:
                findings.append({"severity": "high", "type": "compliance", "ref": r["id"],
                                 "message": f"Mandatory requirement {r['id']} not addressed."})
        coverage = round(100 * sum(m["addressed"] for m in matrix) / max(len(mand), 1), 1)

        # 2. grounding
        total = cited = 0
        ungrounded = []
        for sec in GROUNDED_SECTIONS:
            for sent in sentences(draft["sections"].get(sec, "")):
                if sent.startswith("[GAP"):
                    findings.append({"severity": "high", "type": "gap", "ref": sec,
                                     "message": f"Unfilled [GAP] in {sec}."})
                    continue
                total += 1
                if CITE_RE.search(sent):
                    cited += 1
                else:
                    ungrounded.append((sec, sent))
        grounding = round(cited / total, 3) if total else 0.0
        for sec, sent in ungrounded[:5]:
            findings.append({"severity": "medium", "type": "grounding", "ref": sec,
                             "message": f"Ungrounded claim (no citation): \"{sent[:70]}...\""})
        if grounding < self.grounding_min:
            findings.append({"severity": "high", "type": "grounding", "ref": "draft",
                             "message": f"Grounding {grounding:.2f} below minimum {self.grounding_min}."})

        # 3. Section M coverage
        section_m = {}
        for factor in rfp["section_M"]["factors"]:
            sec = FACTOR_SECTION.get(factor)
            text = draft["sections"].get(sec, "")
            if factor == "Price":
                section_m[factor] = {"status": "deferred_to_pricing_agent"}
                continue
            substantive = sec and len(text) > 120 and not text.startswith("[GAP")
            entry = {"status": "covered" if substantive else "thin"}
            if not substantive:
                findings.append({"severity": "medium", "type": "section_m", "ref": factor,
                                 "message": f"Section M factor '{factor}' has thin/missing coverage."})
            if self.provider == "openai" and substantive:
                entry["llm_score"] = self._judge_factor(factor, text, rfp)
                if entry["llm_score"] < 0.5:
                    findings.append({"severity": "low", "type": "section_m", "ref": factor,
                                     "message": f"LLM-judge scored '{factor}' low ({entry['llm_score']})."})
            section_m[factor] = entry

        high = any(f["severity"] == "high" for f in findings)
        verdict = "pass" if (coverage >= 100.0 and grounding >= self.grounding_min and not high) else "revise"

        return {
            "notice_id": draft["notice_id"],
            "verdict": verdict,
            "coverage_pct": coverage,
            "grounding_pct": grounding,
            "compliance_matrix": matrix,
            "section_m": section_m,
            "findings": findings,
            "reviewer_provider": self.provider,
        }

    def _judge_factor(self, factor, text, rfp):
        prompt = (f"On a 0-1 scale, how well does this proposal section satisfy the Section M factor "
                  f"'{factor}' for solicitation '{rfp['title']}'? Return only a number.\n\n{text[:1500]}")
        r = self._oai.chat.completions.create(model="gpt-4o-mini",
                                              messages=[{"role": "user", "content": prompt}], temperature=0)
        try:
            return round(float(re.findall(r"[0-9.]+", r.choices[0].message.content)[0]), 2)
        except Exception:
            return 0.0


def _inject_defects(draft):
    """Break a clean draft to prove the Reviewer catches problems."""
    d = copy.deepcopy(draft)
    # (a) drop coverage of one requirement by removing its sentence from technical_approach
    ta = d["sections"]["technical_approach"]
    ta = re.sub(r"In response to requirement C\.2[^.]*\.\s*", "", ta)
    # (b) strip citations from management_approach -> ungrounded claims
    d["sections"]["management_approach"] = CITE_RE.sub("", d["sections"]["management_approach"])
    d["sections"]["technical_approach"] = ta
    return d


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--notice", default=None)
    ap.add_argument("--provider", choices=["template", "openai"], default="template")
    ap.add_argument("--break", dest="brk", action="store_true", help="inject defects to test the gate")
    args = ap.parse_args()

    split = json.loads((FIX / "split.json").read_text())
    notice = args.notice or split["held_out"][0]
    draft_path = DRAFTS / f"{notice}.json"
    if not draft_path.exists():
        raise SystemExit(f"draft {draft_path} not found -- run: python3 agents/writer.py --notice {notice}")
    draft = json.loads(draft_path.read_text())
    rfp = {r["notice_id"]: r for r in json.loads((FIX / "rfps.json").read_text())}[notice]

    if args.brk:
        draft = _inject_defects(draft)

    result = Reviewer(provider=args.provider).review(draft, rfp)
    print(f"[reviewer] {notice}  provider={args.provider}  {'(defects injected)' if args.brk else ''}")
    print(f"  verdict: {result['verdict'].upper()}")
    print(f"  coverage: {result['coverage_pct']}%   grounding: {result['grounding_pct']}")
    print(f"  section_m: " + ", ".join(f"{k}={v.get('status', v.get('llm_score'))}" for k, v in result['section_m'].items()))
    if result["findings"]:
        print(f"  findings ({len(result['findings'])}):")
        for f in result["findings"]:
            print(f"    [{f['severity']:6}] {f['type']:11} {f['ref']:18} {f['message']}")
    else:
        print("  findings: none")


if __name__ == "__main__":
    main()
