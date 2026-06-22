"""Live-path components, validated OFFLINE (no SAM.gov / no LLM):
normalize() parsing, enrich() fallbacks, and a real-shaped opportunity flowing through the graph."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
from sam_client import normalize, _sector_from_path
from enrich import classify_domain, enrich

SAMPLE = {
    "noticeId": "abc123",
    "title": "Enterprise Data Lake and Analytics Modernization",
    "fullParentPathName": "DEPARTMENT OF DEFENSE.DEPT OF THE ARMY.ARMY CONTRACTING COMMAND",
    "type": "Solicitation", "typeOfSetAsideDescription": "None",
    "naicsCode": "541512", "postedDate": "2026-06-10",
    "responseDeadLine": "2026-07-15T17:00:00-04:00",
    "description": "https://api.sam.gov/desc", "uiLink": "https://sam.gov/opp/abc123",
}


def test_normalize_maps_fields():
    o = normalize(SAMPLE)
    assert o["notice_id"] == "abc123"
    assert o["sector"] == "defense"
    assert o["naics"] == "541512"
    assert o["due_date"] == "2026-07-15"
    assert o["agency_abbr"]


def test_sector_mapping():
    assert _sector_from_path("DEPARTMENT OF VETERANS AFFAIRS") == "civil"
    assert _sector_from_path("NATIONAL GEOSPATIAL-INTELLIGENCE AGENCY") == "national_security"
    assert _sector_from_path("DEPARTMENT OF THE NAVY") == "defense"


def test_enrich_fallback_classifies_and_extracts():
    o = normalize(SAMPLE)
    o["background"] = "The contractor shall build a data pipeline. The system must ingest streaming data."
    enrich(o)                                  # template provider (offline)
    assert o["_domain_key"] == "data_engineering"
    assert len(o["requirements"]) >= 1


def test_real_shaped_opportunity_runs_through_graph():
    import graph
    o = normalize(SAMPLE)
    o["background"] = "The contractor shall ingest data and must provide a governed catalog."
    enrich(o)
    s = {"opportunities": [o]}
    s.update(graph.sector_router(s))
    s.update(graph.qualifier(s))
    assert s["ranked"][0]["pwin"] > 0
    pg = graph.build_pursuit_graph()
    st = pg.invoke({"notice_id": o["notice_id"], "rfp": o, "revision_count": 0, "max_revisions": 2},
                   {"configurable": {"thread_id": "t-live"}})
    assert st["package"]["verdict"] in ("pass", "revise")
    assert st["price_model"]["total_evaluated_price"] > 0
