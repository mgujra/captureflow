# CaptureFlow

A company-agnostic, multi-agent system that turns **public federal opportunities** into a
**bid/no-bid decision** and a **first-draft proposal + price volume** — built with LangGraph,
Pinecone, and LangSmith.

> Design docs live one level up: `CaptureFlow_Design.md`, `CaptureFlow_Technical_Design.md`,
> `CaptureFlow_UI_Design.md`, `CaptureFlow_Data_and_Generation.md`.

This repo is being built **mock-first**: everything runs locally on committed fixtures with
**no live SAM.gov calls and no paid API keys**, then we wire in live data and the UI.

## Publish to GitHub

```bash
cd captureflow
# (a temp .git may already exist from setup — if so, rm -f .git/index.lock; otherwise: git init)
git add .
git commit -m "CaptureFlow: federal opportunity-to-proposal multi-agent system"
git branch -M main
git remote add origin https://github.com/<you>/captureflow.git
git push -u origin main
```

`.gitignore` excludes secrets and generated data; committed: source, synthetic fixtures, `config.json`,
the ingested real-RFP `data/live/opportunities.json`, the web app, tests, and CI. Copy `.env.example`
to `.env` for keys (never commit real keys). MIT licensed.

## Status

| Slice | State |
|---|---|
| Synthetic-data generator | ✅ built |
| SQLite registry seeder | ✅ built |
| Pinecone hybrid loader (dense + sparse, BM25) | ✅ built (dry-run offline + live) |
| Hybrid retriever (dense + BM25 + RRF) | ✅ built |
| Writer + retrieval loop | ✅ built (offline + live) |
| Eval harness (held-out pairs) | ✅ built (offline + LLM-judge) |
| Reviewer agent (compliance/grounding gate) | ✅ built (offline + LLM-judge) |
| LangGraph graph (portfolio + pursuit, interrupt + checkpointer) | ✅ built (runs end-to-end offline) |
| Pricing agent (Excel price volume + PTW) | ✅ built (wired into pursuit) |
| Unit tests + GitHub Actions CI | ✅ built (35 tests, offline) |
| docx exporter (post-review Word render) | ✅ built |
| Next.js UI — USWDS dashboard (Vercel) | ✅ built (scaffold; `npm install` to run) |
| FastAPI backend — user-driven runs + SQLite | ✅ built (validated) |
| Live agent log (event bus → SSE) | ✅ built |
| Email agent (MCP + offline outbox) | ✅ built |
| Live UI wiring (run console, pursue, email) | ✅ built |

## Layout

```
captureflow/
├── data_gen/
│   └── generate_corpus.py     # synthetic corpus generator (offline by default)
├── pipeline/
│   ├── seed_db.py             # build/seed the SQLite Opportunity Registry
│   ├── load_index.py          # dense+sparse hybrid index (dry-run offline / live Pinecone)
│   └── verify_index.py        # validate index counts/dim + sample hybrid query
├── agents/
│   ├── retrieval.py           # HybridRetriever: dense + BM25 fused with RRF
│   ├── architect.py           # Solution Architect: market_tech RAG -> modern stack + BOM
│   ├── writer.py              # Writer + retrieval loop -> grounded, cited draft
│   ├── reviewer.py            # Reviewer: independent compliance/grounding/Section M gate
│   ├── pricing.py             # Pricing agent: cost model + PTW + Excel price volume
│   └── export_docx.py         # render approved draft -> Section-L Word proposal
├── .github/workflows/ci.yml   # GitHub Actions: pytest on push/PR (offline)
├── graph/
│   ├── graph.py               # LangGraph state, nodes, portfolio + pursuit graphs
│   └── run_graph.py           # end-to-end driver (interrupt/resume + pursuit threads)
├── eval/
│   ├── run_eval.py            # held-out RFPs scored vs hidden gold proposals
│   └── results.json           # latest scorecard
├── server/                    # FastAPI backend: app.py, db.py (SQLite), events.py (live log bus)
├── tests/                     # pytest suite (BM25, retrieval, writer, reviewer, eval, graph, api, email)
├── web/                       # Next.js USWDS dashboard (App Router) + export_snapshot.py
├── data/
│   ├── fixtures/              # generated JSON fixtures (committed)
│   ├── index/                # local vector store (dry-run output)
│   ├── drafts/               # generated proposal drafts
│   └── captureflow.db        # SQLite registry
├── requirements.txt
└── README.md
```

## Quickstart — generate the corpus

Offline mode needs **only Python 3** (standard library):

```bash
cd captureflow
python3 data_gen/generate_corpus.py
```

This writes fixtures to `data/fixtures/`:

