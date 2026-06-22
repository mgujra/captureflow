#!/usr/bin/env python3
"""
Build the CaptureFlow vector index (hybrid: dense + sparse) from the fixtures.

Namespaces (one logical store, partitioned -- see CaptureFlow_Design.md sec.6):
  past_proposals    <- corpus_chunks.jsonl (section-typed, held-out excluded)
  past_performance  <- past_performance.json
  market_tech       <- market_tech.json
  boilerplate       <- boilerplate.json

Modes:
  --dry-run  (default) NO network, NO keys. Encodes locally and writes a portable
             local vector store to data/index/ so the next slice (retrieval/Writer)
             can run fully offline. Also writes manifest.json describing the live config.
  --live     Requires OPENAI_API_KEY (dense embeddings) and PINECONE_API_KEY.
             Creates a dense index (cosine, dim 3072) and a sparse index (dotproduct)
             and upserts every record under its namespace.

Encoders:
  Dense  -- live: OpenAI text-embedding-3-large (dim 3072)
            dry-run: deterministic hashed bag-of-tokens vector (dim 256) so lexical
            overlap yields similarity -- enough to test retrieval plumbing offline.
  Sparse -- TF-IDF over the corpus vocabulary (pure-python, deterministic) in both
            modes; in --live these upsert to a Pinecone sparse index.
"""
from __future__ import annotations
import argparse, json, math, re, hashlib, os
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "data" / "fixtures"
INDEX_DIR = ROOT / "data" / "index"

DENSE_INDEX = "captureflow-dense"
SPARSE_INDEX = "captureflow-sparse"
OFFLINE_DIM = 256
LIVE_DIM = 3072  # text-embedding-3-large

STOP = set("the a an and or of to for in on with by is are be this that as at from will shall "
           "we our their it its all into across using use provide deliver each least via".split())

# --------------------------------------------------------------------------- #
# Record assembly                                                             #
# --------------------------------------------------------------------------- #

def load_records():
    """Yield {id, text, namespace, metadata} for every indexable item."""
    recs = []

    # past_proposals -- pre-chunked corpus (held-out already excluded by the generator)
    for line in (FIXTURES / "corpus_chunks.jsonl").read_text().splitlines():
        c = json.loads(line)
        recs.append({"id": c["chunk_id"], "text": c["text"],
                     "namespace": "past_proposals", "metadata": c["metadata"]})

    # past_performance
    for p in json.loads((FIXTURES / "past_performance.json").read_text()):
        recs.append({"id": p["id"], "text": p["summary"], "namespace": "past_performance",
                     "metadata": {"sector": p["sector"], "agency": p["agency_abbr"],
                                  "tech_domain": p["tech_domain"], "contract_value_m": p["contract_value_m"],
                                  "cpars_rating": p["cpars_rating"]}})

    # market_tech
    for m in json.loads((FIXTURES / "market_tech.json").read_text()):
        text = f"Legacy: {m['legacy']}. Modern: {', '.join(m['modern'])}. {m['tradeoffs']}"
        recs.append({"id": m["id"], "text": text, "namespace": "market_tech",
                     "metadata": {"tech_domain": m["tech_domain"], "legacy": m["legacy"]}})

    # boilerplate
    for b in json.loads((FIXTURES / "boilerplate.json").read_text()):
        recs.append({"id": b["id"], "text": b["text"], "namespace": "boilerplate",
                     "metadata": {"topic": b["topic"]}})
    return recs


def tokenize(text: str):
    return [t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in STOP and len(t) > 2]

# --------------------------------------------------------------------------- #
# Sparse encoder (BM25 as sparse vectors, deterministic)                        #
# --------------------------------------------------------------------------- #

