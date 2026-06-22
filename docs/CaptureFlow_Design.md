# CaptureFlow — A Multi-Agent System for Federal Opportunity & Proposal Management

**Project:** Gen AI Academy — Agentic Course, Project 3
**Author:** Mohan
**Date:** June 20, 2026
**Status:** Design / options for review (no code yet)

---

## 1. The one-line pitch

CaptureFlow watches public federal opportunity feeds, qualifies and ranks the ones that fit your company, pauses for a human bid/no-bid decision, and — once you say "bid" — shreds the RFP into a compliance matrix and drafts a compliant proposal grounded in your past winning proposals and modern technology choices.

It is intentionally **narrow and end-to-end**: a user can paste a NAICS code and a few keywords and, within one session, get a ranked opportunity list, a one-click bid decision, and a first-draft proposal with citations. Advanced under the hood, simple at the surface.

---

## 2. Why this shape

You asked for something advanced but instantly usable, useful to any federal services contractor, and centered on opportunity → bid decision → proposal. CaptureFlow is **company-agnostic**: all firm-specific behavior lives in a single configurable Company Profile, so nothing about any particular employer is baked into the system. The federal capture lifecycle maps almost perfectly onto a multi-agent pipeline with one mandatory human gate:

| Capture lifecycle stage | What a human does today | What an agent does in CaptureFlow |
|---|---|---|
| Find opportunities | Search SAM.gov daily | **Scout** agent polls SAM.gov API |
| Qualify / categorize | Eyeball fit, gut-feel Pwin | **Qualifier** agent scores + ranks |
| **Bid / no-bid** | **Capture review meeting** | **Human-in-the-loop interrupt** |
| Shred the RFP | 5–7 days per 200-page RFP | **Analyst** agent builds compliance matrix |
| Pick the tech approach | SME brainstorm | **Solution Architect** agent (RAG over market tech) |
| Write the proposal | Weeks of drafting | **Writer** agent (RAG over past proposals) |
| Check compliance | Pink/red team review | **Reviewer** agent vs. Section M |

The single most important design decision: **the human gate sits between qualification and proposal work**, so the system never burns expensive generation on opportunities you won't pursue. This is exactly what LangGraph's `interrupt` + checkpointer primitives are built for.

Industry data point for context: manual RFP shredding takes proposal teams 5–7 days for a 200-page solicitation; teams using AI extraction report ~60% time reduction on requirement analysis. That is the headline value CaptureFlow demonstrates.

---

## 3. Multi-agent architecture

### 3.1 Topology — supervisor + specialists

```mermaid
flowchart TD
    U([User: NAICS + keywords + company profile]) --> S{{Supervisor / Orchestrator}}

    S --> A1[Scout Agent<br/>SAM.gov intake]
    A1 --> SR[Sector Router<br/>tag Defense / Nat-Sec / Civil<br/>load sector profile]
    SR --> A2[Qualifier Agent<br/>sector-weighted Pwin + ranking]
    A2 --> ELIG{Sector eligibility<br/>gate}
    ELIG -- clearance/ITAR gap --> ARCH
    ELIG -- eligible --> HITL{{⛔ HUMAN GATE<br/>Bid / No-Bid<br/>LangGraph interrupt}}

    HITL -- No-bid --> ARCH[(Archive + memory:<br/>why we passed)]
    HITL -- Bid --> A3[Analyst Agent<br/>RFP shred → compliance matrix]
    A3 --> A4[Solution Architect Agent<br/>RAG: modern tech mapping + BOM]
    A4 --> A5[Writer Agent<br/>RAG: past proposals → draft]
    A4 --> A7[Pricing Agent<br/>cost model + Excel price volume]
    A5 --> A6[Reviewer Agent<br/>compliance + Section M check]
    A6 -- gaps found --> A5
    A6 -- clean --> PR{{⛔ HUMAN GATE<br/>Pricing & final review}}
    A7 --> PR
    PR -- approved --> OUT([Final package: proposal + compliance matrix<br/>+ price volume .xlsx + Pwin memo])

    subgraph Shared services
        PC[(Pinecone<br/>RAG namespaces)]
        CK[(Checkpointer<br/>SQLite/Postgres)]
        MEM[(Long-term memory)]
        LS[(LangSmith<br/>tracing + evals)]
    end

    A3 -.-> PC
    A4 -.-> PC
    A5 -.-> PC
    S -.-> CK
    HITL -.-> MEM
    A6 -.-> LS
```

