#!/usr/bin/env python3
"""
CaptureFlow backend (FastAPI).

Lets the user drive the agents and watch them interact live:
  POST /runs                      kick off the supervisor: intake -> triage (persists opps)
  POST /opportunities/{id}/pursue run the pursuit pipeline for one opportunity (live agent logs)
  GET  /runs/{run_id}/stream      Server-Sent Events: live agent activity log
  POST /opportunities/{id}/email  email the proposal docs via the Email agent (MCP/outbox)
  GET  /opportunities, /opportunities/{id}, /todos, /artifacts/{file}

Runs offline (template agents, SQLite). Set CAPTUREFLOW_DB to a local path.
"""
from __future__ import annotations
import sys, json, uuid, queue, threading
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse, FileResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "data" / "fixtures"
for p in ["server", "graph", "agents", "data_gen", "pipeline"]:
    sys.path.insert(0, str(ROOT / p))

from db import connect, ensure_schema
from events import EventBus, active_bus, get_bus
from graph import scout, sector_router, qualifier, build_pursuit_graph, get_config, CONFIG_PATH
from email_agent import EmailAgent, artifacts_for
from enrich import enrich
import export_docx

LIVE_OPPS = ROOT / "data" / "live" / "opportunities.json"
SNAP = ROOT / "web" / "data" / "snapshot.json"

app = FastAPI(title="CaptureFlow API")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
ensure_schema()   # idempotent; ensures tables exist for tests and any startup path


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# --------------------------------------------------------------------------- #
# persistence helpers                                                          #
# --------------------------------------------------------------------------- #
def _rfps():
    # synthetic fixtures + the real Drive-ingested RFPs (live takes precedence), so Pursue/
    # Withdraw/Finalize/Revise/Email work for every opportunity shown on the dashboard.
    rfps = {r["notice_id"]: r for r in json.loads((FIX / "rfps.json").read_text())}
    if LIVE_OPPS.exists():
        for o in json.loads(LIVE_OPPS.read_text()):
            rfps[o["notice_id"]] = o
    return rfps


