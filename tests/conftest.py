"""Shared pytest setup: import paths + ensure the offline local index exists."""
import sys, subprocess, json
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parent.parent
# graph/agents/etc. before ROOT so `import graph` resolves graph/graph.py (not the dir)
for p in ["", "agents", "pipeline", "data_gen", "eval", "graph"]:
    sys.path.insert(0, str(ROOT / p) if p else str(ROOT))

FIX = ROOT / "data" / "fixtures"
INDEX = ROOT / "data" / "index"


def _ensure_index():
    # safe: load_index dry-run only reads fixtures and writes data/index (never regenerates fixtures)
    if not (INDEX / "past_proposals.jsonl").exists():
        subprocess.run([sys.executable, str(ROOT / "pipeline" / "load_index.py")], check=True)


_ensure_index()


@pytest.fixture(scope="session")
def fixtures():
    return {
        "rfps": {r["notice_id"]: r for r in json.loads((FIX / "rfps.json").read_text())},
        "proposals": {p["notice_id"]: p for p in json.loads((FIX / "proposals.json").read_text())},
        "split": json.loads((FIX / "split.json").read_text()),
        "corpus": [json.loads(l) for l in (FIX / "corpus_chunks.jsonl").read_text().splitlines()],
    }