### 3.2 The agents (roles, tools, model tier)

Each agent is a LangChain agent (tool-calling) wrapped as a LangGraph node. Model tier is chosen per task to control cost — cheap open models for extraction/classification, stronger models for reasoning and drafting.

**1. Supervisor / Orchestrator** — Owns the graph state, routes between agents, decides when the workflow is "done," surfaces the interrupt to the human. Not a heavy LLM call; mostly conditional edges + a light router model.

**2. Scout (Intake)** — Tools: SAM.gov `opportunities/v2/search` (filter by NAICS `ncode`, set-aside `typeOfSetAside`, keywords, posted-date window, response deadline). Normalizes and dedupes notices, fetches the description endpoint, and stores attachment links. *Model tier: small/cheap (Nebius or Fireworks open model) — this is parsing, not reasoning.*

**2b. Sector Router** — Tags every opportunity as **Defense / National Security (Intel) / Civil** from the SAM.gov organization hierarchy (deterministic lookup first, LLM fallback only for ambiguous cases), then loads the matching **sector profile** into state (eligibility gates, Pwin weights, security baseline, RAG filter). Drives all downstream sector-specific behavior. *Model tier: none for the common case (table lookup); cheap model only for ambiguous routing.* See §3.3.

**3. Qualifier (Triage)** — Scores each opportunity against the company profile and computes a preliminary **Pwin** using the **sector-specific weights** from the loaded profile (see §6). Categorizes (e.g., "core fit / adjacent / stretch"), flags set-aside eligibility and incumbents, ranks the list. A **sector eligibility gate** auto-flags likely no-bids (e.g., TS/SCI or cleared-facility gaps on Intel work) *before* the human gate. *Model tier: mid (OpenAI gpt-class) for judgment with a structured-output schema.*

**4. 🚦 Human Gate — Bid/No-Bid** — Not an LLM. A LangGraph `interrupt()` that presents the ranked opportunities + Pwin rationale and waits. Human picks **Bid / No-bid / Need more info** per opportunity, optionally edits the rationale. Decision + reasoning are written to long-term memory so the system learns your preferences. (See §5.)

**5. Analyst (RFP Shred)** — Downloads RFP attachments, extracts every "shall/must/will" into a numbered **compliance matrix**, separates Section L (instructions), Section M (evaluation criteria), and Section C/SOW (scope). Output is a structured matrix, not prose. *Model tier: mid, with long-context for big PDFs; cheap model for the first-pass extraction.*

**6. Solution Architect** — For each technical requirement, queries the **market-tech knowledge base** in Pinecone and recommends a modern stack, explicitly mapping legacy → modern (e.g., "ingestion pipeline" → Kafka/Kinesis + Spark/Glue + a lakehouse, rather than on-prem Hadoop). Produces a defensible "why this tech" rationale tied to the requirement. *Model tier: strong (reasoning).*

**7. Writer (Proposal Drafter)** — Drafts proposal sections grounded in: the compliance matrix (so every requirement is addressed), RAG over the **past-proposals corpus** (voice, structure, win themes), and the Solution Architect's recommendations. Emits sections with inline citations to source chunks. *Model tier: strong.*

**8. Reviewer (Compliance/Color Team)** — Checks the draft against the compliance matrix (coverage %) and Section M evaluation factors, flags unaddressed "shall" statements and ungrounded claims, and loops back to the Writer up to N times. *Model tier: mid, LLM-as-judge with a rubric.*

**9. Pricing Agent** — Builds the **cost/price volume** as an Excel workbook attachable to the proposal. Determines the contract type (FFP / T&M / cost-plus) from Section L/B, builds a labor basis-of-estimate against the company **rate card**, maps costs to CLINs, applies indirect rates + fee + multi-year escalation, and folds the Solution Architect's **bill of materials** (cloud/licenses) in as Other Direct Costs. Also computes a **price-to-win (PTW)** check that feeds the `price_competitiveness` Pwin factor. Output is a structured price model plus a formatted `.xlsx`, generated via the xlsx skill. Runs **in parallel with the Writer** (both consume the Architect's blueprint) and converges at a mandatory **pricing/final human gate** before the package is assembled. *Model tier: mid for reasoning; deterministic math in spreadsheet formulas, not the LLM.* See Technical Design for the full spec.