- `company_profile.json` — the fictional firm (Example Federal Services Co.)
- `market_tech.json` — legacy → modern technology mappings
- `boilerplate.json` — reusable corporate / qualifications content
- `past_performance.json` — CPARS-style project write-ups
- `rfps.json` — synthetic solicitations (SOW + Section L/M + requirements)
- `proposals.json` — winning proposals paired 1:1 to each RFP
- `split.json` — corpus vs held-out (held-out = evaluation gold)
- `corpus_chunks.jsonl` — section-typed, metadata-tagged chunks (corpus only)

### Richer generation (optional)

```bash
export OPENAI_API_KEY=sk-...
python3 data_gen/generate_corpus.py --provider openai
```

Uses OpenAI to expand each section into richer prose. The structure, pairing, and
held-out split are identical to offline mode.

## Price a proposal (Pricing agent)

```bash
pip install openpyxl
python3 agents/pricing.py --notice EFSC-RFP-003
```

Builds a labor basis-of-estimate from the company rate card, adds cloud ODCs, indirects, fee,
and multi-year escalation, computes a price-to-win check vs a synthetic government estimate,
and writes `data/price/<notice>_price_volume.xlsx` with **live Excel formulas** (extended
costs, subtotals, escalation, cross-sheet CLIN refs). It is wired into the pursuit graph after
the Reviewer passes, feeding the final package.

## Run the tests

```bash
pip install pytest
python3 -m pytest tests/ -q        # 32 tests, fully offline
```

CI runs the same suite on every push/PR via `.github/workflows/ci.yml` (no API keys: it builds
the corpus + index offline, then runs pytest).

Covers BM25 ranking, hybrid retrieval + metadata filters, the Writer loop (100% coverage,
grounding, and the **no held-out leakage** invariant), the Reviewer gate (passes clean drafts,
catches dropped requirements + stripped citations), eval metrics, and the LangGraph graphs
(portfolio interrupt/resume, pursuit pass-through, deterministic sector routing).

## Live test — real SAM.gov data + the LLM

Pull real opportunities and run the agents on them (real RFPs, synthetic proposal corpus for RAG):

```bash
export SAM_API_KEY=...                 # free: https://open.gsa.gov/api/get-opportunities-public-api/
export OPENAI_API_KEY=...
export CAPTUREFLOW_PROVIDER=openai     # agents use the LLM (default: template/offline)
export CAPTUREFLOW_RETRIEVER=live      # use the Pinecone corpus (or 'local' for the offline store)
export PINECONE_API_KEY=...            # only if RETRIEVER=live

python3 scripts/run_live.py --naics 541512 --limit 10 --pursue top
```

What happens: the **Scout** (`pipeline/sam_client.py`) fetches ~10 live notices and normalizes
them; **enrich** (`agents/enrich.py`) uses the LLM to classify each opportunity's domain and
extract its requirements (with offline keyword/heuristic fallbacks); then Sector Router +
Qualifier triage them, and `--pursue top` runs the top opportunity through Analyst → Solution
Architect → Writer ⇄ Reviewer → Pricing → Package. Every field the synthetic pipeline pre-baked
(`_domain_key`, requirements, Section L/M) is derived from the real notice here.

Notes: all four agent providers/retriever are env-switchable, so `CAPTUREFLOW_PROVIDER=template`
+ `CAPTUREFLOW_RETRIEVER=local` runs the same flow fully offline. SAM.gov free-tier rate limits
are low — keep `--limit` small and cache.

## Local live demo (real LLM agents)

```bash
cd captureflow
source .venv/bin/activate
cp .env.example .env          # then edit .env: set OPENAI_API_KEY=sk-...
chmod +x scripts/run_backend.sh

# terminal 1 — backend in LLM mode (builds the local RAG index on first run)
./scripts/run_backend.sh

# terminal 2 — frontend
cd web && npm install && npm run dev      # http://localhost:3000
```

Then on the dashboard: **⟳ Synchronize** pulls the RFPs and triages them (live log), open any
opportunity and click **Pursue** to watch the LLM agents draft/price/review in the run console,
then **Email** the package. Defaults to `CAPTUREFLOW_RETRIEVER=local` (offline corpus, no Pinecone);
set `CAPTUREFLOW_RETRIEVER=live` + `PINECONE_API_KEY` in `.env` to use the live Pinecone corpus.

> The dashboard table is rendered from a committed snapshot, so after a live Pursue/Sync the run
> console updates live but the table reflects the change after `python web/build_live_snapshot.py`
> + refresh. (Wiring the table to read the backend live is a small follow-up.)

## Backend API (user-driven runs + live agent log)

Install ALL Python deps first (the backend imports the LangGraph agents, so a partial install
will fail with `ModuleNotFoundError: No module named 'langgraph'`). Use one environment:

