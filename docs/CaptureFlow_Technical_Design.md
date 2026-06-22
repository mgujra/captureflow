# CaptureFlow — Technical Design (Agents, Guardrails, RAG, MCP)

**Companion to:** `CaptureFlow_Design.md`
**Date:** June 20, 2026
**Scope:** Per-agent system prompts, guardrails, policies; RAG retrieval architecture; Solution Architect tooling + MCP setup.

---

## 0. Conventions used across all agents

- **Every agent is a LangChain tool-calling agent** wrapped as a LangGraph node. It receives the shared `CaptureState` (read), does its job, and returns a **typed partial state update** (write).
- **Structured output is mandatory.** Each agent emits a Pydantic model, not free text. This is the single biggest guardrail — it makes outputs validatable, testable, and traceable in LangSmith.
- **Model tiers** (so cost matches difficulty):
  - **Cheap** = open model on Nebius/Fireworks (Llama/Qwen class) — extraction, classification, parsing.
  - **Mid** = OpenAI `gpt-4o`/`o4-mini` class — judgment, scoring, LLM-as-judge.
  - **Strong** = OpenAI reasoning model (`o`-series / `gpt-4.1` class) — solutioning and drafting.
- **System prompts below are the actual seed text** (trimmed for the doc). They share a common preamble (§1.1).

---

## 1. Cross-cutting guardrails & policy layer

Guardrails and policies are **not** per-agent afterthoughts; they're a shared layer every node passes through.

### 1.1 Shared system-prompt preamble (prepended to every agent)

```
You are a specialized agent inside CaptureFlow, an assistant for U.S. federal
capture and proposal work. Operate ONLY within your assigned role.

NON-NEGOTIABLE RULES:
1. Use ONLY information from (a) the provided state, (b) tool results, and
   (c) retrieved context. Never invent facts, agency names, dates, prices,
   citations, or past-performance claims. If you lack grounding, say so.
2. All data here is PUBLIC (SAM.gov) or SYNTHETIC. If any input appears to be
   classified, ITAR/export-controlled, or contains real PII, STOP and emit
   `policy_flag = "sensitive_content"` instead of processing it.
3. Return ONLY the structured schema you are given. No prose outside it.
4. Stay in role. Do not perform another agent's job; hand off via your output.
5. Surface uncertainty explicitly with a confidence score and rationale.
```

### 1.2 Guardrail types

| Guardrail | Where | Mechanism |
|---|---|---|
| **Schema validation** | Output of every agent | Pydantic; auto-repair retry on parse failure (max 2) |
| **Grounding / anti-hallucination** | Qualifier, Analyst, Architect, Writer | Every factual claim carries a `source_id`; Reviewer rejects ungrounded sentences |
| **Sensitive-content gate** | All agents (input) | Classifier + regex for classification markings, ITAR terms, PII; routes to `policy_flag` |
| **Compliance coverage** | Reviewer | Hard gate: 100% of mandatory "shall" items must be addressed before "done" |
| **Cost budget** | Supervisor | Per-run token/$ ceiling; downgrade model tier or pause if exceeded |
| **Loop bound** | Writer↔Reviewer | `revision_count` capped at N (default 3), then escalate to human |
| **Tool allowlist** | Architect (MCP) | Only read-only MCP tools; no provisioning/write scopes (§5) |
| **HITL escalation** | Supervisor | Low-confidence or policy-flag → route to human instead of proceeding |

### 1.3 Policies (the rules that *steer* agents, separate from hard guardrails)

- **Routing policy** — supervisor decides next node from state (sector, confidence, decision).
- **Retrieval policy** — always metadata-filter by sector/agency first; hybrid search + rerank; cite top-k (§4).
- **Citation policy** — no generated claim without a `source_id` resolvable to a chunk or tool result.
- **Model-tier policy** — start cheap; escalate tier only on low confidence or complex reasoning.
- **Data-handling policy** — public + synthetic only; sensitive content is flagged, never processed.
- **Human-authority policy** — the human bid/no-bid decision always overrides agent recommendation; agents inform, never decide the bid.
- **Tool-use policy** — cloud MCP tools are read-only (pricing, docs, IaC schema); no resource creation, ever.