### 3.3 Sector-aware handling

The federal market splits into three broad, industry-standard segments, and an opportunity must be handled differently depending on which it belongs to. CaptureFlow keeps **one set of agents** but injects a **sector profile** into state, so each agent reasons in the right context rather than maintaining three parallel pipelines.

**Default federal taxonomy (public, generic — not tied to any firm):** **Defense**, **National Security / Intelligence**, and **Federal Civilian**. Underlying markets (Space, Homeland Security, Health, Transportation, Energy, etc.) roll up into these three and are kept as finer-grained tags. This taxonomy is the public structure of the U.S. federal market; it ships as a sensible default and is **fully overridable in the Company Profile** (see §3.4) so any contractor can define the sectors, agencies, and weights that match their own footprint.

**Classification is deterministic-first.** SAM.gov returns the full issuing-org hierarchy (department → sub-tier → office) on every notice. The Sector Router maps that to a sector via lookup (DoD / Army / Navy / Air Force / Space Force → **Defense**; ODNI / NSA / NGA / DIA / CIA → **National Security**; Treasury / HHS / VA / DOT / DOE → **Civil**). Only ambiguous cases fall through to an LLM call. This is cheap, auditable, and accurate.

**What changes by sector:**

| Dimension | Defense | National Security / Intel | Civil |
|---|---|---|---|
| Source & visibility | Mostly SAM.gov | Often **not** on public SAM.gov (classified / restricted portals) — flag "likely off-SAM" | Almost all on SAM.gov |
| Hard eligibility gates | Facility clearance, ITAR/export control | TS/SCI + poly staffing, cleared facility — often disqualifying if not held | Section 508, FedRAMP, socioeconomic set-asides |
| Pwin weighting | Incumbency + past performance dominate | Cleared workforce + customer relationships dominate | Modernization discriminators + price competitiveness |
| Security baseline (Solution Architect) | DoD Impact Levels IL4/5/6, DISA SRG | IC ICD 503, classified cloud (e.g., C2S / secret regions) | FedRAMP Moderate/High, Cloud Smart |
| RAG retrieval filter | Defense past performance only | Cleared/intel past performance only | Relevant civil agency |

**Sector profile (config object injected into state):**

```python
SECTOR_PROFILES = {
  "defense": {
    "pwin_weights": {"incumbency": .30, "past_performance": .25, "technical_fit": .20, ...},
    "eligibility_gates": ["facility_clearance", "itar"],
    "security_baseline": "DoD IL5 / DISA SRG",
    "rag_filter": {"sector": "defense"},
  },
  "national_security": {
    "pwin_weights": {"cleared_workforce": .30, "customer_relationship": .25, ...},
    "eligibility_gates": ["ts_sci_staff", "cleared_facility"],
    "security_baseline": "IC ICD 503 / classified cloud",
    "rag_filter": {"sector": "intel"},
    "notes": "Many opps off public SAM.gov; route to classified-capture team rather than auto-draft.",
  },
  "civil": {
    "pwin_weights": {"modernization_fit": .25, "price_competitiveness": .25, "past_performance": .20, ...},
    "eligibility_gates": ["section_508", "fedramp"],
    "security_baseline": "FedRAMP Moderate/High",
    "rag_filter": {"sector": "civil"},
  },
}
```

The profile parameterizes the Qualifier (weights), the eligibility gate, the Solution Architect (security baseline), and Pinecone retrieval (metadata filter) — all from one object.

**Known limitation (state this in the write-up):** a large share of Intelligence work never appears on public SAM.gov (classified / restricted channels). A publicly-fed agent will therefore over-index on Defense and Civilian opportunities. So the Intel branch deliberately focuses on **eligibility-gating + "route to classified-capture team"** rather than full auto-drafting.

### 3.4 Company Profile — the only firm-specific input

Everything specific to a contractor lives in **one user-supplied config file** (YAML/JSON). The codebase ships with a generic example profile and the synthetic corpus; users drop in their own. Nothing about any employer is hardcoded.

