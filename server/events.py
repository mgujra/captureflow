#!/usr/bin/env python3
"""Agent event bus -- the live log of how an opportunity changes hands between agents.

Nodes/agents call emit(agent, kind, message). Events go to (1) a per-run in-memory queue
the SSE endpoint drains, and (2) the SQLite run_log table. A contextvar holds the active bus
so node code can call the module-level emit() without threading a handle through every call.

kinds: handoff (supervisor->agent / agent->agent), llm (LLM call), pinecone (vector search),
       tool (external tool, e.g. SAM.gov / email), info, error, done.
"""
from __future__ import annotations
import queue, threading
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from db import connect, ensure_schema

_active: ContextVar = ContextVar("active_bus", default=None)
_registry: dict[str, "EventBus"] = {}
_lock = threading.Lock()


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class EventBus:
    def __init__(self, run_id: str, notice_id: str | None = None, persist: bool = True):
        self.run_id = run_id
        self.notice_id = notice_id
        self.persist = persist
        self.q: "queue.Queue[dict]" = queue.Queue()
        self.seq = 0
        self.closed = False
        with _lock:
            _registry[run_id] = self

    def emit(self, agent: str, kind: str, message: str, notice_id: str | None = None) -> dict:
        self.seq += 1
        ev = {"run_id": self.run_id, "seq": self.seq, "ts": _now(), "agent": agent,
              "kind": kind, "message": message, "notice_id": notice_id or self.notice_id}
        self.q.put(ev)
        if self.persist:
            try:
                con = connect()
                con.execute(
                    "INSERT INTO run_log (run_id,seq,ts,agent,kind,message,notice_id) VALUES (?,?,?,?,?,?,?)",
                    (ev["run_id"], ev["seq"], ev["ts"], ev["agent"], ev["kind"], ev["message"], ev["notice_id"]))
                con.commit(); con.close()
            except Exception:
                pass  # logging must never break a run
        return ev

    def close(self, message: str = "run complete"):
        self.closed = True
        self.emit("system", "done", message)


def emit(agent: str, kind: str, message: str, notice_id: str | None = None):
    bus = _active.get()
    if bus is not None:
        return bus.emit(agent, kind, message, notice_id)
    return None


@contextmanager
def active_bus(bus: EventBus):
    token = _active.set(bus)
    try:
        yield bus
    finally:
        _active.reset(token)


def get_bus(run_id: str) -> "EventBus | None":
    return _registry.get(run_id)


def init():
    ensure_schema()
