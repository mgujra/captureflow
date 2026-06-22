"""Solution Architect: market_tech RAG -> modern stack + BOM, feeding the Writer."""
from retrieval import HybridRetriever
from architect import SolutionArchitect
from writer import Writer


def _bp(fixtures, notice=None):
    rfp = fixtures["rfps"][notice or fixtures["split"]["held_out"][0]]
    return SolutionArchitect(HybridRetriever("local")).build(rfp)


def test_blueprint_has_modern_stack_and_bom(fixtures):
    bp = _bp(fixtures)
    assert bp["recommended_stack"]
    assert bp["bom"] and bp["monthly_odc"] > 0
    assert len(bp["bom"]) == len(bp["recommended_stack"])


def test_legacy_to_modern_mapping(fixtures):
    bp = _bp(fixtures, "EFSC-RFP-001")          # data-engineering, legacy era
    joined = " ".join(bp["recommended_stack"]).lower()
    assert any(t in joined for t in ["glue", "kinesis", "lakehouse", "spark"])
    legacy = " ".join(lm["legacy"] for lm in bp["legacy_to_modern"]).lower()
    assert "hadoop" in legacy                   # Hadoop -> modern is exercised


def test_blueprint_feeds_writer_modernization(fixtures):
    rfp = fixtures["rfps"]["EFSC-RFP-001"]
    bp = _bp(fixtures, "EFSC-RFP-001")
    d = Writer(HybridRetriever("local")).draft(rfp, blueprint=bp)
    ta = d["sections"]["technical_approach"]
    assert "modern" in ta.lower()
    if bp["citation"]:                          # market_tech citation flows into the draft
        assert bp["citation"] in ta