def persist_triage(ranked, rfps):
    con = connect()
    for r in ranked:
        nid = r["notice_id"]
        rec = r["recommendation"]
        # status follows the recommendation: bid -> awaiting your decision; below threshold -> triaged
        if rec == "no_bid_ineligible":
            status, action = "No-bid", 0
        elif rec == "bid":
            status, action = "Awaiting bid", 1
            con.execute("INSERT OR REPLACE INTO todo (id,notice_id,title,type,state,created_at,pwin) "
                        "VALUES (?,?,?,?,?,?,?)",
                        (f"todo-{nid}", nid, r["title"], "Bid / no-bid decision", "pending", _now(), r["pwin"]))
        else:
            status, action = "Triaged", 0   # 'review' or 'no_bid' (below the recommend-to-bid threshold)
        rfp = rfps[nid]
        con.execute("""INSERT OR REPLACE INTO opportunity
            (notice_id,title,agency,agency_abbr,sector,naics,set_aside,contract_type,posted_date,
             due_date,description,pwin,recommendation,status,action_needed,security_baseline,
             first_seen,last_seen,pursuit_thread_id)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (nid, r["title"], rfp["agency"], r["agency"], r["sector"], rfp["naics"], rfp["set_aside"],
             rfp["contract_type"], rfp["posted_date"], r["due_date"], rfp["background"], r["pwin"],
             rec, status, action, r.get("security_baseline", ""), _now(), _now(), None))
    con.commit(); con.close()


def set_status(nid, status, action=0):
    con = connect()
    con.execute("UPDATE opportunity SET status=?, action_needed=?, last_seen=? WHERE notice_id=?",
                (status, action, _now(), nid))
    con.commit(); con.close()


def resolve_todos(nid, type_substr=None):
    con = connect()
    if type_substr:
        con.execute("UPDATE todo SET state='resolved', resolved_at=? WHERE notice_id=? AND state='pending' AND type LIKE ?",
                    (_now(), nid, f"%{type_substr}%"))
    else:
        con.execute("UPDATE todo SET state='resolved', resolved_at=? WHERE notice_id=? AND state='pending'", (_now(), nid))
    con.commit(); con.close()


def create_todo(nid, title, ttype, pwin=None):
    con = connect()
    con.execute("INSERT OR REPLACE INTO todo (id,notice_id,title,type,state,created_at,pwin) VALUES (?,?,?,?,?,?,?)",
                (f"todo-{nid}-{ttype.split()[0].lower()}", nid, title, ttype, "pending", _now(), pwin))
    con.commit(); con.close()


def capture_feedback(nid, action, text):
    con = connect()
    con.execute("INSERT INTO feedback (notice_id,action,text,created_at) VALUES (?,?,?,?)",
                (nid, action, text or "", _now()))
    con.commit(); con.close()


def log_action(nid, agent, kind, message):
    rid = f"action-{uuid.uuid4().hex[:8]}"
    con = connect()
    con.execute("INSERT INTO run_log (run_id,seq,ts,agent,kind,message,notice_id) VALUES (?,?,?,?,?,?,?)",
                (rid, 1, _now(), agent, kind, message, nid))
    con.commit(); con.close()


def set_run(run_id, kind, status, notice_id=None):
    con = connect()
    con.execute("INSERT OR REPLACE INTO run (run_id,kind,notice_id,status,started_at,finished_at,params_json) "
                "VALUES (?,?,?,?,COALESCE((SELECT started_at FROM run WHERE run_id=?),?),?,?)",
                (run_id, kind, notice_id, status, run_id, _now(),
                 _now() if status in ("done", "error") else None, "{}"))
    con.commit(); con.close()


def _ensure_opp(nid):
    """Make sure an opportunity row exists before we update its status. Pursue/Withdraw/etc.
    use UPDATE ... WHERE notice_id=?, which silently does nothing if the row was never
    ingested (e.g. the user pursued before running Synchronize). Insert it from the RFP."""
    con = connect()
    exists = con.execute("SELECT 1 FROM opportunity WHERE notice_id=?", (nid,)).fetchone()
    con.close()
    if exists:
        return
    rfp = _rfps().get(nid)
    if not rfp:
        return
    con = connect()
    con.execute("""INSERT OR IGNORE INTO opportunity
        (notice_id,title,agency,agency_abbr,sector,naics,set_aside,contract_type,posted_date,
         due_date,description,pwin,recommendation,status,action_needed,security_baseline,
         first_seen,last_seen,pursuit_thread_id)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (nid, rfp.get("title", nid), rfp.get("agency", ""), rfp.get("agency_abbr", ""),
         rfp.get("sector", "civil"), rfp.get("naics", ""), rfp.get("set_aside", ""),
         rfp.get("contract_type", ""), rfp.get("posted_date", ""), rfp.get("due_date", ""),
         rfp.get("background", ""), 0.0, "review", "Triaged", 0, "", _now(), _now(), None))
    con.commit(); con.close()


def _reconcile_from_history(con):
    """After a fresh seed, recover the true stage of opportunities that were already acted on:
    a pending Pricing todo means the pursuit reached the second human gate; a sent email means
    it was finalized."""
    for (nid,) in con.execute("SELECT DISTINCT notice_id FROM todo "
                              "WHERE state='pending' AND type LIKE '%Pricing%'").fetchall():
        con.execute("UPDATE opportunity SET status='Awaiting pricing', action_needed=1 WHERE notice_id=?", (nid,))
    for (nid,) in con.execute("SELECT DISTINCT notice_id FROM email_log").fetchall():
        con.execute("UPDATE opportunity SET status='Submitted', action_needed=0 WHERE notice_id=?", (nid,))


