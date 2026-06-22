# CaptureFlow Web (Next.js + USWDS-inspired)

The Opportunity Manager dashboard for CaptureFlow. Next.js (App Router, TypeScript) with a
hand-written USWDS design-token stylesheet (Public Sans, federal palette) — faithful to the
U.S. Web Design System look without a heavy CSS framework.

## Pages
- `/` — dashboard: metric cards, searchable opportunities table (7 fields), "New run".
- `/opportunities/[id]` — detail: solicitation metadata, **agent activity timeline**, Pwin
  factor breakdown, downloadable artifacts (Word proposal + Excel price volume), package status.
- `/todos` — human-in-the-loop queue (bid decisions, pricing approvals) linking to detail.
- **Synchronize**: the dashboard's "⟳ Synchronize" pulls RFP documents from the connected Google
  Drive folder ("CaptureFlow RFPs") and runs the Sector Router (SAM.gov is shown greyed as a future
  source). Add more RFPs to the Drive folder and Synchronize again to process them.
- `/help` — "How it works": every agent's role + guardrails, the pipeline trail, and the
  cross-cutting guardrails. Contextual bubble hints (hover/focus) appear on table headers, the
  search box, metric cards, and the workflow icons.

## Data
The UI reads `data/snapshot.json`, produced from the real pipeline:

```bash
# from the captureflow/ root (needs the Python deps + offline index)
python3 web/export_snapshot.py
```

This runs intake → triage, pushes a couple opportunities through pursuit (so timelines and
artifacts are real), and copies generated `.docx`/`.xlsx` into `web/public/artifacts/`.

## Run

```bash
cd web
npm install
npm run dev          # http://localhost:3000
```

## Deploy (Vercel)
Set the project root to `web/`. The dashboard is static-friendly (server components reading the
committed snapshot). In production, swap `lib/data.ts` to call the FastAPI/LangGraph backend
(see ../../CaptureFlow_UI_Design.md §6–7) so "New run" and gate decisions hit live agents, and
move state to Supabase.

## Architecture note
This is the **frontend** only. The agent runtime (LangGraph) is a separate, long-running service
— not Vercel serverless — because pursuits run for minutes and pause at human gates. The snapshot
approach lets the UI be demoed and hosted independently of that backend.