---

## 2. Per-agent technical specs

For each: **role → system prompt (seed) → input → output schema → tools → guardrails/policies → model tier.**

### 2.1 Supervisor / Orchestrator

- **Role:** Route between agents from state; enforce cost budget and HITL escalation. Mostly conditional edges + a light router LLM for ambiguous routing.
- **System prompt (seed):**
  ```
  You are the Orchestrator. Given the current CaptureState, choose the next
  step from the allowed set: {scout, sector_router, qualifier, human_gate,
  analyst, architect, writer, reviewer, done}. Choose based on what is missing
  or unresolved. If any item has policy_flag set, route to human_gate. If
  confidence on the prior step < 0.6, route to human_gate. Output only the
  routing decision and a one-line reason.
  ```
- **Output:** `RouteDecision{ next: str, reason: str }`
- **Tools:** none (pure routing). **Guardrails:** allowlisted `next` values only. **Policy:** routing + cost + HITL escalation. **Tier:** mid (or rules-only).

#### 2.1.1 Supervisor execution model

The Supervisor is **event-driven, not a daemon**. It does not run on a timer or poll; it is a graph node that executes each time control returns to it and then routes onward.

- **Within one run:** fires once at start, then once after each worker node completes — i.e., once per state transition (~9–11 hops on the Option B happy path; more if the Writer↔Reviewer loop iterates).
- **Across time, three events wake the graph (and the Supervisor):** (1) a user kickoff, (2) a scheduled trigger such as the optional daily SAM.gov poll, (3) a **human-gate resume** via `Command(resume=...)`. While suspended at an `interrupt()`, the graph consumes zero compute and the checkpointer holds state — the resume call wakes it, nothing polls for the human's answer.
- **Rules-first:** most routing is **deterministic conditional edges** (cheap, in code). The Supervisor's *LLM* call fires only for ambiguous routing or cost/HITL-escalation judgment. Because it runs on every hop, keeping it rules-first is a deliberate cost choice.

#### 2.1.2 Concurrency — how a batch of RFPs is handled

When Scout pulls, say, 20 opportunities, the Supervisor does **not** walk them through the graph one-by-one in 20 sequential conversations. The system is **two-level**, and concurrency differs by phase:

**Phase 1 — Triage (fan-out / parallel).** The Scout → Sector Router → Qualifier stage is a **map step over the collection**. The Supervisor dispatches all opportunities to a per-opportunity triage branch using LangGraph's **`Send` API** (map-reduce); branches run **concurrently**, then results **reduce** back into a single ranked list. So all 20 are sector-routed and qualified in parallel, not serially. (Sector classification is a cheap table lookup; qualification is an LLM call, which is exactly why parallelizing it matters for latency.)

> **Bounded concurrency.** Parallelism is **capped with a semaphore** (e.g., 5–8 in flight) to respect SAM.gov rate limits, LLM rate/throughput limits, and cost. So 20 RFPs run as a few concurrent waves, not 20 simultaneous calls.

**Phase 2 — Decision (one batched gate).** The human reviews the **whole ranked list at once** — a single `interrupt()` over the batch, not 20 separate interrupts. The human selects which opportunities to bid (typically a small subset).

**Phase 3 — Proposal pipeline (per-RFP, isolated threads).** Each *selected* opportunity becomes its **own pursuit** — a separate graph run with its own `thread_id` and checkpoint. This keeps the heavy Analyst → Architect → (Writer ∥ Pricing) → Reviewer pipeline isolated, independently resumable, and individually approvable at its own pricing/final gate. These pursuit threads can run **concurrently** (again bounded) or sequentially; because each has its own thread, one can sit suspended at a human gate while another proceeds.

