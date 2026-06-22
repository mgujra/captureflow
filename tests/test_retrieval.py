"""HybridRetriever: result shape, metadata filtering, relevance, RRF top_k."""
from retrieval import HybridRetriever


def r():
    return HybridRetriever(mode="local")


def test_returns_results_with_source_ids():
    hits = r().search("data ingestion pipeline streaming", "past_proposals", top_k=5)
    assert hits and all({"id", "text", "metadata", "score"} <= set(h) for h in hits)


def test_top_k_respected():
    hits = r().search("cloud migration devsecops", "past_proposals", top_k=3)
    assert len(hits) <= 3


def test_win_filter_excludes_losses():
    hits = r().search("zero trust", "past_proposals", {"win_loss": "win"}, top_k=10)
    assert all(h["metadata"].get("win_loss") == "win" for h in hits)


def test_section_type_filter():
    hits = r().search("technical approach", "past_proposals",
                      {"section_type": "technical_approach"}, top_k=10)
    assert hits and all(h["metadata"].get("section_type") == "technical_approach" for h in hits)


def test_relevant_domain_ranks_first():
    hits = r().search("real-time data ingestion pipeline data quality",
                      "past_proposals", {"section_type": "technical_approach", "win_loss": "win"}, top_k=3)
    assert hits[0]["metadata"]["tech_domain"] == "data_pipeline"