```yaml
company_profile:
  name: "Example Federal Services Co."        # display only
  naics_focus: ["541512", "541511", "541519"]
  certifications: []                           # e.g. small-business, 8(a) — empty for a large prime
  clearances_held: ["facility_ts", "ts_sci_staff"]
  target_agencies: ["DoD", "VA", "HHS"]
  sectors:                                     # overrides the default taxonomy
    defense:        { pwin_weights: {...}, eligibility_gates: [...], security_baseline: "...", rag_filter: {...} }
    national_security: { ... }
    civil:          { ... }
  corpus_path: "./data/synthetic_proposals"    # the firm's own past-proposal corpus
```

The repo's default profile is a fictional **"Example Federal Services Co."** This makes CaptureFlow a reusable, open product rather than an internal tool — the right framing for a public release (see §14).

### 3.5 Two-level architecture: Portfolio loop vs. Pursuit pipeline

CaptureFlow is really **two graphs**, not one — and they run on very different cadences. (The §3.1 diagram is the logical end-to-end; physically it splits here.)

**1. Portfolio loop — batch intake + triage, runs on a schedule (cheap, frequent).**

```mermaid
flowchart LR
    SCH[(Scheduler:<br/>daily poll)] --> SC[Scout<br/>SAM.gov delta query]
    SC --> FO{{Supervisor:<br/>Send fan-out}}
    FO -->|each new opp, bounded| TQ[Sector Router + Qualifier]
    TQ --> RD[reduce → ranked list]
    RD --> GATE{{⛔ Bid/no-bid gate<br/>human picks subset}}
    GATE -->|selected| SPawn[spawn Pursuit threads]
```

**2. Pursuit pipeline — per selected RFP, one isolated thread each (heavy, rare).**

```mermaid
flowchart LR
    P0([Pursuit thread: one RFP]) --> AN[Analyst] --> AR[Solution Architect]
    AR --> WR[Writer]
    AR --> PRz[Pricing]
    WR --> RV[Reviewer] --> WR
    RV --> PG{{⛔ Pricing/final gate}}
    PRz --> PG
    PG --> PKG([Final package])
```

The expensive work only ever runs on the few opportunities that clear the human gate — that's the cost-smart design.

**When does it run, and how does it notice new RFPs?** The Supervisor does **not** watch SAM.gov. A **scheduler** (cron, a scheduled task, or LangGraph Platform cron jobs) triggers the Portfolio loop on a cadence (e.g., daily at 6am); a user can also kick it off manually. Each run, **Scout queries SAM.gov with a date window** (`postedFrom`/`postedTo`) and **dedupes against the Opportunity Registry** — a small persistent store of every `notice_id` already seen and its status. Only the **delta** (new or amended notices) is fanned out to triage. In-flight Pursuit threads run independently, so a new poll never disturbs proposals already in progress. (Full mechanism: Technical Design §2.1.3.)

**Your scenario, concretely:**

- **06/20 — first run.** Registry is empty (cold start uses a lookback window), so all **20** notices are "new" → triaged → human bids **5** → 5 Pursuit threads spawn (these may run for days).
- **06/21 — next scheduled run.** Scout queries `postedFrom=06/20`, gets 25; the registry already holds the 20, so only **5 new** are detected → only those 5 go to triage and surface at the bid gate. The 5 pursuits from 06/20 keep running, untouched.

So "who knows there are 5 more?" → the **scheduled trigger wakes the Portfolio loop, and the Scout's date-windowed query + the Opportunity Registry dedup identify the 5 new ones.** The Supervisor is *woken by the schedule*; it discovers nothing on its own.

---

## 4. LangGraph state machine design

### 4.1 Shared state (sketch)

```python
class CaptureState(TypedDict):
    company_profile: dict            # NAICS, capabilities, clearances, past agencies
    search_params: dict              # ncode, set-aside, keywords, date window
    opportunities: list[Opportunity] # scouted + qualified; each carries sector + pwin + category
    sector_profile: dict             # active SECTOR_PROFILES entry for selected_notice (weights, gates, baseline, rag_filter)
    bid_decisions: dict[str, Decision]  # notice_id -> {decision, rationale, by}
    selected_notice: Optional[str]
    compliance_matrix: list[Requirement]   # numbered shall/must items, L/M/C tagged
    tech_recommendations: list[TechRec]
    draft_sections: dict[str, DraftSection] # with citations
    review_findings: list[Finding]
    revision_count: int
    price_model: Optional[PriceModel]        # contract type, CLINs, labor BOE, ODCs, fee, escalation, PTW
    price_workbook_path: Optional[str]       # generated .xlsx price volume
    final_approval: Optional[Decision]       # human pricing/final gate outcome
```

