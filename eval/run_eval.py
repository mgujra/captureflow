#!/usr/bin/env python3
"""
Eval harness -- run held-out RFPs through the Writer and score drafts against the
HIDDEN winning proposals (the gold). Because the generator produced paired
RFP<->winning-proposal data and excluded held-out proposals from the corpus, we have
ground truth: the system must write a good proposal by leveraging OTHER won proposals.

Metrics (all computed offline; LLM-judge optional):
  compliance_coverage     % of the RFP's 'shall' items addressed                (>= 100)
  grounding               % of draft sentences carrying a citation               (>= 0.80)
  retrieval_domain_prec   % of technical-approach citations from the right domain (>= 0.50)
  modernization           legacy-era RFP -> draft proposes modern, not legacy     (pass)
  non_plagiarism          1 - max 8-gram overlap with any single corpus chunk     (>= 0.70)
  win_theme_responsiveness overlap with the gold proposal's win themes            (>= 0.30)
                          (--provider openai swaps in an LLM-as-judge score)

Usage:
  python3 eval/run_eval.py                       # offline, template Writer
  python3 eval/run_eval.py --mode live --provider openai
"""
from __future__ import annotations
import sys, json, re, argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "data" / "fixtures"
sys.path.insert(0, str(ROOT / "agents"))
sys.path.insert(0, str(ROOT / "data_gen"))
from retrieval import HybridRetriever
from writer import Writer
from generate_corpus import DOMAINS

GROUNDED_SECTIONS = ["exec_summary", "technical_approach", "management_approach",
                     "staffing", "past_performance"]
CITE_RE = re.compile(r"\[(?:ch|pp|bp|mt)_[0-9a-f]+\]")
THRESHOLDS = {"compliance_coverage": 100.0, "grounding": 0.80, "retrieval_domain_prec": 0.50,
              "non_plagiarism": 0.70, "win_theme_responsiveness": 0.30}


def sentences(text):
    return [s for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]


def toks(text):
    return re.findall(r"[a-z0-9]+", text.lower())


def ngrams(text, n=8):
    t = toks(text)
    return {tuple(t[i:i + n]) for i in range(len(t) - n + 1)}


def grounding(draft):
    total = cited = 0
    for s in GROUNDED_SECTIONS:
        for sent in sentences(draft["sections"].get(s, "")):
            if sent.startswith("[GAP"):
                continue
            total += 1
            if CITE_RE.search(sent):
                cited += 1
    return round(cited / total, 3) if total else 0.0


def retrieval_domain_prec(draft, expected_domain, chunk_meta):
    cites = draft["citations"].get("technical_approach", [])
    if not cites:
        return 0.0
    hit = sum(1 for c in cites if chunk_meta.get(c, {}).get("tech_domain") == expected_domain)
    return round(hit / len(cites), 3)


# distinctive legacy tech terms (avoid generic words like "data"/"manual" that match anywhere)
LEGACY_KEYWORDS = {"hadoop", "hdfs", "oracle", "vmware", "monolithic", "monolith", "cobol",
                   "waterfall", "perimeter", "vpn", "firewall", "desktop", "mainframe",
                   "on-prem", "onprem", "hl7", "siloed"}


def modernization(draft, gold):
    ta = draft["sections"]["technical_approach"].lower()
    modern = [w for phrase in gold["tech_stack"] for w in toks(phrase) if len(w) > 3]
    has_modern = any(w in ta for w in modern)
    has_legacy = any(k in ta for k in LEGACY_KEYWORDS)
    return bool(has_modern and not has_legacy)


def non_plagiarism(draft, corpus_texts):
    dn = ngrams(draft["sections"]["technical_approach"])
    if not dn:
        return 1.0
    worst = max((len(dn & ngrams(t)) / len(dn)) for t in corpus_texts)
    return round(1 - worst, 3)


def win_theme_responsiveness(draft, gold, judge=None):
    if judge:
        return judge(draft, gold)
    body = " ".join(draft["sections"][s] for s in GROUNDED_SECTIONS).lower()
    theme_tokens = {w for th in gold["win_themes"] for w in toks(th) if len(w) > 4}
    if not theme_tokens:
        return 0.0
    hit = sum(1 for w in theme_tokens if w in body)
    return round(hit / len(theme_tokens), 3)