class BM25Encoder:
    """BM25 expressed as sparse vectors via the dot-product decomposition.

    BM25(q,d) = sum_t IDF(t) * ( tf*(k1+1) ) / ( tf + k1*(1 - b + b*|d|/avgdl) )

    We split that across two sparse vectors so a dotproduct index reproduces it:
      encode_document -> the TF-saturation + length-normalization weight (per doc)
      encode_query    -> IDF(t) per query term
    Then dot(doc_vec, query_vec) == the BM25 score. Deterministic, offline-friendly.
    """
    def __init__(self, corpus_texts, k1=1.5, b=0.75):
        self.k1, self.b = k1, b
        docs = [tokenize(t) for t in corpus_texts]
        df = Counter()
        for toks in docs:
            df.update(set(toks))
        self.N = len(docs)
        self.avgdl = (sum(len(d) for d in docs) / self.N) if self.N else 0.0
        self.vocab = {term: i for i, term in enumerate(sorted(df))}
        # nonnegative BM25 idf (Robertson/Sparck-Jones with +1 smoothing)
        self.idf = {t: math.log(1 + (self.N - df[t] + 0.5) / (df[t] + 0.5)) for t in df}

    def encode_document(self, text):
        toks = tokenize(text)
        dl = len(toks)
        idx, val = [], []
        for term, f in Counter(toks).items():
            if term not in self.vocab:
                continue
            denom = f + self.k1 * (1 - self.b + self.b * dl / (self.avgdl or 1))
            w = (f * (self.k1 + 1)) / (denom or 1)
            idx.append(self.vocab[term]); val.append(round(w, 5))
        return {"indices": idx, "values": val}

    def encode_query(self, text):
        idx, val = [], []
        for term in dict.fromkeys(tokenize(text)):   # unique terms, order preserved
            if term in self.vocab:
                idx.append(self.vocab[term]); val.append(round(self.idf[term], 5))
        return {"indices": idx, "values": val}

# --------------------------------------------------------------------------- #
# Dense encoders                                                               #
# --------------------------------------------------------------------------- #

