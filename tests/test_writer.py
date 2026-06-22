"""Writer + retrieval loop: full sections, coverage, grounding, and NO held-out leakage."""
import re
from retrieval import HybridRetriever
from writer import Writer, ground, SECTION_PLAN

CITE = re.compile(r"\[(?:ch|pp|bp|mt)_[0-9a-f]+\]")


def _draft(fixtures, notice):
    return Writer(HybridRetriever("local"), provider="template").draft(fixtures["rfps"][notice])


def test_ground_helper_cites_every_sentence():
    g = ground("First claim. Second claim.", "ch_abc")
    assert g.count("[ch_abc]") == 2


def test_all_sections_present(fixtures):
    d = _draft(fixtures, fixtures["split"]["held_out"][0])
    for s in SECTION_PLAN:
        assert s in d["sections"] and d["sections"][s]


def test_full_compliance_and_addresses_every_requirement(fixtures):
    notice = fixtures["split"]["held_out"][0]
    d = _draft(fixtures, notice)
    assert d["compliance"]["coverage_pct"] == 100.0
    assert not d["compliance"]["gaps"]


def test_technical_approach_is_grounded(fixtures):
    d = _draft(fixtures, fixtures["split"]["held_out"][0])
    assert CITE.search(d["sections"]["technical_approach"])


def test_no_holdout_leakage(fixtures):
    """A held-out RFP must be drafted from OTHER proposals, never its own (hidden) one."""
    notice = fixtures["split"]["held_out"][0]
    d = _draft(fixtures, notice)
    cc = {c["chunk_id"]: c for c in fixtures["corpus"]}
    cited = [cid for v in d["citations"].values() for cid in v]
    leaks = [c for c in cited if c in cc and cc[c]["notice_id"] == notice]
    assert leaks == []
    # and at least some citations resolve to real corpus chunks
    assert any(c in cc for c in cited)