**Net answer to "one-by-one or all 20 in parallel?":** triage is **parallel (bounded)** across all 20; the bid decision is a **single batched human review**; proposal generation runs **per selected RFP as independent threads**, only for the few the human green-lights. The Supervisor orchestrates *stages and fan-out/fan-in*, not repeated per-RFP hops.

```mermaid
flowchart LR
    SC[Scout: 20 opps] --> FO{{Supervisor: Send fan-out}}
    FO -->|opp 1| T1[route+qualify]
    FO -->|opp 2| T2[route+qualify]
    FO -->|… bounded …| T3[route+qualify]
    FO -->|opp 20| T20[route+qualify]
    T1 & T2 & T3 & T20 --> RD[reduce → ranked list]
    RD --> GATE{{Single bid/no-bid gate<br/>human picks subset}}
    GATE -->|selected opp A| PA[Pursuit thread A]
    GATE -->|selected opp B| PB[Pursuit thread B]
```

#### 2.1.3 Run cadence, triggering, and the Opportunity Registry

**The Supervisor is woken by an external event — never by itself.** Three triggers:

1. **Scheduled poll** — cron / a scheduled task / LangGraph Platform cron job (e.g., daily 06:00) starts a fresh **Portfolio run**. This is the normal "find new RFPs" path.
2. **Manual kickoff** — a user runs an ad-hoc search.
3. **Human-gate resume** — `Command(resume=...)` continues an existing run after a bid or pricing decision.

**Delta detection (how "5 new" is found).** On each Portfolio run, Scout calls the SAM.gov search with `postedFrom`/`postedTo` (a bounded window; cold start uses a lookback of ~7–30 days). Results are diffed against the **Opportunity Registry**:

- `notice_id` **not** in registry → **NEW** → send to triage.
- `notice_id` in registry but `version_hash` changed (amendment — new deadline, new attachments, revised SOW) → **CHANGED** → re-triage, and raise an alert if it was already bid/in-pursuit.
- unchanged → **skip**.

On success, advance the `last_polled` watermark. This makes every run **incremental** instead of reprocessing the whole feed.

**Opportunity Registry (portfolio-level, persistent).** Distinct from per-pursuit checkpoints. A small table (or LangGraph Store namespace):

```python
class RegistryEntry(BaseModel):
    notice_id: str          # primary key
    version_hash: str       # detects amendments
    first_seen: datetime
    last_seen: datetime
    last_polled: datetime
    status: str             # new | triaged | no_bid | bid | in_pursuit | submitted | archived
    sector: Optional[str]
    pwin: Optional[float]
    pursuit_thread_id: Optional[str]   # links to the Pursuit graph thread, if spawned
```

This registry is the system's memory of *what it has seen and where each opportunity stands* — it's what lets the daily run answer "is this new?" without an LLM and without rescanning history.

**Isolation & idempotency.** Pursuit threads (e.g., the 5 from 06/20) carry their own `thread_id`s and run independently; a later Portfolio run only touches intake/triage + the registry, so concurrent pursuits are never disturbed. Re-running a poll is safe — already-seen, unchanged notices are skipped. Bounded concurrency (the §2.1.2 semaphore) applies to each Portfolio run's fan-out.

**Walkthrough mapped to the mechanism:**

| Date | Trigger | Scout query | Registry diff | Action |
|---|---|---|---|---|
| 06/20 | first scheduled/manual run | lookback window | empty → 20 NEW | triage 20 → human bids 5 → spawn 5 pursuit threads |
| 06/20→ | (pursuits in flight) | — | 5 entries `in_pursuit` | Analyst→…→pricing gate per thread, independently |
| 06/21 | scheduled poll | `postedFrom=06/20` → 25 returned | 20 known, **5 NEW** | triage only the 5 → surface at bid gate; the 5 pursuits keep running |

### 2.2 Scout (Intake)

- **Role:** Pull + normalize + dedupe SAM.gov opportunities.
- **System prompt (seed):**
  ```
  You are the Scout. Call the SAM.gov search tool with the user's NAICS,
  set-aside, keywords, and date window. Normalize each notice into the
  Opportunity schema. Deduplicate by notice_id. Do not score or judge fit —
  that is the Qualifier's job. If the API returns nothing, report empty,
  do not fabricate notices.
  ```
