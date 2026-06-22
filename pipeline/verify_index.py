#!/usr/bin/env python3
"""
Verify the CaptureFlow index is correctly populated.

Checks:
  1. Namespace vector counts match the fixtures (dense and sparse).
  2. Dense dimension is correct.
  3. A sample hybrid query returns sensible, win-filtered results.

Modes (auto-detected):
  live  -> if PINECONE_API_KEY is set, inspect the real Pinecone indexes.
  local -> otherwise verify the dry-run store in data/index/.

Usage:
  python3 pipeline/verify_index.py            # auto
  python3 pipeline/verify_index.py --local    # force local store check
"""
from __future__ import annotations
import argparse, json, math, os
from collections import Counter
from pathlib import Path

from load_index import (load_records, dense_offline, BM25Encoder,
                        DENSE_INDEX, SPARSE_INDEX, INDEX_DIR, LIVE_DIM)

QUERY = "zero trust least privilege continuous authentication identity microsegmentation"
TOPK = 3


def expected_counts():
    c = Counter(r["namespace"] for r in load_records())
    return dict(c)


def ok(label, cond):
    print(f"  [{'PASS' if cond else 'FAIL'}] {label}")
    return cond


def verify_local(records, sparse_enc, expected):
    print("[verify_index] mode=LOCAL (dry-run store)\n")
    allgood = True
    counts = {}
    for ns in expected:
        rows = [json.loads(l) for l in (INDEX_DIR / f"{ns}.jsonl").read_text().splitlines()]
        counts[ns] = len(rows)
        dims = {len(r["dense"]) for r in rows}
        empty_sparse = sum(1 for r in rows if not r["sparse"]["indices"])
        allgood &= ok(f"{ns}: count {len(rows)} == expected {expected[ns]}", len(rows) == expected[ns])
        allgood &= ok(f"{ns}: uniform dense dim {dims}", len(dims) == 1)
        allgood &= ok(f"{ns}: no empty sparse vectors ({empty_sparse} empty)", empty_sparse == 0)

    # sample query against past_proposals, win-only
    qd = dense_offline(QUERY)
    rows = [json.loads(l) for l in (INDEX_DIR / "past_proposals.jsonl").read_text().splitlines()]
    wins = [r for r in rows if r["metadata"].get("win_loss") == "win"]
    cos = lambda a, b: sum(x * y for x, y in zip(a, b))
    ranked = sorted(wins, key=lambda r: cos(qd, r["dense"]), reverse=True)[:TOPK]
    print("\n  sample query (win-only) top results:")
    for r in ranked:
        m = r["metadata"]
        print(f"    {m.get('tech_domain'):14} {m.get('section_type'):18} score={cos(qd,r['dense']):.3f}  {r['text'][:60]}")
    allgood &= ok("top result is cybersecurity (relevant to zero-trust query)",
                  ranked and ranked[0]["metadata"].get("tech_domain") == "cybersecurity")
    return allgood


def verify_live(records, sparse_enc, expected):
    print("[verify_index] mode=LIVE (Pinecone)\n")
    from openai import OpenAI
    from pinecone import Pinecone
    pc = Pinecone(api_key=os.environ["PINECONE_API_KEY"])
    oai = OpenAI()
    allgood = True

    # preflight: do the indexes even exist in this project?
    existing = pc.list_indexes().names()
    missing = [n for n in (DENSE_INDEX, SPARSE_INDEX) if n not in existing]
    if missing:
        print(f"  indexes present in your project: {existing or '[]'}")
        print(f"  MISSING: {missing}")
        print("  -> The index has not been created/populated. Run the LIVE loader first:")
        print("       python3 pipeline/load_index.py --live")
        print("     (the default loader runs --dry-run and only writes the local store)")
        return False

    # dimension
    dinfo = pc.describe_index(DENSE_INDEX)
    allgood &= ok(f"dense index dimension {dinfo.dimension} == {LIVE_DIM}", dinfo.dimension == LIVE_DIM)

    dense_ix, sparse_ix = pc.Index(DENSE_INDEX), pc.Index(SPARSE_INDEX)
    dstats = dense_ix.describe_index_stats().get("namespaces", {})
    sstats = sparse_ix.describe_index_stats().get("namespaces", {})
    for ns, exp in expected.items():
        dc = dstats.get(ns, {}).get("vector_count", 0)
        sc = sstats.get(ns, {}).get("vector_count", 0)
        allgood &= ok(f"{ns}: dense {dc} == {exp}", dc == exp)
        allgood &= ok(f"{ns}: sparse {sc} == {exp}", sc == exp)

    # sample hybrid query
    qvec = oai.embeddings.create(model="text-embedding-3-large", input=[QUERY]).data[0].embedding
    dres = dense_ix.query(namespace="past_proposals", vector=qvec, top_k=TOPK,
                          filter={"win_loss": "win"}, include_metadata=True)
    print("\n  dense query (win-only) top results:")
    top_domain = None
    for m in dres["matches"]:
        md = m["metadata"]
        top_domain = top_domain or md.get("tech_domain")
        print(f"    {md.get('tech_domain'):14} {md.get('section_type'):18} score={m['score']:.3f}  {md.get('text','')[:55]}")
    allgood &= ok("top dense result is cybersecurity", top_domain == "cybersecurity")

    sq = sparse_enc.encode_query(QUERY)
    sres = sparse_ix.query(namespace="past_proposals", sparse_vector=sq, top_k=TOPK, include_metadata=True)
    print("\n  sparse query top results:")
    for m in sres["matches"]:
        md = m["metadata"]
        print(f"    {md.get('tech_domain'):14} {md.get('section_type'):18} score={m['score']:.3f}  {md.get('text','')[:55]}")
    allgood &= ok("sparse query returned matches", len(sres["matches"]) > 0)
    return allgood


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--local", action="store_true", help="force local-store verification")
    args = ap.parse_args()

    records = load_records()
    sparse_enc = BM25Encoder([r["text"] for r in records])
    expected = expected_counts()
    print(f"expected counts from fixtures: {expected}  (total {sum(expected.values())})\n")

    live = (not args.local) and bool(os.environ.get("PINECONE_API_KEY"))
    allgood = verify_live(records, sparse_enc, expected) if live else verify_local(records, sparse_enc, expected)

    print("\n" + ("ALL CHECKS PASSED ✅" if allgood else "SOME CHECKS FAILED ❌"))
    raise SystemExit(0 if allgood else 1)


if __name__ == "__main__":
    main()
