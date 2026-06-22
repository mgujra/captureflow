#!/usr/bin/env python3
"""
Build a pipeline 'opportunity' dict from a real RFP document (e.g., one read from Google Drive).

Used when ingesting uploaded RFPs: the agent extracts the fields from the document text and
calls make_opportunity(...) to produce a record the triage/pursuit graph can consume.
"""
from __future__ import annotations
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from sam_client import _sector_from_path

DEFAULT_SECTION_L = {"volumes": ["Volume I - Technical", "Volume II - Management", "Volume III - Price"]}
DEFAULT_SECTION_M = {"factors": ["Technical Approach", "Management Approach", "Past Performance", "Price"]}


def make_requirements(texts: list[str]) -> list[dict]:
    return [{"id": f"C.{i+1}", "section": "C", "mandatory": True, "text": t.strip()[:400]}
            for i, t in enumerate(texts) if t and t.strip()]


def make_opportunity(notice_id, title, agency, *, naics="", due_date="", posted_date="",
                     set_aside="None (full and open)", contract_type="TBD",
                     background="", requirements=None, domain_key=None, sector=None,
                     source="google_drive"):
    return {
        "notice_id": notice_id,
        "title": title,
        "agency": agency,
        "agency_abbr": (agency or "")[:48],
        "sector": sector or _sector_from_path(agency),
        "naics": str(naics or ""),
        "set_aside": set_aside,
        "contract_type": contract_type,
        "posted_date": posted_date,
        "due_date": due_date,
        "background": background,
        "requirements": requirements or [],
        "section_L": DEFAULT_SECTION_L,
        "section_M": DEFAULT_SECTION_M,
        "_domain_key": domain_key,
        "_source": source,
    }