### 4.2 Why LangGraph specifically

- **State machine + conditional edges** give you the supervisor routing and the Writer↔Reviewer loop cleanly.
- **Checkpointer** (SQLite for dev, Postgres for "production") persists state per `thread_id`, so a capture pursuit survives restarts and the human can come back hours later to make the bid decision. This is the backbone of the HITL gate.
- **`interrupt()`** pauses the graph at the bid/no-bid node and serializes state; resuming with `Command(resume=...)` continues from exactly that point, skipping already-run nodes.
- **LangSmith** auto-traces every node, tool call, and token — your eval and debugging surface (§7).

LangGraph 1.0 (GA Oct 2025) is stable and production-grade for exactly this pattern, so you are on solid, current footing.

---

## 5. Memory design — my recommendation

You gave me latitude on mem0. Here's the call:

**Use three distinct memory layers, and do NOT reach for mem0 in the MVP.**

1. **Workflow state → LangGraph checkpointer.** Per-pursuit short-term state (the `CaptureState` above). Built in, free, homogeneous with the stack.
2. **Document knowledge → Pinecone.** Past proposals, past performance, market tech. This is RAG, not "memory" in the agent sense (§6).
3. **Cross-session preferences → LangGraph Store (BaseStore) first; mem0 only if you want the wow factor.** This is where "the system learns what Mohan tends to bid on" lives: reviewer decisions, recurring win themes, agencies you favor/avoid.
4. **Portfolio state → Opportunity Registry (persistent table or Store namespace).** Tracks every `notice_id` ever seen, its version hash, and status (new/triaged/bid/in_pursuit/submitted). This is what makes the scheduled daily poll *incremental* — it's how the system knows which RFPs are new vs. already actioned (§3.5, Technical Design §2.1.3).

**Recommendation:** Start with the LangGraph **Store** for preference memory — one fewer external dependency, keeps the stack coherent, and is plenty for a course demo. **Add mem0 in Phase 3 as an enhancement** specifically for automatic extraction of reviewer preferences across sessions (its sub-second recall and automatic fact-extraction are genuinely nice there). Framing it as an optional, swappable layer also gives you a clean thing to talk about in your write-up: *why* you chose built-in memory over a managed service, with a concrete upgrade path. That tradeoff discussion is exactly the kind of thing that scores well.

---

## 6. RAG design (your graders care most about this)

### 6.1 Pinecone namespaces (one index, partitioned)

| Namespace | Contents | Used by | Key metadata |
|---|---|---|---|
| `past_proposals` | Synthetic past proposals, chunked by section | Writer | agency, naics, win/loss, section_type, year |
| `past_performance` | CPARS-style project write-ups | Writer, Qualifier | agency, domain, contract_value, role |
| `market_tech` | Curated modern-tech KB w/ legacy→modern mapping | Solution Architect | tech_domain, maturity, legacy_alt |
| `boilerplate` | Reusable corporate/win-theme content | Writer | topic, reusable |

### 6.2 Techniques that make this "RAG quality," not toy RAG

- **Metadata-filtered retrieval.** A DoD cloud RFP retrieves only DoD + cloud + *won* proposal chunks. Filtering before similarity search is the single biggest quality lever.
- **Hierarchical / two-stage retrieval.** First pull relevant *sections*, then re-retrieve fine-grained chunks within them — better for long, nested RFP requirements than flat top-k.
- **Compliance-grounded generation.** The Writer is constrained to address each requirement in the matrix; retrieval is keyed off the *requirement text*, so coverage is structural, not hoped-for.
- **Inline citations + grounding check.** Every generated claim carries a source chunk id; the Reviewer flags ungrounded sentences. This is your hallucination guardrail and a clean eval target.
- **The legacy→modern mapping.** The `market_tech` namespace explicitly encodes "if the RFP asks for X (e.g., a Hadoop-era ingestion pipeline), modern equivalents are Y/Z with these tradeoffs." This directly implements the Bedrock-vs-Hadoop example you described, and it's a differentiator most RFP tools don't have.

