"""FastAPI backend: run persists opportunities + emits a live agent log."""
import os, tempfile, time, sys
from pathlib import Path

# point the DB at a temp file BEFORE importing the app (avoids touching the real db / FUSE)
os.environ["CAPTUREFLOW_DB"] = os.path.join(tempfile.gettempdir(), "cf_pytest_api.db")
for ext in ("", "-wal", "-shm"):
    p = os.environ["CAPTUREFLOW_DB"] + ext
    if os.path.exists(p):
        os.remove(p)

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
from fastapi.testclient import TestClient
from app import app

client = TestClient(app)


def test_health():
    assert client.get("/health").json()["ok"] is True


def test_run_persists_and_logs_handoffs():
    rid = client.post("/runs", json={}).json()["run_id"]
    time.sleep(2.5)
    opps = client.get("/opportunities").json()
    assert len(opps) > 0
    log = client.get(f"/runs/{rid}/log").json()
    agents = {e["agent"] for e in log}
    kinds = {e["kind"] for e in log}
    assert "Scout" in agents and "Qualifier" in agents
    assert "handoff" in kinds          # supervisor -> agent handoffs are logged


def test_pursue_stops_at_second_gate_then_finalize():
    opps = {o["notice_id"]: o for o in client.get("/opportunities").json()}
    nid = next(n for n, o in opps.items() if o["status"] == "Awaiting bid")
    client.post(f"/opportunities/{nid}/pursue")
    time.sleep(3.5)
    o = client.get(f"/opportunities/{nid}").json()["opportunity"]
    assert o["status"] == "Awaiting pricing"                       # second human gate
    assert any("Pricing" in t["type"] for t in client.get("/todos").json() if t["notice_id"] == nid)
    client.post(f"/opportunities/{nid}/finalize")
    assert client.get(f"/opportunities/{nid}").json()["opportunity"]["status"] == "Submitted"


def test_withdraw_sets_nobid():
    opps = {o["notice_id"]: o for o in client.get("/opportunities").json()}
    nid = next(n for n, o in opps.items() if o["status"] == "Awaiting bid")
    client.post(f"/opportunities/{nid}/withdraw", json={"feedback": "incumbent too entrenched"})
    assert client.get(f"/opportunities/{nid}").json()["opportunity"]["status"] == "No-bid"
