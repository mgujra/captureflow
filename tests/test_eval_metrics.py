"""Eval metric functions behave correctly on controlled inputs."""
from run_eval import grounding, non_plagiarism, modernization, ngrams


def test_grounding_all_cited():
    draft = {"sections": {"technical_approach": "We will do X [ch_aaaaaaaaaa]. We will do Y [ch_bbbbbbbbbb].",
                          "exec_summary": "", "management_approach": "", "staffing": "", "past_performance": ""}}
    assert grounding(draft) == 1.0


def test_grounding_uncited_lowers_score():
    draft = {"sections": {"technical_approach": "We will do X [ch_aaaaaaaaaa]. We will do Y with no citation.",
                          "exec_summary": "", "management_approach": "", "staffing": "", "past_performance": ""}}
    assert grounding(draft) == 0.5


def test_non_plagiarism_detects_copying():
    text = "we will ingest both streaming and batch data from at least five source systems using kinesis and glue"
    draft = {"sections": {"technical_approach": text}}
    copied = non_plagiarism(draft, [text])          # identical chunk in corpus
    distinct = non_plagiarism(draft, ["completely different unrelated sentence about gardening tools"])
    assert copied < distinct
    assert distinct >= 0.9


def test_modernization_flags_legacy_and_credits_modern():
    gold = {"tech_stack": ["AWS Glue", "Kinesis streaming"], "legacy_alt": "on-prem Hadoop/HDFS"}
    modern = {"sections": {"technical_approach": "we use kinesis and glue on a lakehouse"}}
    legacy = {"sections": {"technical_approach": "we keep the hadoop cluster and hdfs"}}
    assert modernization(modern, gold) is True
    assert modernization(legacy, gold) is False


def test_ngrams_overlap():
    a = ngrams("one two three four five six seven eight nine")
    assert len(a) >= 1
