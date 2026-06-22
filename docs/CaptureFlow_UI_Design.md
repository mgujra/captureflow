# CaptureFlow — UI & Application Design

**Companion to:** `CaptureFlow_Design.md`, `CaptureFlow_Technical_Design.md`
**Date:** June 20, 2026
**Audience role:** Opportunity Manager (OM) — the human-in-the-loop user.

---

## 1. What the UI must do (from your requirements)

1. **Ad-hoc kickoff** — OM starts a Supervisor/Portfolio run on demand.
2. **Opportunities list** — every ingested RFP with essential metadata (**≤7 fields**).
3. **Opportunity detail** — which agent acted, the outcome, and when each action completed (an audit timeline).
4. **To-do queue** — every human-in-the-loop action (bid/no-bid, pricing approval) shows up as a task the OM works from the UI.
5. **Search** — keyword search across RFPs. *Basic now; advanced (semantic) later.*
6. **Storage** — SQLite to start.
7. **Hosting** — Vercel (or similar) eventually; must support multi-agent runs. *See §7 — important nuance here.*

---

## 2. Screens

### 2.1 Dashboard (home) — *see the mockup in chat*
- **Top bar:** wordmark, **keyword search box**, **"New run"** button.
- **Metric cards:** Ingested · **Needs your action** · In pursuit · Submitted.
- **Opportunities table** (the 7 fields, §3).
- Amber rows = items queued to the OM's to-do list. Click a row → detail.

### 2.2 Kickoff modal ("New run")
Inputs that seed the Portfolio run: **NAICS code(s)**, **keywords**, **set-aside type**, **posted-date window** (defaults to "since last run"), optional **sector filter**. "Run now" calls the backend to start the Portfolio loop (§6). A toast confirms; new opportunities stream into the table as triage completes.

### 2.3 Opportunity detail
- **Header:** name, agency, sub-tier office, solicitation #, sector, NAICS, set-aside, posted, **due date (countdown)**, current status, **Pwin with factor breakdown**.
- **Agent activity timeline** (the audit trail): each entry = `agent · action · outcome · started → completed`. E.g. *"Qualifier — scored Pwin 0.64 (core fit) — 06/20 14:02→14:02"*, *"Bid/no-bid gate — human: BID (Mohan) — 06/20 16:30"*, *"Analyst — compliance matrix, 87 requirements — 06/21 09:10→09:14"*.
- **Artifacts:** compliance matrix, draft proposal, **price volume (.xlsx)**, Pwin memo — downloadable once past the relevant gate.
- **Actions:** if a human gate is pending for this opp, the decision controls appear here (and in the to-do queue).

### 2.4 To-do queue
A filtered list of **pending human actions** assigned to the OM: bid/no-bid decisions and pricing/final approvals. Each card: opportunity, action type, why it's queued, due-by, and a button that opens the decision view and **resumes the paused graph** on submit (§6). This is the surfaced form of the LangGraph `interrupt()`s.

### 2.5 Search results (basic now)
Substring/keyword match over opportunity name, agency, solicitation #, and description. **Phase 2:** semantic search over the same corpus via Pinecone (reuses the RAG stack) for "find RFPs about real-time data ingestion."

---

## 3. The 7 list fields (and why)

| # | Field | Why the OM needs it |
|---|---|---|
| 1 | **Opportunity name** | Primary identifier |
| 2 | **Federal agency** | Who's buying (drives sector + relationships) |
| 3 | **Sector** | Defense / Nat-Sec / Civil — routing + handling |
| 4 | **Response due date** (as countdown) | Urgency; the OM's clock |
| 5 | **Pwin** | Prioritization at a glance |
| 6 | **Status** | Where it is in the pipeline (§4) |
| 7 | **Action indicator** | Whether *you* are the blocker (to-do flag) |

Solicitation #, NAICS, set-aside, contract value, and incumbent live on the **detail** screen to keep the list scannable.

---

## 4. Status taxonomy

A single `status` per opportunity, mirroring the Opportunity Registry (Technical Design §2.1.3) and the two-level flow:

