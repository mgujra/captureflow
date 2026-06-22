#!/usr/bin/env python3
"""
HybridRetriever -- dense + BM25 (sparse) retrieval fused with Reciprocal Rank Fusion.

Two backends, identical interface:
  mode="local"  reads the dry-run store in data/index/ (no keys, fully offline)
  mode="live"   queries the Pinecone dense + sparse indexes (needs keys)

Query encoding mirrors the loader: dense via the same encoder used at index time,
sparse via BM25Encoder.encode_query (IDF side). Results are merged with RRF -- the
cascading-retrieval pattern (combine dense + sparse, then take the top).
"""
from __future__ import annotations
import sys, json, os
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
from load_index import (load_records, dense_offline, BM25Encoder,
                        INDEX_DIR, DENSE_INDEX, SPARSE_INDEX)
try:
    from events import emit          # live log (no-op outside a run)
except Exception:
    def emit(*a, **k):
        return None


def _cos(a, b):
    return sum(x * y for x, y in zip(a, b))


def _dot_sparse(q, d):
    dv = dict(zip(d["indices"], d["values"]))
    return sum(w * dv.get(i, 0.0) for i, w in zip(q["indices"], q["values"]))


def _match(meta, filt):
    return all(meta.get(k) == v for k, v in (filt or {}).items())


class HybridRetriever:
    def __init__(self, mode="local"):
        self.mode = mode
        self._records = load_records()
        self._bm25 = BM25Encoder([r["text"] for r in self._records])
        if mode == "local":
            self._store = {}
            for f in INDEX_DIR.glob("*.jsonl"):
                self._store[f.stem] = [json.loads(l) for l in f.read_text().splitlines()]
        elif mode == "live":
            from openai import OpenAI
            from pinecone import Pinecone
            self._oai = OpenAI()
            pc = Pinecone(api_key=os.environ["PINECONE_API_KEY"])
            self._dense = pc.Index(DENSE_INDEX)
            self._sparse = pc.Index(SPARSE_INDEX)
        else:
            raise ValueError("mode must be 'local' or 'live'")

    def _query_vectors(self, query):
        sparse = self._bm25.encode_query(query)
        if self.mode == "local":
            return dense_offline(query), sparse
        emb = self._oai.embeddings.create(model="text-embedding-3-large", input=[query])
        return emb.data[0].embedding, sparse

    def search(self, query, namespace, filt=None, top_k=5, rrf_k=60):
        """Return [{id, text, metadata, score}] fused from dense + sparse."""
        emit("Retriever", "pinecone", f"{self.mode} hybrid search · ns={namespace} · k={top_k}"
             + (f" · filter={filt}" if filt else ""))
        qd, qs = self._query_vectors(query)
        if self.mode == "local":
            recs = [r for r in self._store.get(namespace, []) if _match(r["metadata"], filt)]
            dense_rank = sorted(recs, key=lambda r: _cos(qd, r["dense"]), reverse=True)
            sparse_rank = sorted(recs, key=lambda r: _dot_sparse(qs, r["sparse"]), reverse=True)
            return self._rrf(dense_rank, sparse_rank, top_k, rrf_k)
        # live
        dr = self._dense.query(namespace=namespace, vector=qd, top_k=top_k * 3,
                               filter=filt, include_metadata=True)["matches"]
        sr = self._sparse.query(namespace=namespace, sparse_vector=qs, top_k=top_k * 3,
                                filter=filt, include_metadata=True)["matches"]
        norm = lambda ms: [{"id": m["id"], "text": m["metadata"].get("text", ""),
                            "metadata": m["metadata"]} for m in ms]
        return self._rrf(norm(dr), norm(sr), top_k, rrf_k)

    @staticmethod
    def _rrf(list_a, list_b, top_k, k):
        scores, lookup = {}, {}
        for lst in (list_a, list_b):
            for rank, r in enumerate(lst):
                rid = r["id"]
                lookup[rid] = r
                scores[rid] = scores.get(rid, 0.0) + 1.0 / (k + rank + 1)
        ranked = sorted(scores, key=scores.get, reverse=True)[:top_k]
        return [{"id": rid, "text": lookup[rid]["text"],
                 "metadata": lookup[rid]["metadata"], "score": round(scores[rid], 5)}
                for rid in ranked]


if __name__ == "__main__":
    r = HybridRetriever(mode="local")
    hits = r.search("real-time data ingestion pipeline data quality",
                    "past_proposals", {"section_type": "technical_approach", "win_loss": "win"}, top_k=3)
    for h in hits:
        print(f"{h['score']:.4f}  {h['metadata'].get('tech_domain'):14} {h['id']}  {h['text'][:60]}")