- **Input:** `search_params`. **Output:** `list[Opportunity]` (notice_id, title, agency_hierarchy, naics, set_aside, posted, deadline, description_url, attachment_urls).
- **Tools:** `sam_search`, `sam_description`, `sam_attachments` (thin REST wrappers).
- **Guardrails:** schema; no fabrication; rate-limit handling → demo-mode fallback. **Tier:** cheap.

### 2.3 Sector Router

- **Role:** Tag sector deterministically; load sector profile.
- **System prompt (seed) — only the LLM fallback path:**
  ```
  You classify a federal opportunity into exactly one sector: defense,
  national_security, or civil. Prefer the deterministic mapping from the
  issuing organization. Only when the org hierarchy is ambiguous, infer from
  title + description. Return the sector and a confidence 0-1. If confidence
  < 0.6, set needs_human_review = true.
  ```
- **Input:** `Opportunity.agency_hierarchy`. **Output:** `SectorTag{ sector, confidence, needs_human_review }` + injects `sector_profile`.
- **Tools:** `org_to_sector_lookup` (table). **Guardrails:** enum-only; low-confidence → human. **Tier:** none (lookup) / cheap (fallback).

### 2.4 Qualifier (Triage)

- **Role:** Sector-weighted Pwin + categorization + eligibility gate.
- **System prompt (seed):**
  ```
  You are the Qualifier. Score this opportunity against the Company Profile
  using the sector-specific Pwin weights provided. Produce a factor-by-factor
  breakdown, a 0-1 Pwin, and a category {core, adjacent, stretch}. Apply the
  sector eligibility gates: if a hard gate fails (e.g., required clearance not
  held), set recommendation = "no_bid_ineligible" with the failing gate named.
  Cite the evidence (source_id) for each factor. Never assert a discriminator
  you cannot ground. Provide a confidence score.
  ```
