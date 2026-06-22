"""Pricing agent: cost model invariants, escalation, PTW, and workbook generation."""
import tempfile
from pathlib import Path
from pricing import PricingAgent, OPTION_YEARS
from generate_corpus import COMPANY


def _model(fixtures, notice=None, write=False, out=None):
    rfp = fixtures["rfps"][notice or list(fixtures["rfps"])[0]]
    return PricingAgent().build(rfp, write_xlsx=write, out_dir=out)


def test_totals_positive_and_escalating(fixtures):
    m = _model(fixtures)
    assert m["total_evaluated_price"] > 0
    years = m["by_year"]
    assert len(years) == OPTION_YEARS + 1
    assert all(years[i + 1]["total"] > years[i]["total"] for i in range(len(years) - 1))  # escalation


def test_clins_match_years(fixtures):
    m = _model(fixtures)
    assert len(m["clins"]) == OPTION_YEARS + 1


def test_rates_only_from_rate_card(fixtures):
    m = _model(fixtures)
    assert m["labor_boe"] and not m["gaps"]
    for ln in m["labor_boe"]:
        assert ln["rate"] == COMPANY["rate_card"][ln["category"]]


def test_ptw_bounded(fixtures):
    m = _model(fixtures)
    assert 0.0 <= m["ptw"]["price_competitiveness"] <= 1.0
    assert "igce" in m["ptw"]


def test_workbook_written(fixtures):
    with tempfile.TemporaryDirectory() as d:
        m = _model(fixtures, write=True, out=d)
        p = Path(m["workbook_path"])
        assert p.exists() and p.suffix == ".xlsx"
        from openpyxl import load_workbook
        wb = load_workbook(p)
        assert {"Cost Buildup", "By Year", "CLIN Summary"} <= set(wb.sheetnames)
