"""Reviewer gate: passes a clean draft, catches injected defects."""
from retrieval import HybridRetriever
from writer import Writer
from reviewer import Reviewer, _inject_defects


def _clean(fixtures, notice):
    draft = Writer(HybridRetriever("local"), provider="template").draft(fixtures["rfps"][notice])
    return draft, fixtures["rfps"][notice]


def test_clean_draft_passes(fixtures):
    notice = fixtures["split"]["held_out"][0]
    draft, rfp = _clean(fixtures, notice)
    res = Reviewer().review(draft, rfp)
    assert res["verdict"] == "pass"
    assert res["coverage_pct"] == 100.0
    assert not [f for f in res["findings"] if f["severity"] == "high"]


def test_defects_trigger_revise(fixtures):
    notice = fixtures["split"]["held_out"][0]
    draft, rfp = _clean(fixtures, notice)
    broken = _inject_defects(draft)
    res = Reviewer().review(broken, rfp)
    assert res["verdict"] == "revise"
    types = {f["type"] for f in res["findings"]}
    assert "compliance" in types          # dropped requirement caught
    assert "grounding" in types           # stripped citations caught
    assert res["coverage_pct"] < 100.0


def test_section_m_factors_assessed(fixtures):
    notice = fixtures["split"]["held_out"][0]
    draft, rfp = _clean(fixtures, notice)
    res = Reviewer().review(draft, rfp)
    assert "Price" in res["section_m"]
    assert res["section_m"]["Price"]["status"] == "deferred_to_pricing_agent"
