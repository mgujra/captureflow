"""docx exporter: produces a valid Section-L-structured Word doc with citations stripped."""
import re, tempfile
from pathlib import Path
from retrieval import HybridRetriever
from writer import Writer
from pricing import PricingAgent
import export_docx


def _build(fixtures, notice, out):
    rfp = fixtures["rfps"][notice]
    draft = Writer(HybridRetriever("local"), provider="template").draft(rfp)
    pm = PricingAgent().build(rfp, write_xlsx=False)
    return export_docx.build(notice, draft, rfp, pm, out_dir=out)


def test_export_creates_valid_docx(fixtures):
    from docx import Document
    notice = fixtures["split"]["held_out"][0]
    with tempfile.TemporaryDirectory() as d:
        path = _build(fixtures, notice, d)
        assert Path(path).exists() and path.endswith(".docx")
        doc = Document(path)
        heads = [p.text for p in doc.paragraphs if p.style.name.startswith("Heading")]
        assert "Volume I - Technical" in heads
        assert "Technical Approach" in heads
        assert "Compliance Matrix" in heads


def test_no_citation_markers_in_output(fixtures):
    from docx import Document
    notice = fixtures["split"]["held_out"][0]
    with tempfile.TemporaryDirectory() as d:
        path = _build(fixtures, notice, d)
        text = " ".join(p.text for p in Document(path).paragraphs)
        assert not re.search(r"\[(?:ch|pp|bp|mt)_", text)


def test_compliance_matrix_covers_all_requirements(fixtures):
    from docx import Document
    notice = fixtures["split"]["held_out"][0]
    with tempfile.TemporaryDirectory() as d:
        path = _build(fixtures, notice, d)
        doc = Document(path)
        n_reqs = len(fixtures["rfps"][notice]["requirements"])
        assert len(doc.tables[0].rows) == n_reqs + 1   # header + one row per requirement