### 6.3 Embeddings & models

OpenAI `text-embedding-3-large` (or a cheaper open embedding model via Nebius/Fireworks if you want to show cost-tiering) into Pinecone. Generation on OpenAI for the Writer/Architect; cheap open models on Nebius/Fireworks for extraction and classification.

---

## 7. Human-in-the-loop + evaluation (your 2nd priority)

### 7.1 The bid/no-bid gate

- Implemented as a LangGraph `interrupt()` at the gate node. The graph serializes, the UI shows ranked opportunities + Pwin breakdown + Scout's evidence, and the human decides.
- **Resumability** via checkpointer + `thread_id`: the reviewer can leave and resume later. Decisions and free-text rationale flow into preference memory (§5).
- **Second gate — pricing & final review.** Before the package is assembled, a human pricing authority reviews the draft proposal *and* the generated price volume (`.xlsx`), can adjust rates/fee, and approves. Same `interrupt()` mechanism. Only after this approval is the final package emitted.

### 7.2 Pwin scoring — who computes it, and how

**Ownership:** the **Qualifier agent** proposes each factor's score (0–1) with grounded evidence; the **weighted sum is computed in code**, never by the LLM (so the math is deterministic and auditable); the **human can override** any factor or the final number at the bid/no-bid gate. The `price_competitiveness` factor is supplied by the **Pricing agent's** price-to-win check.

```
Pwin = Σ (factor_score × sector_weight)      # computed in code, not by the LLM
factors: customer_knowledge, past_performance_fit, technical_fit,
         competition_intensity, incumbent_status, set_aside_eligibility,
         price_competitiveness   ← from Pricing agent (PTW)
```

Weights come from the active `sector_profile` (config, not hardcoded); the memo shows the full breakdown so the human gate is informed, not blind. Over time, calibrate weights against logged bid/win outcomes (a LangSmith eval, §7.3).

### 7.2a Pwin vs. Price-to-Win (PTW) — they're different

- **Pwin** = probability of *winning* the award (the factor model above).
- **PTW** = the *price* the market/competition implies you'd need to be competitive. The Pricing agent estimates PTW from the solution BOM, labor basis-of-estimate, and (where available) the government estimate / historical awards, then expresses the gap as the `price_competitiveness` score that feeds Pwin. So pricing isn't a separate silo — it closes the loop back into the win-probability.

### 7.3 LangSmith evals

- **Tracing:** every agent, tool, retrieval, and token captured automatically.
- **Eval datasets:**
  - *Shred accuracy* — golden compliance matrices: did the Analyst capture every "shall"? (recall/precision).
  - *Retrieval quality* — relevance@k on labeled requirement→chunk pairs.
  - *Draft quality* — LLM-as-judge against a rubric mirroring Section M (responsiveness, compliance, clarity).
  - *Grounding* — % of generated sentences with a valid citation.
  - *Pwin calibration* — predicted Pwin vs. simulated outcomes.
- **Guardrail gates in CI:** block "done" if compliance coverage < 100% of mandatory items or grounding < threshold.

### 7.4 Decision thresholds — when an opportunity advances to proposal

Advancement is gated in three layers; **nothing reaches the proposal stage automatically** — the human bid/no-bid gate is always required. The thresholds shape the *recommendation* the human sees.

1. **Hard eligibility gate (auto no-bid).** Any failed sector eligibility gate (e.g., required clearance/facility not held, ineligible set-aside, ITAR gap) → `no_bid_ineligible`, regardless of Pwin. These never reach the human as "bid" candidates.

2. **Pwin band (recommendation, configurable in Company Profile).** Default bands:
   - `Pwin < 0.25` → **recommend no-bid**
   - `0.25 ≤ Pwin < 0.40` → **borderline — needs review** (capture gaps highlighted)
   - `Pwin ≥ 0.40` → **recommend bid**
   These are defaults; risk appetite varies by firm and sector, so they live in config.