```bash
cd captureflow
python3 -m venv .venv && source .venv/bin/activate    # recommended
# (if conda is also active, run `conda deactivate` so only .venv is in use)
pip install -r requirements.txt
python -c "import langgraph; print('deps ok')"        # sanity check

# use `python -m uvicorn` (not the bare `uvicorn` script) so it runs the venv's interpreter
cd server && CAPTUREFLOW_DB=../data/captureflow.db python -m uvicorn app:app --reload   # http://localhost:8000
```

> `ModuleNotFoundError: No module named 'langgraph'` almost always means uvicorn ran under a
> different interpreter than the one you installed into (common when conda's base env is also
> active). `python -m uvicorn` and/or `conda deactivate` resolves it.

The user drives the agents and watches them interact, with two human gates and feedback capture:
- `POST /sync` — **Synchronize from Google Drive**: pull the RFP documents from the connected
  Drive folder and run Sector Router + Qualifier (the dashboard's primary source; SAM.gov is greyed
  out as a future source). The Drive mirror lives in `data/live/opportunities.json`.
- `POST /runs` — kick off the supervisor (intake → triage) on the synthetic/SAM path; persists to SQLite.
- `POST /opportunities/{id}/pursue` — **gate 1 approve (bid):** runs Analyst → Architect →
  Writer ⇄ Reviewer → Pricing, then **stops at gate 2** (status `Awaiting pricing`).
- `POST /opportunities/{id}/withdraw` — **gate 1 decline:** records your feedback (for the
  Qualifier) and sets `No-bid`.
- `POST /opportunities/{id}/finalize` — **gate 2 approve:** sets `Submitted`, ready to deliver.
- `POST /opportunities/{id}/revise` — **gate 2 revise:** sends your feedback to the Writer,
  which re-drafts and re-prices (stays at `Awaiting pricing`).
- `GET /runs/{run_id}/stream` — **Server-Sent Events**: live log of every handoff, Pinecone
  retrieval, and LLM/tool call as the opportunity changes hands between agents.
- `POST /opportunities/{id}/email` — email the proposal docs via the Email agent (MCP server
  if `EMAIL_MCP_CMD` is set, else an offline outbox under `data/outbox/`).

Pwin factors are derived from real signals (past-performance CPARS/domain/agency match, won-domain
technical fit, set-aside competition, NAICS fit, and a live price-to-win pass); the weighted Pwin
is computed in code, not by an LLM.

State lives in SQLite locally; swap `CAPTUREFLOW_DB` / `server/db.py` for Supabase/Postgres in
production. The live UI run-console talks to these endpoints.

## Web dashboard (Next.js, USWDS-inspired)

```bash
python3 web/export_snapshot.py     # static snapshot for the initial dashboard view
cd web && cp .env.local.example .env.local && npm install && npm run dev   # http://localhost:3000
```

Dashboard (metrics + searchable table), opportunity detail (agent timeline, Pwin factors,
downloadable Word/Excel artifacts), and a to-do queue. With the backend running (set
`NEXT_PUBLIC_API_URL`), "New run", "Pursue", and "Email" are **live**: the run console streams
the agents interacting in real time. Without the backend, the static snapshot still renders the
dashboard. Deploy on Vercel with project root `web/`. See `web/README.md`.

## Run the whole pipeline (LangGraph)

```bash
pip install langgraph
python3 graph/run_graph.py                 # intake -> triage -> bid gate -> pursuits
python3 graph/run_graph.py --max-bids 2 --naics 541512
```

Two graphs (see CaptureFlow_Design.md sec.3.5):

