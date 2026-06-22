"""BM25 sparse encoder: vocab, IDF non-negativity, and dot-product ranking."""
from load_index import BM25Encoder

CORPUS = [
    "zero trust microsegmentation continuous authentication identity",
    "data pipeline ingestion streaming kinesis glue spark lakehouse",
    "agile management risk staffing delivery sprints",
    "geospatial imagery detection analysis products",
]


def enc():
    return BM25Encoder(CORPUS)


def test_vocab_and_idf_nonnegative():
    e = enc()
    assert len(e.vocab) > 0
    assert all(v >= 0 for v in e.idf.values())


def test_doc_and_query_shapes():
    e = enc()
    d = e.encode_document(CORPUS[0])
    q = e.encode_query("zero trust identity")
    assert len(d["indices"]) == len(d["values"]) > 0
    assert len(q["indices"]) == len(q["values"]) > 0


def _dot(q, d):
    dv = dict(zip(d["indices"], d["values"]))
    return sum(w * dv.get(i, 0.0) for i, w in zip(q["indices"], q["values"]))


def test_relevant_doc_scores_highest():
    e = enc()
    q = e.encode_query("zero trust identity authentication")
    scores = [_dot(q, e.encode_document(doc)) for doc in CORPUS]
    assert scores[0] == max(scores)          # the zero-trust doc wins
    assert scores[0] > 0


def test_unrelated_query_scores_zero():
    e = enc()
    q = e.encode_query("quantum teleportation unicorn")  # none in vocab
    assert _dot(q, e.encode_document(CORPUS[0])) == 0