3. **Expected-value check (optional, smarter gate).** Rather than Pwin alone, weigh the prize against the cost to chase it:
   ```
   pursue if  Pwin × contract_value × margin  >  k × estimated_B&P_cost
   ```
   This stops the system from recommending low-value bids with high Pwin (cheap to win, not worth it) and surfaces high-value bids worth investing in. `k` and `margin` are config.

**The gate itself:** opportunities at/above threshold (and passing eligibility) are presented to the human, ranked, with the Pwin breakdown and EV. The human's **bid** decision is the *only* thing that moves an opportunity into the Analyst→Architect→Writer/Pricing proposal pipeline.

---

## 8. Data plan

- **Opportunities: live SAM.gov.** Free API key (instant), endpoint `https://api.sam.gov/prod/opportunities/v2/search`, filters for NAICS, set-aside, keywords, dates. Mind the rate limits (free tier is low — cache aggressively; one daily poll is plenty for a demo).
- **Proposal corpus: synthetic.** Generate ~20–30 synthetic past proposals across 3–4 domains (data engineering, cloud migration, cyber, custom software), each with realistic sections (technical approach, management, staffing, past performance) and win/loss labels. **Zero proprietary or employer data — entirely machine-generated** — safe for a course project and a public release, and fully demoable.
- **Market-tech KB: curated public info.** ~30–50 entries with legacy→modern mappings and tradeoffs. This can be real, public, non-sensitive content.
- A small **synthetic-data generation script** (itself LLM-driven) is part of the deliverable and makes a nice talking point. **Full methodology — how won proposals are generated and how they're reused to draft a new proposal, plus the held-out-pair eval — is in `CaptureFlow_Data_and_Generation.md`.**

---

## 9. Tech stack (honoring your stated tools)

| Layer | Choice |
|---|---|
| Orchestration | **LangGraph** state machine, conditional edges, Writer↔Reviewer loop |
| Agents/tools | **LangChain** tool-calling agents |
| Persistence | LangGraph **checkpointer** (SQLite dev → Postgres) |
| HITL | LangGraph **`interrupt()`** + `Command(resume=...)` |
| Vector DB / RAG | **Pinecone** (namespaces + metadata filters) |
| LLMs | **OpenAI** (reasoning/drafting), **Nebius / Fireworks** (cheap extraction/classification) |
| Embeddings | OpenAI `text-embedding-3-large` (or open model via Nebius/Fireworks) |
| Memory | LangGraph **Store** (MVP) → **mem0** (optional Phase 3) |
| Observability/Eval | **LangSmith** tracing + eval datasets |
| Data source | **SAM.gov** Opportunities API (live) |
| UI (optional) | Streamlit or a thin FastAPI + simple front-end for the gate |

---

## 10. Three scoping options

### Option A — Lean MVP (fastest to a working demo)
Linear graph, 4 nodes: Scout → Qualifier → **Human gate** → Writer. Pinecone RAG over the synthetic proposal corpus. SQLite checkpointer. LangSmith tracing on. No separate shred or solution-architect agent (the Writer does a light shred inline).
*Good if time is tight. Demonstrates the core loop and HITL.*

### Option B — Standard (recommended) ⭐
Supervisor + specialists exactly as in §3: Scout, **Sector Router** (+ sector profiles), Qualifier, **Bid/no-bid gate**, Analyst (full compliance matrix), Solution Architect (market-tech RAG, legacy→modern + BOM), Writer, Pricing agent (Excel price volume), Reviewer (compliance loop), **pricing/final gate**. LangGraph Store memory. LangSmith eval datasets for shred + grounding + draft quality. Streamlit UI for the gate.
*Hits all three of your priorities — RAG quality, HITL+eval, end-to-end usability — without over-engineering.*

### Option C — Advanced (stretch)
Everything in B, plus: mem0 reviewer-preference learning; a second human gate at proposal review; a price-to-win module; a portfolio dashboard across multiple opportunities; scheduled daily SAM.gov polling that surfaces new fits each morning; richer eval/calibration.
*Impressive but more moving parts; pursue features incrementally on top of B.*

**My recommendation: build B, structured so A is the first runnable milestone and C items are clearly-scoped add-ons.**

---

## 11. Phased build plan (maps to Option B)