- **Input:** `Opportunity`, `company_profile`, `sector_profile`. **Output:** `Qualification{ pwin, factors[], category, eligibility, recommendation, citations[], confidence }`.
- **Tools:** optional `past_performance` retrieval (to ground "do we have relevant PP?"). **Guardrails:** weighted-sum recomputed in code (LLM can't fudge the math — it proposes factor scores, code computes Pwin); grounded factors only. **Tier:** mid.

### 2.5 Human Gate (Bid / No-Bid)

- **Not an LLM.** LangGraph `interrupt()`. Presents ranked opps + Pwin breakdown + evidence; human returns `Decision{ decision: bid|no_bid|more_info, rationale, overrides }`.
- **Policy:** human decision is authoritative; written to preference memory. **Guardrail:** resume only via `Command(resume=...)` on the same `thread_id`.

### 2.6 Analyst (RFP Shred)

- **Role:** Turn the RFP into a structured compliance matrix and capture the **proposal format** (this is what later tells the Writer how to assemble).
- **System prompt (seed):**
  ```
  You are the RFP Analyst. From the solicitation text/attachments, extract:
  (1) every requirement ("shall/must/will") as a numbered line item tagged to
  its section (C/SOW = scope, L = instructions, M = evaluation);
  (2) the proposal FORMAT mandated by Section L: volumes, sections, page
  limits, font, ordering, submission method;
  (3) the evaluation factors and their relative importance from Section M.
  Quote the source span for each item (source_id). Do not paraphrase
  requirements loosely — preserve the obligation verb. Flag anything
  ambiguous rather than guessing.
  ```
- **Input:** `Opportunity`, attachment text. **Output:** `ComplianceMatrix{ requirements[], proposal_format, eval_factors[] }`.
- **Tools:** `pdf_extract`, `ocr` (scanned docs), `attachment_fetch`. **Guardrails:** two-pass (cheap extraction → mid verification of recall against "shall" count); ambiguous→flag. **Tier:** cheap extract + mid verify.

### 2.7 Solution Architect — *full spec in §3.*

### 2.8 Writer (Proposal Drafter)

- **Role:** Draft each section into the **format from the Analyst**, grounded in RAG over past proposals + the Architect's blueprint, addressing every requirement.
- **System prompt (seed):**
  ```
  You are the Proposal Writer. Draft the assigned proposal section following
  the proposal_format (volumes/sections/page limits from Section L). For each
  requirement mapped to this section, write a responsive, compliant narrative.
  Ground voice and structure in the retrieved past-proposal chunks; ground
  technical content in the Solution Architect's blueprint. Every claim must
  carry a citation (source_id). Mirror Section M evaluation language so the
  evaluator can score easily. Do not exceed page/word limits. If you cannot
  ground a required claim, insert a [GAP: …] marker rather than inventing it.
  ```
- **Input:** `ComplianceMatrix`, `tech_recommendations`, RAG context. **Output:** `DraftSection{ section_id, body, requirements_addressed[], citations[], gaps[] }`.
- **Tools:** `retrieve` (hybrid RAG, §4). **Guardrails:** page-limit check; `[GAP]` instead of hallucination; citation-per-claim. **Tier:** strong.

### 2.9 Reviewer (Compliance / Color Team)

- **Role:** LLM-as-judge against the compliance matrix + Section M; loop back to Writer.
- **System prompt (seed):**
  ```
  You are the Reviewer. Check the draft against (1) the compliance matrix —
  is EVERY mandatory requirement addressed? (2) Section M — does each factor
  get proportionate, evaluable coverage? (3) grounding — is any sentence
  unsupported by a citation? Output a findings list with severity and the
  requirement_id or sentence at fault, a coverage % , and a verdict
  {pass, revise}. Do not rewrite; only critique.
  ```
- **Output:** `ReviewResult{ findings[], coverage_pct, grounding_pct, verdict }`.
- **Guardrails (hard gates):** verdict can't be `pass` if coverage < 100% mandatory or grounding < threshold; max revision loops then human. **Tier:** mid.

### 2.10 Pricing Agent

- **Role:** Build the **cost/price volume** as an Excel workbook attachable to the proposal, and compute price-to-win (PTW) feeding the `price_competitiveness` Pwin factor. Runs in parallel with the Writer.
- **System prompt (seed):**
  ```
  You are the Pricing Agent. Build a compliant price volume for this
  solicitation.

  PROCESS:
  - Determine the contract type and pricing instructions from Section L/B
    (FFP, T&M, cost-plus) and the CLIN structure + period of performance.
  - Build a labor basis-of-estimate: map required labor categories to the
    company RATE CARD (provided). Use ONLY rates from the rate card — never
    invent a rate. If a needed category is missing, flag it.
  - Fold the Solution Architect's bill_of_materials (cloud, licenses) in as
    Other Direct Costs (ODCs), using the pricing tool results as the source.
  - Apply indirect rates (overhead, G&A), fee/profit, and per-option-year
    escalation, all from config.
  - Compute a price-to-win check: compare total evaluated price to the
    government estimate / historical awards when available; output a
    price_competitiveness score 0-1 with rationale.
  - Do NOT perform arithmetic in prose. Emit the structured model; totals are
    computed as spreadsheet formulas in the generated workbook.

  OUTPUT: the PriceModel schema. Mark any assumption explicitly. PTW is
  ADVISORY; the human pricing authority decides final numbers.
  ```
- **Input:** `ComplianceMatrix` (pricing instructions, CLINs, PoP), `SolutionBlueprint.bill_of_materials`, `company_profile.rate_card`, `sector_profile` (fee/indirect defaults).
- **Output schema:**
  ```python
  class PriceModel(BaseModel):
      contract_type: str                  # FFP | T&M | CPFF | ...
      clins: list[Clin]                   # number, title, type, pop
      labor_boe: list[LaborLine]          # category, hours, rate(source), clin
      odcs: list[OdcLine]                 # item, qty, unit_cost, source (BOM/MCP)
      indirects: dict                     # overhead %, G&A %, source=config
      fee_pct: float
      escalation_pct: float
      by_year: list[YearTotal]            # base + option years
      total_evaluated_price: float
      ptw: PtwAssessment                  # estimate, gap, price_competitiveness(0-1), rationale
      assumptions: list[str]
      gaps: list[str]                     # missing rates / categories
  ```
- **Tools:**
  - `xlsx_build` — generates the formatted `.xlsx` price volume (via the **xlsx skill**): cost-buildup sheet, CLIN summary, by-year rollup, assumptions/narrative tab; **totals are live Excel formulas**, not hardcoded numbers.
  - `retrieve(past_proposals)` — pull comparable historical pricing structures (filtered by agency/contract type) for the PTW reference.
  - **AWS Pricing / Cost Analysis MCP** (read-only) — reuses/validates the Architect's BOM costs for ODC lines.
  - `rate_card_lookup` — company labor rates from the Company Profile.
- **Guardrails:** rates **only** from the rate card (no invented rates → `gaps[]`); all math as spreadsheet formulas (deterministic, auditable); PTW is advisory; **mandatory human pricing gate** before the workbook is attached; flag if total exceeds any stated budget/IGCE.
- **Policy:** human pricing authority is final on numbers; spreadsheet is the source of truth for totals. **Tier:** mid (reasoning/structure); deterministic math in Excel.

**Where it sits in the graph:** Architect → (Writer ∥ Pricing) → both converge at the **pricing/final human gate** → package assembly. The price volume is produced *before* the gate so the human reviews real numbers, but is only attached *after* approval.

---

## 3. Solution Architect — deep dive

This answers your specific questions: how it figures out the proposal's technical content and format, whether it touches cloud providers, and what tools it has.

### 3.1 What it owns (and what it doesn't)

- **The Analyst** owns *format* and *requirements* (from Section L/M/C).
- **The Solution Architect** owns the *technical solution*: for each technical/SOW requirement, propose a modern, defensible architecture with rationale, alternatives, risks, and a rough cost/BOM.
- **The Writer** turns the blueprint into prose inside the mandated format.

So the Architect does **not** decide the proposal's document format — it consumes the `proposal_format` and produces a structured **Solution Blueprint** the Writer renders.

### 3.2 How it produces a solution (the chain)

1. Read each technical requirement from the compliance matrix.
2. **Retrieve** from the `market_tech` namespace (hybrid RAG) the candidate modern technologies and the **legacy→modern mapping** (e.g., "batch ingestion / Hadoop" → "Kinesis/Kafka + Spark/Glue + lakehouse").
3. **Enrich with live tool calls (MCP):** pull current service capabilities from cloud **documentation** MCP servers and current **pricing** from the AWS Pricing MCP to produce a credible cost estimate and BOM.
4. **Reason** (strong model) over requirement + retrieved options + tool data to select a recommended stack, alternatives, tradeoffs, risks, and assumptions.
5. Emit a `SolutionBlueprint` per requirement.

### 3.3 System prompt (seed)

```
You are the Solution Architect. For each technical requirement, design a
modern, defensible solution suitable for a federal environment at the given
security_baseline (e.g., FedRAMP Moderate, DoD IL5).

PROCESS:
- Retrieve candidate technologies and legacy→modern mappings from the
  market_tech knowledge base.
- Use the cloud documentation tools to confirm a service's current capability
  and constraints. Use the pricing tool to estimate cost. NEVER guess prices —
  if the pricing tool is unavailable, mark cost as "estimate unavailable".
- Prefer managed, modern services over legacy stacks unless a requirement
  forbids it. Justify every choice against the requirement and the security
  baseline.

OUTPUT per requirement: recommended_stack, why_this (tied to requirement +
baseline), alternatives[] with tradeoffs, risks[], assumptions[], rough_cost,
bill_of_materials[], citations[] (KB chunk ids + tool result ids).

Do not invent service names, limits, compliance authorizations, or prices.
All cloud calls are READ-ONLY. You never provision anything.
```

### 3.4 Output schema

```python
class SolutionBlueprint(BaseModel):
    requirement_id: str
    recommended_stack: list[str]
    why_this: str
    alternatives: list[Alternative]      # name, tradeoffs, when_to_prefer
    risks: list[str]
    assumptions: list[str]
    rough_cost: Optional[CostEstimate]   # monthly/annual + source
    bill_of_materials: list[BomItem]     # service, sku, qty, unit_price, source
    security_baseline: str
    citations: list[str]
```

### 3.5 Does it talk to AWS / Azure / GCP? — Yes, **read-only, via MCP.**

It does **not** log into your cloud account or create resources. It uses **read-only MCP servers** for two things: **current documentation** (capabilities/limits/compliance posture) and **current pricing** (for cost/BOM). This keeps it safe, credential-light, and public-release-friendly.

**Tools available to the Solution Architect:**

| Tool | Source | Purpose | Write risk |
|---|---|---|---|
| `retrieve(market_tech)` | Pinecone (internal) | Candidate tech + legacy→modern mappings | none |
| **AWS Pricing MCP** | `awslabs/mcp` (free, no AWS creds) | Real-time AWS pricing, multi-region compare, CSV/JSON, CDK/Terraform project cost | read-only |
| **AWS Documentation MCP** | `awslabs/mcp` | Current AWS service docs/capabilities/limits | read-only |
| **AWS Cost Analysis MCP** | `awslabs/mcp` | Estimate workload cost from a described architecture | read-only |
| **Terraform MCP** (HashiCorp) | `hashicorp/terraform-mcp-server` | Provider docs, modules, policies from the Registry — to sketch IaC and validate service availability | read-only |
| *(optional)* **Azure MCP** | Microsoft | Azure service docs/pricing if targeting Azure | read-only |
| `web_fetch` (allowlisted) | internal | Vendor docs for non-AWS components | read-only |

The Architect picks tools by which cloud the requirement/agency targets (many federal civilian shops are AWS GovCloud; some are Azure Gov). The default demo targets **AWS** because its pricing/docs MCP servers are free and need no credentials.

### 3.6 Why MCP here (vs. hardcoded tools)

- **Freshness:** pricing and service capabilities change constantly; MCP gives live data so the cost/BOM is credible, not stale.
- **Swappability:** add Azure/GCP by registering another MCP server — no code change to the agent.
- **Auditability:** every MCP call is a traced tool result with a `source_id` the Reviewer can verify.

---

## 4. RAG architecture — dense, sparse, or both?

**Both — hybrid (cascading) retrieval with reranking.** This is now native to Pinecone and is the highest-quality option, directly serving your "RAG quality" priority.

### 4.1 Why both

- **Dense** (semantic embeddings) catches paraphrase and conceptual matches — good for "find proposals about real-time data ingestion."
- **Sparse** (lexical, e.g., `pinecone-sparse-english-v0`) nails exact terms that dense models blur — **critical in govcon** for NAICS codes, clause numbers (FAR 52.x), acronyms (JADC2, ICD 503), and exact requirement IDs.
- **Cascading retrieval** runs both and merges; a **reranker** (`pinecone-rerank-v0` or Cohere Rerank 3.5) reorders the merged set by true relevance. Pinecone reports up to ~48% better retrieval vs. single-method.

### 4.2 Pipeline

```
Ingestion:  docs → section-aware chunking → {dense embed + sparse embed}
            → upsert to Pinecone (per-namespace) with rich metadata

Query:      build query from requirement text
            → metadata filter (sector, agency, win/loss, section_type)   [policy: filter FIRST]
            → dense search ⊕ sparse search  (cascading)
            → rerank top-N → keep top-k
            → (hierarchical) re-retrieve fine chunks within winning sections
            → return chunks + source_ids for citation
```

### 4.3 Index / namespace config

- **One index**, namespaces: `past_proposals`, `past_performance`, `market_tech`, `boilerplate` (from the conceptual doc).
- **Dense:** OpenAI `text-embedding-3-large` (or open embed via Nebius/Fireworks to show cost-tiering). **Sparse:** `pinecone-sparse-english-v0`.
- **Metadata** (filterable): `sector`, `agency`, `naics`, `win_loss`, `section_type`, `tech_domain`, `legacy_alt`, `year`.
- **Chunking:** section-aware (proposal sections, RFP clauses) with overlap; preserve `section_type` so retrieval can target "technical approach" vs "past performance."

### 4.4 Grounding & citations

Every retrieved chunk has a stable `source_id`; agents must attach it to any claim derived from it. The Reviewer computes `grounding_pct` and rejects ungrounded sentences — closing the hallucination loop and giving LangSmith a concrete eval metric.

---

## 5. MCP setup & configuration

### 5.1 Wiring MCP into LangGraph

Use **`langchain-mcp-adapters`** to expose MCP servers as LangChain tools, then bind them to the Solution Architect node.

```python
# pip install langchain-mcp-adapters
from langchain_mcp_adapters.client import MultiServerMCPClient

mcp_client = MultiServerMCPClient({
    "aws_pricing": {
        "command": "uvx",
        "args": ["awslabs.aws-pricing-mcp-server@latest"],
        "transport": "stdio",
    },
    "aws_docs": {
        "command": "uvx",
        "args": ["awslabs.aws-documentation-mcp-server@latest"],
        "transport": "stdio",
    },
    "terraform": {
        "command": "docker",
        "args": ["run", "-i", "--rm", "hashicorp/terraform-mcp-server"],
        "transport": "stdio",
    },
})

mcp_tools = await mcp_client.get_tools()
# bind ONLY to the architect; allowlist read-only tool names
architect = create_react_agent(strong_model, tools=[retrieve_market_tech, *mcp_tools])
```

### 5.2 Security posture (matches the read-only / public-release policy)

- **No cloud credentials needed** for AWS Pricing / Documentation MCP — they serve public data, all calls free. So nothing sensitive is configured.
- **Allowlist tool names**; reject any MCP tool whose name implies a write/provision action.
- **Per-run tool-call budget** to cap latency/cost.
- **Trace every MCP call** in LangSmith with its `source_id` for the Reviewer's grounding check.
- Keep MCP servers **scoped to the Architect node only** — other agents don't get cloud tools.

---

## 6. How this maps to your questions

- **System prompts per agent?** §1.1 (shared preamble) + each agent's seed prompt in §2/§3.
- **Guardrails?** §1.2 — schema, grounding, sensitive-content gate, compliance coverage, cost budget, loop bound, tool allowlist, HITL escalation.
- **Policies?** §1.3 — routing, retrieval, citation, model-tier, data-handling, human-authority, tool-use.
- **RAG dense/sparse/both?** §4 — **both**, cascading + reranking, lexical matters for clause/NAICS/acronym exactness.
- **How does the Architect get format + technical detail?** §3.1–3.2 — format comes from the Analyst's Section L extraction; technical detail from `market_tech` RAG + live cloud MCP tools; Architect reasons and emits a blueprint, Writer renders it.
- **Does it talk to AWS/Azure/GCP?** §3.5 — **yes, read-only via MCP** (pricing + docs), never provisioning.
- **MCP setup + tools for the Architect?** §3.5 (tool table) + §5 (config + security).
- **Pricing agent?** §2.10 — Excel price volume via the xlsx skill, rate-card-only labor, Architect BOM as ODCs, PTW feeding Pwin, mandatory human pricing gate.
- **Who computes Pwin + factors?** Qualifier proposes factor scores, code computes the weighted sum, human overrides; factors in §2.4 / `CaptureFlow_Design.md` §7.2. `price_competitiveness` comes from the Pricing agent's PTW.
- **Threshold to reach proposal stage?** `CaptureFlow_Design.md` §7.4 — hard eligibility gate, configurable Pwin bands (default ≥0.40 recommend bid), optional expected-value rule; human bid decision is the only thing that advances an opportunity.
```