def dense_offline(text, dim=OFFLINE_DIM):
    """Deterministic hashed bag-of-tokens embedding; L2-normalized."""
    vec = [0.0] * dim
    for tok in tokenize(text):
        h = int(hashlib.sha1(tok.encode()).hexdigest(), 16)
        vec[h % dim] += 1.0
        vec[(h // dim) % dim] += 0.5  # second bucket reduces collisions
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [round(v / norm, 6) for v in vec]


def dense_openai(texts, client, model="text-embedding-3-large", batch=64):
    out = []
    for i in range(0, len(texts), batch):
        chunk = texts[i:i + batch]
        resp = client.embeddings.create(model=model, input=chunk)
        out.extend(d.embedding for d in resp.data)
    return out

# --------------------------------------------------------------------------- #
# Writers                                                                      #
# --------------------------------------------------------------------------- #

def write_local_store(records, sparse_enc):
    INDEX_DIR.mkdir(parents=True, exist_ok=True)
    by_ns = defaultdict(list)
    for r in records:
        by_ns[r["namespace"]].append(r)

    ns_counts = {}
    for ns, recs in by_ns.items():
        with (INDEX_DIR / f"{ns}.jsonl").open("w") as f:
            for r in recs:
                rec = {
                    "id": r["id"], "text": r["text"], "metadata": r["metadata"],
                    "dense": dense_offline(r["text"]),
                    "sparse": sparse_enc.encode_document(r["text"]),
                }
                f.write(json.dumps(rec) + "\n")
        ns_counts[ns] = len(recs)

    (INDEX_DIR / "sparse_vocab.json").write_text(json.dumps(sparse_enc.vocab))
    manifest = {
        "mode": "dry-run (local store)",
        "namespaces": ns_counts,
        "total_records": sum(ns_counts.values()),
        "dense": {"offline_dim": OFFLINE_DIM, "live_model": "text-embedding-3-large", "live_dim": LIVE_DIM, "metric": "cosine"},
        "sparse": {"encoder": "bm25 (k1=1.5, b=0.75)", "vocab_size": len(sparse_enc.vocab), "metric": "dotproduct"},
        "live_indexes": {"dense": DENSE_INDEX, "sparse": SPARSE_INDEX},
    }
    (INDEX_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2))
    return manifest


def upsert_live(records, sparse_enc, sparse_only=False):
    from openai import OpenAI
    from pinecone import Pinecone, ServerlessSpec
    oai = OpenAI()
    pc = Pinecone(api_key=os.environ["PINECONE_API_KEY"])

    import time
    existing = pc.list_indexes().names()
    if DENSE_INDEX not in existing:
        print(f"  creating dense index {DENSE_INDEX} (dim {LIVE_DIM}, cosine)...")
        pc.create_index(DENSE_INDEX, dimension=LIVE_DIM, metric="cosine",
                        spec=ServerlessSpec(cloud="aws", region="us-east-1"))
    if SPARSE_INDEX not in existing:
        print(f"  creating sparse index {SPARSE_INDEX} (dotproduct)...")
        pc.create_index(SPARSE_INDEX, metric="dotproduct", vector_type="sparse",
                        spec=ServerlessSpec(cloud="aws", region="us-east-1"))
    for name in (DENSE_INDEX, SPARSE_INDEX):          # wait until ready before upserting
        while not pc.describe_index(name).status["ready"]:
            time.sleep(1)
    print(f"  indexes ready: {DENSE_INDEX}, {SPARSE_INDEX}")
    dense_ix, sparse_ix = pc.Index(DENSE_INDEX), pc.Index(SPARSE_INDEX)

    by_ns = defaultdict(list)
    for r in records:
        by_ns[r["namespace"]].append(r)

    counts = {}
    for ns, recs in by_ns.items():
        if not sparse_only:
            embs = dense_openai([r["text"] for r in recs], oai)
            dense_ix.upsert(namespace=ns, vectors=[
                {"id": r["id"], "values": e, "metadata": {**r["metadata"], "text": r["text"]}}
                for r, e in zip(recs, embs)])
        sparse_ix.upsert(namespace=ns, vectors=[
            {"id": r["id"], "sparse_values": sparse_enc.encode_document(r["text"]),
             "metadata": {**r["metadata"], "text": r["text"]}}
            for r in recs])
        counts[ns] = len(recs)
    return counts

# --------------------------------------------------------------------------- #
# Main                                                                         #
# --------------------------------------------------------------------------- #

def main():
    ap = argparse.ArgumentParser(description="Load CaptureFlow hybrid index (dense + sparse).")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--dry-run", action="store_true", help="offline: write local store (default)")
    g.add_argument("--live", action="store_true", help="upsert to Pinecone (needs keys)")
    ap.add_argument("--sparse-only", action="store_true",
                    help="live: re-upsert only sparse vectors (skip dense re-embedding to save cost)")
    args = ap.parse_args()
    live = args.live

    records = load_records()
    sparse_enc = BM25Encoder([r["text"] for r in records])

    if live:
        counts = upsert_live(records, sparse_enc, sparse_only=args.sparse_only)
        mode = "SPARSE-ONLY" if args.sparse_only else "dense+sparse"
        print(f"[load_index] LIVE upsert to Pinecone ({mode}: {DENSE_INDEX} + {SPARSE_INDEX})")
        print(f"  namespaces: {counts}  total: {sum(counts.values())}")
    else:
        manifest = write_local_store(records, sparse_enc)
        print(f"[load_index] DRY-RUN local store -> {INDEX_DIR}")
        print(f"  namespaces: {manifest['namespaces']}  total: {manifest['total_records']}")
        print(f"  sparse vocab size: {manifest['sparse']['vocab_size']}  | offline dense dim: {OFFLINE_DIM}")
        print(f"  wrote: " + ", ".join(p.name for p in sorted(INDEX_DIR.glob('*'))))
        print("  -> run with --live (and OPENAI_API_KEY + PINECONE_API_KEY) to upsert to Pinecone")


if __name__ == "__main__":
    main()
