#!/usr/bin/env python3
"""
SAM.gov Opportunities client — the real Scout source.

Fetches live opportunities from the public Get Opportunities API and normalizes them into the
dict shape the CaptureFlow pipeline expects. Requires a free API key in $SAM_API_KEY.

  export SAM_API_KEY=...                       # https://open.gsa.gov/api/get-opportunities-public-api/
  python3 pipeline/sam_client.py --naics 541512 --limit 10 --days 30 --save data/live/opportunities.json

`normalize()` is pure and unit-tested offline; `fetch_opportunities()` makes the live calls.
"""
from __future__ import annotations
import os, sys, json, argparse, urllib.parse, urllib.request
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEARCH_URL = "https://api.sam.gov/opportunities/v2/search"

# map the issuing-org path to one of our three sectors (best-effort keyword match)
SECTOR_KEYWORDS = [
    ("national_security", ["INTELLIGENCE", "NGA", "GEOSPATIAL-INTELLIGENCE", "NSA", "DIA", "ODNI", "CIA"]),
    ("defense", ["DEFENSE", "ARMY", "NAVY", "AIR FORCE", "MARINE", "DLA", "SPACE FORCE", "WAR"]),
]


def _sector_from_path(path: str) -> str:
    up = (path or "").upper()
    for sector, kws in SECTOR_KEYWORDS:
        if any(k in up for k in kws):
            return sector
    return "civil"


def normalize(item: dict) -> dict:
    """Map one SAM.gov opportunity record to a CaptureFlow opportunity dict."""
    path = item.get("fullParentPathName") or item.get("department") or ""
    parts = [p.strip() for p in path.split(".") if p.strip()]
    agency = parts[0].title() if parts else (item.get("department") or "Unknown agency")
    agency_abbr = (parts[-1] if parts else item.get("subTier") or agency)[:48]
    deadline = (item.get("responseDeadLine") or "")[:10]
    nc = item.get("naicsCode")
    if not nc and isinstance(item.get("naics"), list) and item["naics"]:
        nc = item["naics"][0].get("code")
    return {
        "notice_id": item.get("noticeId") or item.get("solicitationNumber") or "UNKNOWN",
        "title": item.get("title", "Untitled opportunity"),
        "agency": agency,
        "agency_abbr": agency_abbr,
        "sector": _sector_from_path(path),
        "naics": str(nc or ""),
        "set_aside": item.get("typeOfSetAsideDescription") or "None (full and open)",
        "contract_type": "TBD",                       # not in the listing; Analyst/PM determine later
        "posted_date": (item.get("postedDate") or "")[:10],
        "due_date": deadline,
        "type": item.get("type", ""),
        "description_url": item.get("description", ""),   # a URL; fetched separately
        "ui_link": item.get("uiLink", ""),
        "background": "",                                  # filled by fetch_description()
        "requirements": [],                               # extracted by the Analyst (LLM)
        "section_L": {"volumes": ["Volume I - Technical", "Volume II - Management", "Volume III - Price"]},
        "section_M": {"factors": ["Technical Approach", "Management Approach", "Past Performance", "Price"]},
        "_domain_key": None,                              # classified by enrich.classify_domain (LLM)
        "_source": "sam.gov",
    }


def _get(url: str) -> str:
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


def fetch_description(url: str, api_key: str) -> str:
    if not url:
        return ""
    sep = "&" if "?" in url else "?"
    try:
        txt = _get(f"{url}{sep}api_key={api_key}")
        try:
            data = json.loads(txt)
            return data.get("description") or data.get("body") or txt
        except json.JSONDecodeError:
            return txt
    except Exception:
        return ""


def fetch_opportunities(naics=None, keyword=None, limit=10, days=30, api_key=None):
    api_key = api_key or os.environ.get("SAM_API_KEY")
    if not api_key:
        raise RuntimeError("set SAM_API_KEY (free key from open.gsa.gov)")
    today = date.today()
    params = {
        "api_key": api_key,
        "limit": str(limit),
        "postedFrom": (today - timedelta(days=days)).strftime("%m/%d/%Y"),
        "postedTo": today.strftime("%m/%d/%Y"),
        "ptype": "o,k",                 # o=Solicitation, k=Combined Synopsis/Solicitation
    }
    if naics:
        params["ncode"] = naics
    if keyword:
        params["title"] = keyword
    url = f"{SEARCH_URL}?{urllib.parse.urlencode(params)}"
    data = json.loads(_get(url))
    items = data.get("opportunitiesData", [])
    out = []
    for it in items[:limit]:
        opp = normalize(it)
        opp["background"] = fetch_description(opp["description_url"], api_key) or opp["title"]
        out.append(opp)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--naics")
    ap.add_argument("--keyword")
    ap.add_argument("--limit", type=int, default=10)
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--save", default=str(ROOT / "data" / "live" / "opportunities.json"))
    args = ap.parse_args()
    opps = fetch_opportunities(args.naics, args.keyword, args.limit, args.days)
    out = Path(args.save); out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(opps, indent=2))
    print(f"[sam] fetched {len(opps)} opportunities -> {out}")
    for o in opps:
        print(f"  {o['notice_id'][:20]:20} {o['sector']:16} {o['agency_abbr'][:24]:24} {o['title'][:48]}")


if __name__ == "__main__":
    main()
