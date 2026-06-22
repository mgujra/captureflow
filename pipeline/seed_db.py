#!/usr/bin/env python3
"""
Seed the CaptureFlow application database (the Opportunity Registry + supporting tables).

Mock-first: uses SQLite locally (no external service). The hosted deployment uses
Supabase/Postgres with the same schema -- only the connection changes.

Tables (see CaptureFlow_UI_Design.md sec.5):
  opportunity   one row per opportunity ever seen (the portfolio registry)
  agent_action  audit trail powering the detail timeline
  todo          human-in-the-loop queue (bid / pricing approvals)
  artifact      generated files (compliance matrix, draft, price volume, memo)
  run           each kickoff / scheduled poll

Usage:
  python3 pipeline/seed_db.py                 # build data/captureflow.db from fixtures
  python3 pipeline/seed_db.py --reset         # drop + recreate first
"""
from __future__ import annotations
import argparse, json, sqlite3, hashlib
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "data" / "fixtures"
DEFAULT_DB = ROOT / "data" / "captureflow.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS opportunity (
  notice_id        TEXT PRIMARY KEY,
  title            TEXT,
  agency           TEXT,
  sub_tier         TEXT,
  sector           TEXT,
  naics            TEXT,
  set_aside        TEXT,
  solicitation_no  TEXT,
  contract_type    TEXT,
  posted_date      TEXT,
  due_date         TEXT,
  description      TEXT,
  pwin             REAL,
  status           TEXT,
  version_hash     TEXT,
  first_seen       TEXT,
  last_seen        TEXT,
  last_polled      TEXT,
  pursuit_thread_id TEXT
);
CREATE TABLE IF NOT EXISTS agent_action (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  notice_id   TEXT,
  agent       TEXT,
  action      TEXT,
  outcome     TEXT,
  status      TEXT,            -- ok | flagged | error
  started_at  TEXT,
  completed_at TEXT,
  trace_url   TEXT,
  FOREIGN KEY (notice_id) REFERENCES opportunity(notice_id)
);
CREATE TABLE IF NOT EXISTS todo (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  notice_id   TEXT,
  type        TEXT,            -- bid_decision | pricing_approval
  state       TEXT,            -- pending | resolved
  created_at  TEXT,
  resolved_at TEXT,
  thread_id   TEXT,
  interrupt_id TEXT,
  payload_json TEXT,
  FOREIGN KEY (notice_id) REFERENCES opportunity(notice_id)
);
CREATE TABLE IF NOT EXISTS artifact (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  notice_id   TEXT,
  kind        TEXT,            -- compliance_matrix | draft | price_volume | pwin_memo
  path        TEXT,
  created_at  TEXT,
  FOREIGN KEY (notice_id) REFERENCES opportunity(notice_id)
);
CREATE TABLE IF NOT EXISTS run (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  trigger     TEXT,            -- manual | scheduled
  params_json TEXT,
  started_at  TEXT,
  finished_at TEXT,
  new_count   INTEGER,
  changed_count INTEGER
);
CREATE INDEX IF NOT EXISTS idx_action_notice ON agent_action(notice_id);
CREATE INDEX IF NOT EXISTS idx_todo_state ON todo(state);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def version_hash(text: str) -> str:
    return hashlib.sha1((text or "").encode()).hexdigest()[:12]


def main():
    ap = argparse.ArgumentParser(description="Seed the CaptureFlow SQLite registry.")
    ap.add_argument("--db", type=Path, default=DEFAULT_DB)
    ap.add_argument("--reset", action="store_true", help="drop existing tables first")
    args = ap.parse_args()

    rfps = json.loads((FIXTURES / "rfps.json").read_text())
    args.db.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(args.db)
    cur = con.cursor()

    if args.reset:
        for t in ["opportunity", "agent_action", "todo", "artifact", "run"]:
            cur.execute(f"DROP TABLE IF EXISTS {t}")
    cur.executescript(SCHEMA)

    ts = now()
    inserted = 0
    for r in rfps:
        cur.execute(
            """INSERT OR REPLACE INTO opportunity
               (notice_id,title,agency,sub_tier,sector,naics,set_aside,solicitation_no,
                contract_type,posted_date,due_date,description,pwin,status,version_hash,
                first_seen,last_seen,last_polled,pursuit_thread_id)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                r["notice_id"], r["title"], r["agency"], r.get("agency_abbr"), r["sector"],
                r["naics"], r["set_aside"], r["notice_id"], r["contract_type"],
                r["posted_date"], r["due_date"], r["background"], None, "New",
                version_hash(r["background"]), ts, ts, ts, None,
            ),
        )
        inserted += 1

    # record this as a 'manual' seed run
    cur.execute(
        "INSERT INTO run (trigger,params_json,started_at,finished_at,new_count,changed_count) VALUES (?,?,?,?,?,?)",
        ("manual", json.dumps({"source": "seed_db from fixtures"}), ts, now(), inserted, 0),
    )
    con.commit()

    # summary
    counts = {t: cur.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
              for t in ["opportunity", "agent_action", "todo", "artifact", "run"]}
    by_sector = cur.execute(
        "SELECT sector, COUNT(*) FROM opportunity GROUP BY sector ORDER BY sector").fetchall()
    con.close()

    print(f"[seed_db] db={args.db}")
    print(f"  opportunities seeded: {inserted}")
    print(f"  table counts: {counts}")
    print(f"  by sector: {dict(by_sector)}")
    print(f"  all statuses set to 'New' (ready for triage)")


if __name__ == "__main__":
    main()