- Portfolio: `scout -> sector_router -> qualifier -> bid_gate` (pauses at a LangGraph
  `interrupt()`; resume with the human's bid/no-bid decisions).
- Pursuit (one isolated thread per selected RFP):
  `analyst -> architect -> writer <-> reviewer -> pricing -> package`
  (Solution Architect does market_tech RAG → modern stack + BOM, feeding the Writer's
  technical approach and the Pricing agent's cloud ODCs; the Reviewer's `revise` verdict loops
  back to the Writer, bounded).

Both compile with a checkpointer (MemorySaver in the demo; SqliteSaver/Postgres for
persistence), so state survives and the bid gate can pause/resume. Runs fully offline with
the template agents; set keys and switch the agents to `openai` / retriever to `live` for
the production path.

## Seed the registry + build the index

```bash
# 1) SQLite registry (Opportunity table + audit/todo/artifact/run tables)
python3 pipeline/seed_db.py --reset

# 2) Hybrid vector index — dry-run (offline, no keys): writes data/index/
python3 pipeline/load_index.py

# 2b) Live: upsert dense + sparse to Pinecone
export OPENAI_API_KEY=sk-...
export PINECONE_API_KEY=pc-...
python3 pipeline/load_index.py --live
```

The dry-run loader writes a portable local vector store (`data/index/*.jsonl`) with
deterministic dense (hashed, dim 256) and sparse (**BM25**) vectors, so retrieval and the
Writer can be developed fully offline. `--live` swaps in OpenAI `text-embedding-3-large`
(dim 3072) for dense and a Pinecone sparse index — same records, same namespaces.

Sparse uses **BM25** as sparse vectors (documents carry TF-saturation + length-normalization
weights; queries carry IDF), so a Pinecone dotproduct index reproduces the BM25 score.
To re-upsert just the sparse side (e.g., after tuning `k1`/`b`) without paying to re-embed
dense, use:

```bash
python3 pipeline/load_index.py --live --sparse-only
```

> Note: SQLite may fail with "disk I/O error" on some network/FUSE mounts. On a normal
> local disk the default path works; if you hit it, point `--db` at a local path and copy
> the resulting `.db` file where you need it.

## Draft a proposal (Writer + retrieval loop)

```bash
# offline, template provider, drafts the first held-out RFP
python3 agents/writer.py

# pick an RFP; use live Pinecone + OpenAI for adaptive prose
python3 agents/writer.py --notice EFSC-RFP-002 --mode live --provider openai
```

For each section the Writer runs retrieve -> adapt -> ground -> comply, using the RFP's
requirements as the compliance spine. Output goes to `data/drafts/<notice_id>.json` with
per-section text, citations (source chunk ids), and a compliance report (coverage %, gaps).
The held-out RFP's own winning proposal is excluded from the corpus, so the draft is built
from *other* won proposals -- the real test of the capability.

> Template mode is extractive (grounded stitch) for offline plumbing; `--provider openai`
> adapts each requirement into distinct first-person prose. A larger corpus diversifies
> retrieval across requirements.

## Review a draft (compliance / grounding gate)

```bash
python3 agents/reviewer.py --notice EFSC-RFP-001            # review a clean draft -> PASS
python3 agents/reviewer.py --notice EFSC-RFP-001 --break    # inject defects -> REVISE
python3 agents/reviewer.py --notice EFSC-RFP-001 --provider openai   # + Section M LLM-judge
```

The Reviewer independently re-derives compliance coverage from the draft text (it does not
trust the Writer's self-report), checks per-sentence grounding, and assesses Section M factor
coverage. It returns findings (severity-tagged) and a `pass`/`revise` verdict. Hard gates:
no `pass` if mandatory coverage < 100%, grounding < 0.80, or any high-severity finding. In the
graph, `revise` loops back to the Writer (bounded rounds). The `--break` flag demonstrates the
gate catching a dropped requirement and stripped citations.

## Evaluate (held-out gold pairs)

```bash
python3 eval/run_eval.py                          # offline, deterministic metrics
python3 eval/run_eval.py --mode live --provider openai   # + LLM-as-judge
```

Runs every held-out RFP through the Writer and scores the draft against its HIDDEN winning
proposal: compliance coverage, grounding, retrieval domain precision, modernization,
non-plagiarism, and win-theme responsiveness, with pass/fail gates. Writes `eval/results.json`.
The per-RFP table surfaces corpus gaps (e.g., a domain with no won exemplar shows low
retrieval domain precision) -- which is the point of the harness.

> A future step logs these runs to LangSmith as datasets/experiments for tracking over time;
> `--provider openai` already swaps the win-theme metric to an LLM-as-judge score.

## Rendering drafts to documents

Drafts stay as JSON through the pipeline (citations, gaps, compliance are checkable). After the
review gate, render the approved draft to Word:

```bash
pip install python-docx
python3 agents/export_docx.py --notice EFSC-RFP-001   # -> data/exports/<notice>_proposal.docx
```

The exporter builds a Section-L-structured document (Volume I Technical, II Management, III Price)
with a compliance matrix table and a price summary, and **strips the internal `[ch_...]` citation
markers** (they are traceability metadata, not proposal content). The price volume itself is the
`.xlsx` from the Pricing agent. JSON is the canonical agent format; these documents are the final,
post-review deliverables.

## Why paired RFP↔proposal data?

We generate a **synthetic RFP first, then a winning proposal that answers it**. That keeps
proposals genuinely responsive and gives us **held-out gold pairs**: hide some winning
proposals from the corpus, run the pipeline on their RFPs using only the remaining corpus,
and score the draft against the hidden reference (compliance coverage, grounding, retrieval
relevance, win-theme responsiveness, modernization, non-plagiarism). See
`../CaptureFlow_Data_and_Generation.md`.
```