def _seed_if_empty():
    """First-run convenience: if no opportunities have been ingested yet, seed the registry from
    the committed snapshot (deterministic, no LLM) so the dashboard is live immediately and
    Pursue/Finalize target real rows — without the user having to run Synchronize first.
    Triggers only on a genuinely empty table, so it never disturbs a synced/triaged DB or tests."""
    con = connect()
    if con.execute("SELECT count(*) FROM opportunity").fetchone()[0]:
        con.close(); return
    try:
        snap = json.loads(SNAP.read_text())
    except Exception:
        con.close(); return
    rfps = _rfps()
    details = snap.get("details", {})
    for o in snap.get("opportunities", []):
        nid = o["notice_id"]; rfp = rfps.get(nid, {}); det = details.get(nid, {})
        status = o.get("status", "Triaged"); action = 1 if o.get("action_needed") else 0
        con.execute("""INSERT OR REPLACE INTO opportunity
            (notice_id,title,agency,agency_abbr,sector,naics,set_aside,contract_type,posted_date,
             due_date,description,pwin,recommendation,status,action_needed,security_baseline,
             first_seen,last_seen,pursuit_thread_id)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (nid, o.get("title", nid), o.get("agency", ""), rfp.get("agency_abbr", ""),
             o.get("sector", "civil"), o.get("naics", ""), rfp.get("set_aside", ""),
             rfp.get("contract_type", ""), rfp.get("posted_date", ""), o.get("due_date", ""),
             rfp.get("background", ""), o.get("pwin", 0.0), det.get("recommendation", "review"),
             status, action, rfp.get("security_baseline", ""), _now(), _now(), None))
        if status == "Awaiting bid":
            con.execute("INSERT OR REPLACE INTO todo (id,notice_id,title,type,state,created_at,pwin) "
                        "VALUES (?,?,?,?,?,?,?)",
                        (f"todo-{nid}", nid, o.get("title", nid), "Bid / no-bid decision",
                         "pending", _now(), o.get("pwin", 0.0)))
    _reconcile_from_history(con)
    con.commit(); con.close()


# --------------------------------------------------------------------------- #
# background run workers                                                       #
# --------------------------------------------------------------------------- #
def _worker_triage(run_id, params):
    bus = EventBus(run_id)
    set_run(run_id, "portfolio", "running")
    try:
        with active_bus(bus):
            rfps = _rfps()
            s = {}
            s.update(scout({"search_params": params}))
            s.update(sector_router(s))
            s.update(qualifier(s))
            persist_triage(s["ranked"], rfps)
            bus.emit("HumanGate", "info", "triage complete — awaiting your bid/no-bid decisions")
        set_run(run_id, "portfolio", "done")
    except Exception as e:
        bus.emit("system", "error", f"run failed: {e}")
        set_run(run_id, "portfolio", "error")
    finally:
        bus.close()


def _worker_sync(run_id):
    """Synchronize: pull RFP documents from Google Drive (ingested to data/live/opportunities.json),
    then run Sector Router + Qualifier and persist. In production a backend Drive API would do the
    pull; here the agent mirrors Drive into opportunities.json and this re-ingests it."""
    bus = EventBus(run_id)
    set_run(run_id, "sync", "running")
    try:
        with active_bus(bus):
            bus.emit("Scout", "tool", "pulling RFP documents from Google Drive (CaptureFlow RFPs)…")
            opps = json.loads(LIVE_OPPS.read_text())
            bus.emit("Scout", "info", f"ingested {len(opps)} RFP documents from Google Drive")
            for o in opps:
                enrich(o)
            s = {"opportunities": opps}
            s.update(sector_router(s))
            s.update(qualifier(s))
            persist_triage(s["ranked"], {o["notice_id"]: o for o in opps})
            bus.emit("HumanGate", "info", f"triage complete — {len(s['ranked'])} opportunities ready for review")
        set_run(run_id, "sync", "done")
    except Exception as e:
        bus.emit("system", "error", f"sync failed: {e}")
        set_run(run_id, "sync", "error")
    finally:
        bus.close()


def _worker_pursue(run_id, nid, feedback=None):
    """Approve-bid (or Revise): run Analyst→Architect→Writer⇄Reviewer→Pricing, then STOP at the
    second human gate (Awaiting pricing). Revise re-runs with the manager's feedback."""
    _ensure_opp(nid)
    bus = EventBus(run_id, notice_id=nid)
    set_run(run_id, "pursuit", "running", nid)
    try:
        with active_bus(bus):
            if feedback:
                bus.emit("Human", "info", f"Revise requested — feedback: “{feedback[:140]}”", nid)
                capture_feedback(nid, "revise", feedback)
            rfp = _rfps()[nid]
            pursuit = build_pursuit_graph()
            st = pursuit.invoke(
                {"notice_id": nid, "rfp": rfp, "feedback": feedback, "revision_count": 0, "max_revisions": 2},
                {"configurable": {"thread_id": f"pursuit-{run_id}"}})
            export_docx.build(nid, st["draft"], rfp, st["price_model"])
            resolve_todos(nid, "Bid")
            create_todo(nid, rfp["title"], "Pricing / final approval")
            set_status(nid, "Awaiting pricing", 1)
            bus.emit("Pricing", "info", "package built — awaiting your final approval (Finalize or Revise)", nid)
        set_run(run_id, "pursuit", "done", nid)
    except Exception as e:
        bus.emit("system", "error", f"pursuit failed: {e}", nid)
        set_run(run_id, "pursuit", "error", nid)
    finally:
        bus.close()


# --------------------------------------------------------------------------- #
# API                                                                          #
# --------------------------------------------------------------------------- #
class RunParams(BaseModel):
    naics: list[str] = []
    keyword: str | None = None


class EmailReq(BaseModel):
    address: str


class FeedbackReq(BaseModel):
    feedback: str = ""


class ConfigReq(BaseModel):
    bid_threshold: float
    review_floor: float


@app.get("/")
def root():
    return {
        "service": "CaptureFlow API",
        "ok": True,
        "ui": "http://localhost:3000  (run `npm run dev` in web/)",
        "docs": "/docs",
        "endpoints": ["/health", "/opportunities", "/todos", "/runs (POST)",
                      "/opportunities/{id}/pursue (POST)", "/runs/{run_id}/stream", "/opportunities/{id}/email (POST)"],
    }


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/config")
def read_config():
    return get_config()


@app.put("/config")
def update_config(c: ConfigReq):
    # admin-editable decision thresholds; the Qualifier reads these on each run
    if not (0 <= c.review_floor <= c.bid_threshold <= 1):
        raise HTTPException(400, "require 0 <= review_floor <= bid_threshold <= 1")
    CONFIG_PATH.write_text(json.dumps({"bid_threshold": c.bid_threshold, "review_floor": c.review_floor}, indent=2))
    return get_config()


@app.get("/opportunities")
def list_opportunities():
    _seed_if_empty()
    con = connect()
    rows = [dict(r) for r in con.execute("SELECT * FROM opportunity ORDER BY pwin DESC")]
    con.close()
    return rows


@app.get("/opportunities/{nid}")
def get_opportunity(nid: str):
    _seed_if_empty()
    con = connect()
    row = con.execute("SELECT * FROM opportunity WHERE notice_id=?", (nid,)).fetchone()
    timeline = [dict(r) for r in con.execute(
        "SELECT agent,kind,message,ts FROM run_log WHERE notice_id=? ORDER BY id", (nid,))]
    con.close()
    arts = [{"kind": "Proposal (Word)" if a.endswith(".docx") else "Price volume (Excel)",
             "filename": Path(a).name} for a in artifacts_for(nid)]
    if row:
        opp = dict(row)
    else:
        # No registry row yet but the RFP is known (and may already have a live run log) —
        # synthesize a minimal record so the detail view still shows live activity.
        rfp = _rfps().get(nid)
        if not rfp and not timeline:
            raise HTTPException(404, "not found")
        rfp = rfp or {}
        opp = {"notice_id": nid, "title": rfp.get("title", nid), "agency": rfp.get("agency", ""),
               "sector": rfp.get("sector", "civil"), "naics": rfp.get("naics", ""),
               "due_date": rfp.get("due_date", ""), "pwin": 0.0, "status": "Triaged", "action_needed": 0}
    return {"opportunity": opp, "timeline": timeline, "artifacts": arts}


@app.get("/todos")
def list_todos():
    _seed_if_empty()
    con = connect()
    rows = [dict(r) for r in con.execute("SELECT * FROM todo WHERE state='pending' ORDER BY created_at")]
    con.close()
    return rows


@app.post("/runs")
def start_run(p: RunParams):
    run_id = f"run-{uuid.uuid4().hex[:8]}"
    threading.Thread(target=_worker_triage, args=(run_id, p.model_dump()), daemon=True).start()
    return {"run_id": run_id, "kind": "portfolio"}


@app.post("/sync")
def sync_drive():
    run_id = f"run-{uuid.uuid4().hex[:8]}"
    threading.Thread(target=_worker_sync, args=(run_id,), daemon=True).start()
    return {"run_id": run_id, "kind": "sync"}


@app.post("/opportunities/{nid}/pursue")
def pursue(nid: str):
    if nid not in _rfps():
        raise HTTPException(404, "unknown opportunity")
    run_id = f"run-{uuid.uuid4().hex[:8]}"
    threading.Thread(target=_worker_pursue, args=(run_id, nid), daemon=True).start()
    return {"run_id": run_id, "kind": "pursuit", "notice_id": nid}


@app.post("/opportunities/{nid}/withdraw")
def withdraw(nid: str, req: FeedbackReq):
    if nid not in _rfps():
        raise HTTPException(404, "unknown opportunity")
    _ensure_opp(nid)
    capture_feedback(nid, "withdraw", req.feedback)
    resolve_todos(nid, "Bid")
    set_status(nid, "No-bid", 0)
    log_action(nid, "Human", "info",
               f"Withdrawn (no-bid). Feedback captured for the Qualifier: “{req.feedback or 'none'}”")
    return {"status": "withdrawn", "notice_id": nid}


@app.post("/opportunities/{nid}/finalize")
def finalize(nid: str):
    if nid not in _rfps():
        raise HTTPException(404, "unknown opportunity")
    _ensure_opp(nid)
    resolve_todos(nid, "Pricing")
    set_status(nid, "Submitted", 0)
    log_action(nid, "Human", "info", "Finalized — proposal and price approved; ready to deliver.")
    return {"status": "finalized", "notice_id": nid}


@app.post("/opportunities/{nid}/revise")
def revise(nid: str, req: FeedbackReq):
    if nid not in _rfps():
        raise HTTPException(404, "unknown opportunity")
    run_id = f"run-{uuid.uuid4().hex[:8]}"
    threading.Thread(target=_worker_pursue, args=(run_id, nid, req.feedback), daemon=True).start()
    return {"run_id": run_id, "kind": "revise", "notice_id": nid}


@app.get("/runs/{run_id}/stream")
def stream(run_id: str):
    def gen():
        bus = get_bus(run_id)
        if bus is None or bus.closed:
            con = connect()
            for r in con.execute("SELECT agent,kind,message,ts,seq FROM run_log WHERE run_id=? ORDER BY seq", (run_id,)):
                yield f"data: {json.dumps(dict(r))}\n\n"
            con.close()
            yield f"data: {json.dumps({'kind': 'done', 'message': 'replay complete'})}\n\n"
            return
        while True:
            try:
                ev = bus.q.get(timeout=1.0)
            except queue.Empty:
                yield ": keepalive\n\n"
                continue
            yield f"data: {json.dumps(ev)}\n\n"
            if ev.get("kind") == "done":
                break
    return StreamingResponse(gen(), media_type="text/event-stream")


@app.get("/runs/{run_id}/log")
def run_log(run_id: str):
    con = connect()
    rows = [dict(r) for r in con.execute(
        "SELECT agent,kind,message,ts,seq FROM run_log WHERE run_id=? ORDER BY seq", (run_id,))]
    con.close()
    return rows


@app.post("/opportunities/{nid}/email")
def email(nid: str, req: EmailReq):
    atts = artifacts_for(nid)
    if not atts:
        raise HTTPException(400, "no artifacts yet — pursue the opportunity first")
    res = EmailAgent("auto").send(
        to=req.address,
        subject=f"CaptureFlow proposal package — {nid}",
        body=f"Attached are the proposal documents for {nid}.",
        attachments=atts)
    con = connect()
    con.execute("INSERT INTO email_log (notice_id,address,status,transport,attachments,sent_at) VALUES (?,?,?,?,?,?)",
                (nid, req.address, res["status"], res["transport"], json.dumps(res.get("attachments", [])), _now()))
    con.commit(); con.close()
    return res


@app.get("/artifacts/{filename}")
def artifact(filename: str):
    for sub in ("exports", "price", "outbox"):
        p = ROOT / "data" / sub / filename
        if p.exists():
            return FileResponse(p)
    raise HTTPException(404, "artifact not found")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