def make_llm_judge():
    from openai import OpenAI
    oai = OpenAI()
    def judge(draft, gold):
        prompt = (f"Score 0-1 how well this DRAFT covers the win themes and responsiveness of the "
                  f"reference winning proposal. Return only a number.\n\nWIN THEMES: {gold['win_themes']}\n\n"
                  f"DRAFT technical approach:\n{draft['sections']['technical_approach'][:1500]}")
        r = oai.chat.completions.create(model="gpt-4o-mini",
                                        messages=[{"role": "user", "content": prompt}], temperature=0)
        try:
            return round(float(re.findall(r"[0-9.]+", r.choices[0].message.content)[0]), 3)
        except Exception:
            return 0.0
    return judge


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["local", "live"], default="local")
    ap.add_argument("--provider", choices=["template", "openai"], default="template")
    args = ap.parse_args()

    rfps = {r["notice_id"]: r for r in json.loads((FIX / "rfps.json").read_text())}
    props = {p["notice_id"]: p for p in json.loads((FIX / "proposals.json").read_text())}
    split = json.loads((FIX / "split.json").read_text())
    corpus = [json.loads(l) for l in (FIX / "corpus_chunks.jsonl").read_text().splitlines()]
    chunk_meta = {c["chunk_id"]: c["metadata"] for c in corpus}
    corpus_texts = [c["text"] for c in corpus]

    writer = Writer(HybridRetriever(mode=args.mode), provider=args.provider)
    judge = make_llm_judge() if args.provider == "openai" else None

    rows, agg = [], {}
    for notice in split["held_out"]:
        rfp, gold = rfps[notice], props[notice]
        draft = writer.draft(rfp)
        exp_domain = DOMAINS[rfp["_domain_key"]]["tech_domain"]
        m = {
            "compliance_coverage": draft["compliance"]["coverage_pct"],
            "grounding": grounding(draft),
            "retrieval_domain_prec": retrieval_domain_prec(draft, exp_domain, chunk_meta),
            "modernization": modernization(draft, gold),
            "non_plagiarism": non_plagiarism(draft, corpus_texts),
            "win_theme_responsiveness": win_theme_responsiveness(draft, gold, judge),
        }
        rows.append({"notice": notice, "domain": rfp["_domain_key"], "era": rfp["tech_era"], **m})
        for k, v in m.items():
            if isinstance(v, bool):
                agg.setdefault(k, []).append(1.0 if v else 0.0)
            else:
                agg.setdefault(k, []).append(v)

    summary = {k: round(sum(v) / len(v), 3) for k, v in agg.items()}

    # per-metric pass/fail vs thresholds (modernization is a boolean rate)
    gates = {}
    for k, thr in THRESHOLDS.items():
        gates[k] = summary[k] >= thr
    gates["modernization"] = summary["modernization"] >= 1.0  # all legacy-era must modernize

    out = {"mode": args.mode, "provider": args.provider, "n_held_out": len(rows),
           "per_rfp": rows, "summary": summary, "thresholds": {**THRESHOLDS, "modernization": 1.0},
           "gates": gates, "overall_pass": all(gates.values())}
    (ROOT / "eval").mkdir(exist_ok=True)
    (ROOT / "eval" / "results.json").write_text(json.dumps(out, indent=2))

    # print table
    print(f"[eval] held-out={len(rows)}  mode={args.mode}  provider={args.provider}\n")
    cols = ["compliance_coverage", "grounding", "retrieval_domain_prec",
            "modernization", "non_plagiarism", "win_theme_responsiveness"]
    print("  RFP            era      " + "  ".join(c[:10].rjust(10) for c in cols))
    for r in rows:
        print(f"  {r['notice']:14} {r['era']:8} " +
              "  ".join((f"{r[c]:.2f}" if not isinstance(r[c], bool) else ("yes" if r[c] else "no")).rjust(10) for c in cols))
    print("\n  MEAN                   " + "  ".join(f"{summary[c]:.2f}".rjust(10) for c in cols))
    print("\n  gates: " + "  ".join(f"{k}={'PASS' if v else 'FAIL'}" for k, v in gates.items()))
    print(f"\n  OVERALL: {'PASS ✅' if out['overall_pass'] else 'FAIL ❌'}   -> eval/results.json")


if __name__ == "__main__":
    main()
