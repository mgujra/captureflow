#!/usr/bin/env python3
"""SQLite access for the CaptureFlow backend (opportunities, todos, run logs, email log).

DB path comes from $CAPTUREFLOW_DB (default: data/captureflow.db). On normal local disk this
works; the hosted deployment swaps the connection for Supabase/Postgres (same columns).
"""
from __future__ import annotations
import os, sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = ROOT / "data" / "captureflow.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS opportunity (
  notice_id TEXT PRIMARY KEY, title TEXT, agency TEXT, agency_abbr TEXT, sector TEXT,
  naics TEXT, set_aside TEXT, contract_type TEXT, posted_date TEXT, due_date TEXT,
  description TEXT, pwin REAL, recommendation TEXT, status TEXT, action_needed INTEGER,
  security_baseline TEXT, first_seen TEXT, last_seen TEXT, pursuit_thread_id TEXT
);
CREATE TABLE IF NOT EXISTS todo (
  id TEXT PRIMARY KEY, notice_id TEXT, title TEXT, type TEXT, state TEXT,
  created_at TEXT, resolved_at TEXT, pwin REAL
);
CREATE TABLE IF NOT EXISTS run (
  run_id TEXT PRIMARY KEY, kind TEXT, notice_id TEXT, status TEXT,
  started_at TEXT, finished_at TEXT, params_json TEXT
);
CREATE TABLE IF NOT EXISTS run_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, seq INTEGER, ts TEXT,
  agent TEXT, kind TEXT, message TEXT, notice_id TEXT
);
CREATE TABLE IF NOT EXISTS email_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT, notice_id TEXT, address TEXT, status TEXT,
  transport TEXT, attachments TEXT, sent_at TEXT
);
CREATE TABLE IF NOT EXISTS feedback (
  id INTEGER PRIMARY KEY AUTOINCREMENT, notice_id TEXT, action TEXT, text TEXT, created_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_runlog_run ON run_log(run_id, seq);
CREATE INDEX IF NOT EXISTS idx_opp_status ON opportunity(status);
"""


def db_path() -> Path:
    return Path(os.environ.get("CAPTUREFLOW_DB", str(DEFAULT_DB)))


def connect() -> sqlite3.Connection:
    p = db_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(p, check_same_thread=False, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL;")
    return con


def ensure_schema(con: sqlite3.Connection | None = None):
    owns = con is None
    con = con or connect()
    con.executescript(SCHEMA)
    con.commit()
    if owns:
        con.close()