`New → Triaged → Awaiting bid decision* → (No-bid / archived) | In pursuit → Drafting → Awaiting pricing approval* → Submitted`

Statuses marked **\*** are **human-gate states** — these are exactly what generate to-do items. `No-bid (ineligible)` is set automatically by the sector eligibility gate.

---

## 5. Data model (SQLite to start, Postgres for hosting — §7)

```sql
-- Portfolio registry: one row per opportunity ever seen
opportunity(
  notice_id TEXT PRIMARY KEY, title TEXT, agency TEXT, sub_tier TEXT,
  sector TEXT, naics TEXT, set_aside TEXT, solicitation_no TEXT,
  posted_date DATE, due_date DATE, description TEXT,
  pwin REAL, status TEXT, version_hash TEXT,
  first_seen TIMESTAMP, last_seen TIMESTAMP,
  pursuit_thread_id TEXT            -- links to the LangGraph pursuit thread
);

-- Agent audit trail (powers the detail timeline)
agent_action(
  id INTEGER PRIMARY KEY, notice_id TEXT, agent TEXT, action TEXT,
  outcome TEXT, status TEXT,        -- ok | flagged | error
  started_at TIMESTAMP, completed_at TIMESTAMP,
  trace_url TEXT                    -- deep link to the LangSmith trace
);

-- Human-in-the-loop to-do queue
todo(
  id INTEGER PRIMARY KEY, notice_id TEXT,
  type TEXT,                        -- bid_decision | pricing_approval
  state TEXT,                       -- pending | resolved
  created_at TIMESTAMP, resolved_at TIMESTAMP,
  thread_id TEXT, interrupt_id TEXT,  -- to resume the exact paused graph
  payload_json TEXT                 -- what to show the OM (Pwin breakdown, price summary)
);

-- Generated artifacts
artifact(
  id INTEGER PRIMARY KEY, notice_id TEXT,
  kind TEXT,                        -- compliance_matrix | draft | price_volume | pwin_memo
  path TEXT, created_at TIMESTAMP
);

-- Run history (each kickoff / scheduled poll)
run(
  id INTEGER PRIMARY KEY, trigger TEXT,  -- manual | scheduled
  params_json TEXT, started_at TIMESTAMP, finished_at TIMESTAMP,
  new_count INT, changed_count INT
);
```

`agent_action` is written by each agent node as it runs (and cross-linked to LangSmith), so the detail timeline is just `SELECT … WHERE notice_id=? ORDER BY started_at`. `todo` rows are created whenever the graph hits an `interrupt()` and deleted/resolved on resume.

---

## 6. How the UI talks to the agents

The frontend never runs the agents in-process; it calls a thin **backend API** that owns the LangGraph app.

| UI action | API call | Backend behavior |
|---|---|---|
| "New run" | `POST /runs` | Starts a Portfolio run (Scout→triage→gate); streams status |
| List / search | `GET /opportunities?q=` | Reads the registry table |
| Open detail | `GET /opportunities/{id}` | Registry + `agent_action` timeline + artifacts |
| To-do list | `GET /todos?state=pending` | Pending human gates |
| Submit a decision | `POST /todos/{id}/resolve` | `Command(resume=…)` on the saved `thread_id` → graph continues; resolves the todo |
| Download artifact | `GET /artifacts/{id}` | Serves the file (e.g., the `.xlsx`) |

The **to-do → resume** link is the heart of HITL: an `interrupt()` writes a `todo` row; the OM's submission calls the resume endpoint with the stored `thread_id`/`interrupt_id`, and the paused graph picks up exactly where it stopped.

---

## 7. Architecture & hosting — the important nuance

You mentioned Vercel "or some platform that allows me to run multi-agents." These are really **two different runtimes**, and that distinction matters:

