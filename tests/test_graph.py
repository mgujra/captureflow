"""LangGraph: portfolio interrupt/resume and pursuit pass-through."""
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command
from graph import (build_portfolio_graph, build_pursuit_graph,
                   sector_router, qualifier, DEPT_TO_SECTOR)


def test_portfolio_pauses_at_bid_gate():
    app = build_portfolio_graph(MemorySaver())
    cfg = {"configurable": {"thread_id": "test-pf-1"}}
    s = app.invoke({"search_params": {}}, cfg)
    assert "__interrupt__" in s
    ranked = s["__interrupt__"][0].value["ranked"]
    assert len(ranked) > 0
    assert all(0.0 <= r["pwin"] <= 1.0 for r in ranked)
    # ranked descending by pwin
    assert all(ranked[i]["pwin"] >= ranked[i + 1]["pwin"] for i in range(len(ranked) - 1))


def test_portfolio_resume_selects_bids():
    app = build_portfolio_graph(MemorySaver())
    cfg = {"configurable": {"thread_id": "test-pf-2"}}
    s = app.invoke({"search_params": {}}, cfg)
    ranked = s["__interrupt__"][0].value["ranked"]
    decisions = {r["notice_id"]: "no_bid" for r in ranked}
    decisions[ranked[0]["notice_id"]] = "bid"
    final = app.invoke(Command(resume=decisions), cfg)
    assert final["selected"] == [ranked[0]["notice_id"]]


def test_pwin_factors_are_real_signals(fixtures):
    from graph import _pwin, FACTORS
    opp = {**fixtures["rfps"]["EFSC-RFP-001"], "sector": "civil"}
    pwin, f = _pwin(opp)
    assert set(f.keys()) == set(FACTORS)
    assert all(0.0 <= v <= 1.0 for v in f.values())
    assert f["naics_fit"] in (1.0, 0.35)                 # derived from the company NAICS list
    assert 0.0 <= pwin <= 1.0


def test_sector_router_deterministic():
    opp = {"agency": "Department of the Navy", "agency_abbr": "U.S. Navy", "sector": "civil"}
    out = sector_router({"opportunities": [opp]})["opportunities"][0]
    assert out["sector"] == "defense"          # Navy -> defense regardless of stale tag
    assert "security_baseline" in out


def test_pursuit_produces_ready_package(fixtures):
    notice = fixtures["split"]["corpus"][0]     # any corpus RFP
    pg = build_pursuit_graph()
    st = pg.invoke({"notice_id": notice, "rfp": fixtures["rfps"][notice],
                    "revision_count": 0, "max_revisions": 2},
                   {"configurable": {"thread_id": f"test-pursuit-{notice}"}})
    pkg = st["package"]
    assert pkg["verdict"] == "pass"
    assert pkg["coverage_pct"] == 100.0
    assert pkg["status"] == "ready_for_final_review"
    assert pkg["total_evaluated_price"] > 0          # pricing wired in
    assert 0.0 <= pkg["price_competitiveness"] <= 1.0


def test_pursuit_audit_trail_records_agents(fixtures):
    notice = fixtures["split"]["corpus"][0]
    pg = build_pursuit_graph()
    st = pg.invoke({"notice_id": notice, "rfp": fixtures["rfps"][notice],
                    "revision_count": 0, "max_revisions": 2},
                   {"configurable": {"thread_id": f"test-audit-{notice}"}})
    agents = [a["agent"] for a in st["actions"]]
    assert {"Analyst", "Solution Architect", "Writer", "Reviewer", "Pricing", "Package"} <= set(agents)