1. **Foundations** — repo, env, SAM.gov key, Pinecone index, LangSmith project, model clients (OpenAI + Nebius/Fireworks).
2. **Synthetic data** — generation script → load `past_proposals`, `past_performance`, `market_tech` namespaces.
3. **Scout + Sector Router + Qualifier** — live SAM.gov intake, sector tagging from org hierarchy, sector-weighted Pwin scoring, eligibility gate, ranking. (Milestone: sector-tagged ranked list from a real NAICS.)
4. **Human gate** — `interrupt()` + checkpointer + minimal UI. (Milestone: end-to-end pause/resume bid decision.)
5. **Analyst** — RFP shred → compliance matrix from real attachments.
6. **Solution Architect + Writer** — market-tech RAG + grounded draft with citations + BOM.
7. **Reviewer loop** — compliance coverage + grounding gate.
8. **Pricing agent + pricing/final gate** — cost model + Excel price volume; second HITL approval; assemble final package.
9. **LangSmith evals** — datasets + CI guardrails.
10. **Polish** — Streamlit flow, demo script, write-up of design tradeoffs (incl. the mem0 decision).

---

## 12. Open questions / risks

- **SAM.gov rate limits** are real (low free tier). Plan: cache responses, one scheduled poll per day, and a "demo mode" with a saved sample payload so a live demo never breaks on a rate-limit error.
- **Attachment parsing variance.** RFP PDFs are messy (scans, tables). The Analyst needs a robust PDF/OCR path; budget time here, or constrain the demo to text-based RFPs first.
- **Synthetic-corpus realism.** Garbage in → bland proposals. Worth investing in good synthetic proposals so the RAG output is convincing.
- **Cost control.** Strong models on every node gets expensive; the tiering (cheap open models for extraction) is deliberate — keep it.
- **Scope creep.** C is tempting. Lock B; treat C as bonus.

---

## 13. What I'd want from you next

1. Confirm **Option B** (or pick A/C).
2. Confirm the **synthetic corpus domains** (suggested: data engineering, cloud migration, cyber, custom software) and roughly how many proposals.
3. Confirm **memory approach** (LangGraph Store now, mem0 later — or go mem0 from the start).
4. Then I'll scaffold the repo: graph skeleton, state schema, agent stubs, Pinecone loaders, and the synthetic-data generator — runnable end-to-end with mock data first, then wired to live SAM.gov.

---

## 14. Public release & company-agnostic positioning

CaptureFlow is built to be released publicly (e.g., on LinkedIn / GitHub) as an independent, reusable project. The design keeps it cleanly separable from any employer:

- **No firm-specific logic in code.** All contractor specifics live in the user-supplied **Company Profile** (§3.4). The repo ships only a fictional *"Example Federal Services Co."* default and a generic federal taxonomy that is public knowledge.
- **No proprietary data.** Opportunities come from the **public SAM.gov API**; the proposal corpus is **100% machine-generated synthetic** data. No employer documents, win/loss records, pricing, or internal methods are used.
- **Neutral framing.** Position it as a general-purpose GovCon capture/proposal accelerator. Avoid implying employer endorsement, avoid using any employer name, logo, or internal terminology in the repo, README, demo, or LinkedIn post.
- **Permissive license + clear authorship.** Ship under a permissive open-source license (e.g., MIT/Apache-2.0) with a short note that it's a personal/educational project built independently with public tools and data.
- **Suggested one-line description:** *"An open, multi-agent assistant that turns public federal opportunities into a bid/no-bid decision and a first-draft proposal — built with LangGraph, Pinecone, and LangSmith."*

**Before you publish — a practical checklist (not legal advice):**

1. Review your employer's **IP-assignment and outside-activities/moonlighting policy**; many cover work "related to the business of the company," which federal capture arguably is.
2. Build it **on your own time and equipment**, not on company devices, networks, or accounts.
3. Use **only public data** and **synthetic** content — never anything sourced from your employer.
4. Don't use the employer's **name, marks, or confidential methods** anywhere in the project.
5. When in doubt, a quick **written OK from your manager or ethics/legal office** removes the ambiguity entirely.

I'm not a lawyer and this isn't legal advice — the above is the conservative engineering posture. For a binding answer on your specific employment agreement, check with your employer's ethics/legal team.