- **Frontend + light API → Vercel (great fit).** Next.js dashboard, the read endpoints, the kickoff trigger. Serverless is perfect for short request/response.
- **Agent runtime → a persistent host (NOT Vercel serverless).** The Portfolio loop and especially the **pursuit pipelines run for minutes to days** and **pause at human gates**. Serverless functions are short-lived and have an **ephemeral filesystem** — they will time out on long agent runs, and a file-based SQLite won't persist between invocations. So the LangGraph app needs a **long-running container** (e.g., Render, Railway, Fly.io, AWS ECS/Fargate) or **LangGraph Platform**, with a **worker + queue** for background pursuits.

```
[ Vercel: Next.js UI + read/trigger API ]
              │  HTTPS
              ▼
[ Persistent backend: FastAPI + LangGraph app ]
       ├─ Portfolio runs (on demand + scheduled cron)
       ├─ Pursuit workers (queue-backed, long-running)
       ├─ Checkpointer  ─────────────┐
       └─ writes audit/todo/registry │
                                      ▼
[ Postgres (hosted) ]  +  [ Pinecone (RAG) ]  +  [ LangSmith (traces) ]
```

**Storage recommendation:** SQLite is ideal for **local dev and the course demo** (zero setup, file-based). For a **hosted, multi-user** deployment, move to **Postgres** (e.g., Neon/Supabase — both Vercel-friendly, serverless Postgres). LangGraph's checkpointer supports Postgres directly, so the same code works; you swap the connection string. Keep the schema (§5) identical.

**Scheduled polling** (the daily SAM.gov delta run, Design §3.5) runs as a cron on the backend or LangGraph Platform — *not* a Vercel cron, so it can drive a long run.

---

## 8. Build phases

1. **Read-only dashboard** over SQLite: opportunities table (7 fields) + detail timeline. Seed with a sample run.
2. **Kickoff + live status:** "New run" triggers the Portfolio loop; rows update as triage completes.
3. **To-do queue + resume:** surface `interrupt()`s as todos; decision submit resumes the graph.
4. **Artifacts:** download compliance matrix, draft, price volume.
5. **Basic search:** substring filter (already in the mockup).
6. **(Phase 2) Semantic search** via Pinecone; **(Phase 2) Postgres** + deploy (Vercel UI + persistent backend).

---

## 9. Framework recommendation

- **Fastest to a working demo → Streamlit.** One language (Python), trivial to wire to the LangGraph backend, good enough tables/forms. Best if the priority is "show the agents working." Hosts on Streamlit Cloud / a container — *not* Vercel.
- **Matches your Vercel goal + best UX → Next.js (React).** More work, but it's the right target for a polished, hostable product and pairs naturally with Vercel. The agent backend still lives on a persistent host either way.

For a course deliverable that you also want to post publicly, **Next.js on Vercel + FastAPI/LangGraph backend** is the stronger story; **Streamlit** is the pragmatic shortcut if time is tight.

### Decision (final): Next.js on Vercel, USWDS-inspired

**Frontend:** **Next.js (React) on Vercel.** Chosen for a modern, serious, federal-grade UX and because it matches the available Vercel account and the public-release goal.

**Design language:** **USWDS-inspired** (the U.S. Web Design System used by real federal agencies), implemented with **Tailwind CSS + shadcn/ui** — restrained government palette, clear typographic hierarchy, dense scannable data tables, and unambiguous status semantics. This conveys the seriousness/impact of federal work without hand-building a design system. (Alternative: `react-uswds` for literal USWDS components; we use Tailwind + shadcn for flexibility and speed.)

**Backend (unchanged):** LangGraph agent runtime on a **persistent host** (Render/Railway/Fly/ECS or LangGraph Platform) with a worker queue; **Supabase (Postgres)** for hosted state, SQLite for local mock-first dev.

**Why this doesn't compromise the primary goal — reliability & scale:** those are properties of the **backend** (checkpointer-backed retries, queue-driven pursuit workers, bounded concurrency, Supabase persistence, LangSmith observability), which is identical regardless of UI framework. The frontend choice is purely UX + hosting. So Next.js gives the polished federal experience while reliability/scale come from the agent architecture.

*Fallback only if time runs short:* a throwaway Streamlit panel for an internal demo — but the public/portfolio artifact is the Next.js app.
