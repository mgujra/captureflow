#!/usr/bin/env python3
"""
Enrich real SAM.gov notices with the fields the synthetic pipeline pre-baked:
  - _domain_key   (so the Architect / Pwin know the solution domain)
  - requirements  (the Analyst's compliance shred, from the description)

Both use the LLM when CAPTUREFLOW_PROVIDER=openai (needs OPENAI_API_KEY), with deterministic
keyword/heuristic fallbacks so the pipeline still runs offline.
"""
from __future__ import annotations
import os, sys, re, json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "data_gen"))
from generate_corpus import DOMAINS

DOMAIN_KEYWORDS = {
    "data_engineering": ["data", "pipeline", "etl", "analytics", "lake", "warehouse", "ingest"],
    "cloud_migration": ["cloud", "migration", "devsecops", "kubernetes", "container", "infrastructure"],
    "cyber_zero_trust": ["zero trust", "cyber", "security", "siem", "icam", "soc", "threat"],
    "custom_software": ["software", "application", "web", "api", "agile", "ux", "developer"],
    "geospatial": ["geospatial", "imagery", "gis", "mapping", "remote sensing", "satellite"],
    "health_it": ["health", "clinical", "fhir", "hl7", "patient", "medical", "ehr"],
}


def _provider():
    return os.environ.get("CAPTUREFLOW_PROVIDER", "template")


def _openai():
    from openai import OpenAI
    return OpenAI()


def classify_domain(text: str) -> str:
    """Map an opportunity to one of the known solution domains."""
    if _provider() == "openai":
        try:
            keys = list(DOMAINS.keys())
            r = _openai().chat.completions.create(
                model="gpt-4o-mini", temperature=0,
                messages=[{"role": "user", "content":
                           f"Classify this federal opportunity into exactly one of {keys}. "
                           f"Return only the key.\n\n{text[:1500]}"}])
            ans = r.choices[0].message.content.strip().lower()
            for k in keys:
                if k in ans:
                    return k
        except Exception:
            pass
    # fallback: keyword vote
    low = (text or "").lower()
    best, score = "custom_software", 0
    for k, kws in DOMAIN_KEYWORDS.items():
        s = sum(low.count(w) for w in kws)
        if s > score:
            best, score = k, s
    return best


def extract_requirements(text: str, max_reqs: int = 8) -> list[dict]:
    """Extract a compliance-matrix-style list of requirements from the solicitation text."""
    if _provider() == "openai":
        try:
            r = _openai().chat.completions.create(
                model="gpt-4o-mini", temperature=0,
                messages=[{"role": "user", "content":
                           "Extract up to 8 distinct requirements ('shall/must/will' obligations) from this "
                           "federal solicitation. Return a JSON array of strings, each a single requirement.\n\n"
                           + text[:6000]}])
            raw = r.choices[0].message.content
            arr = json.loads(raw[raw.find("["): raw.rfind("]") + 1])
            return [{"id": f"C.{i+1}", "section": "C", "mandatory": True, "text": s}
                    for i, s in enumerate(arr[:max_reqs]) if isinstance(s, str)]
        except Exception:
            pass
    # fallback: pull sentences containing an obligation verb
    sents = re.split(r"(?<=[.!?])\s+", text or "")
    picks = [s.strip() for s in sents if re.search(r"\b(shall|must|will|required to)\b", s, re.I)]
    picks = picks[:max_reqs] or [f"Deliver the services described in the {{}} solicitation."]
    return [{"id": f"C.{i+1}", "section": "C", "mandatory": True, "text": s[:300]}
            for i, s in enumerate(picks)]


def enrich(opp: dict) -> dict:
    """Fill _domain_key + requirements on a normalized SAM.gov opportunity."""
    text = f"{opp.get('title','')} . {opp.get('background','')}"
    if not opp.get("_domain_key"):
        opp["_domain_key"] = classify_domain(text)
    if not opp.get("requirements"):
        opp["requirements"] = extract_requirements(opp.get("background") or opp.get("title", ""))
    return opp
