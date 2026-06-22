# CaptureFlow — Synthetic Data & Proposal-Generation Methodology

**Companion to:** `CaptureFlow_Design.md`, `CaptureFlow_Technical_Design.md`, `CaptureFlow_UI_Design.md`
**Date:** June 20, 2026
**Answers:** (1) how we generate a synthetic corpus of *won* historical proposals, and (2) how the system reuses that corpus to draft a new proposal from RFP requirements — including how we test it.

---

## 0. Environment notes

- **Database:** SQLite for **mock-first** local dev; **Supabase (hosted Postgres)** for the online deployment. Same schema, same LangGraph checkpointer code — connection-string swap only.
- **Mock-first:** the corpus below is generated once, offline, and committed as fixtures so the whole pipeline runs end-to-end with **no live SAM.gov and no paid API calls during dev/test**. Live SAM.gov is wired in only after the mock path works.

---

## 1. What corpus we actually need

The Writer/Architect can only be as good as the corpus they retrieve from. We generate four linked bodies of data, all attributed to one fictional firm, **"Example Federal Services Co." (EFSC):**

| Body | Pinecone namespace | Purpose in generation |
|---|---|---|
| **Won proposals** (~20–30) | `past_proposals` | Source of win themes, section structure, proven approaches, voice |
| **Past-performance records** (~15–25) | `past_performance` | Citable evidence ("we did X for agency Y") |
| **Market-tech KB** (~40–60) | `market_tech` | Legacy→modern mappings the Architect uses |
| **Boilerplate / quals** (~15) | `boilerplate` | Reusable corporate content (certs, security, quality) |

Everything is **machine-generated and fictional** — no employer data — so it is safe for a public release.

---

## 2. How we generate the "won proposal" corpus

The key idea: **don't generate proposals in a vacuum — generate a coherent RFP first, then a winning proposal that answers it.** That guarantees the proposal is actually responsive (not generic prose), and it gives us paired data for testing (§5).

### 2.1 Generation pipeline (offline, run once)

```
seed tuple ──► (1) gen synthetic RFP ──► (2) gen winning proposal ──► (3) gen CPARS past-perf
(domain,           (SOW + Section L/M)     (responsive, compliant,        (consistent with the
 agency, sector,                            with win themes)               proposal's outcome)
 contract_type,
 tech_era)                │                        │                          │
                          └──────────────► (4) chunk + dual-embed (dense+sparse) + metadata
                                           └──────────────► (5) load Pinecone + registry fixtures
```

1. **Seed grid** — a hand-written list of ~25 tuples spanning the variety we want: domains (data engineering, cloud migration, cyber/zero-trust, custom software, geospatial, health IT), agencies across all three sectors, contract types (FFP/T&M/CPFF), and a deliberate mix of **tech eras** (some seeds say "legacy: Hadoop/on-prem" so modernization is demonstrable later).
2. **Synthetic RFP** — strong LLM generates a realistic solicitation: background/SOW (Section C), instructions (Section L: volumes, page limits), evaluation factors (Section M), and a handful of "shall" requirements.
3. **Winning proposal** — a second call generates a proposal that *answers that RFP*: exec summary, technical approach, management approach, staffing/key personnel, past performance, pricing summary. Prompted to embed **explicit win themes** and to reference EFSC's (consistent) past performance.
4. **Variety controls** so they don't all sound alike: vary win themes, org size, named (fictional) key personnel, agency voice, and outcome margins. A few seeds generate **losses** (labeled `win_loss=loss`) for realism and for Qualifier calibration.
5. **Metadata** stamped on every chunk: `sector, agency, naics, win_loss, section_type, tech_domain, legacy_alt, year, contract_type, doc_id`.

### 2.2 Realism techniques

- **One consistent company:** a single capability statement, rate card, and roster reused across all proposals, so retrieval returns coherent, non-contradictory evidence.
- **Section-typed chunks:** chunk by proposal section and tag `section_type`, so the Writer can retrieve "technical approach" exemplars specifically — not random paragraphs.
- **Deliberate legacy content:** several won proposals intentionally use older stacks; this is what lets us *show* the modernization behavior (§4) instead of asserting it.
- **Dual embeddings at ingest:** dense (`text-embedding-3-large`) + sparse (`pinecone-sparse-english-v0`) so hybrid retrieval works from day one.

### 2.3 Generation prompt (seed, abridged)

```
Generate a WINNING federal proposal for the RFP below for the fictional firm
Example Federal Services Co. Requirements:
- Be fully responsive to every "shall" in the RFP; mirror Section M language.
- Sections: exec summary, technical approach, management approach, staffing,
  past performance, pricing summary.
- State 2–3 explicit WIN THEMES and weave them through.
- Reference ONLY EFSC's provided past-performance list and rate card.
- Use the technology era specified in the seed (may be legacy on purpose).
- Realistic, specific, agency-appropriate voice. Output the section JSON.
```

---

## 3. The critical step — turning won proposals into a *new* proposal

This is the retrieval-augmented authoring loop the earlier docs referenced but didn't detail. The **compliance matrix is the spine**; nothing is free-form.

### 3.1 The retrieve → adapt → ground → comply loop

```
For each proposal SECTION (from Section L format):
  collect the requirements mapped to this section (from the compliance matrix)
  FOR each requirement:
    ├─ RETRIEVE (hybrid + rerank, metadata-filtered to sector/agency/section_type, win_loss=win):
    │     • past_proposals  → proven narrative + win-theme exemplars
    │     • past_performance→ citable evidence we can claim
    │     • boilerplate     → reusable corporate content
    │     • (Architect)     → the modern SolutionBlueprint for this requirement
    ├─ ADAPT: rewrite the retrieved exemplar to THIS RFP's wording, agency, and
    │         the Architect's recommended (modern) tech — never copy verbatim
    ├─ GROUND: attach a source_id to every factual/PP claim
    └─ COMPLY: ensure the requirement's "shall" is explicitly answered;
               mirror the Section M evaluation language
  assemble section within page/format limits → [GAP: …] if a claim can't be grounded
```

So a won proposal informs the new one in four distinct ways: **structure** (how a winning "technical approach" is organized), **win themes** (what messaging worked), **evidence** (past performance we can legitimately cite), and **language** (agency-appropriate voice). The *specifics* of the solution come fresh from the Architect's blueprint.

### 3.2 Reuse taxonomy — what gets copied vs. rewritten

| Content type | Reuse policy |
|---|---|
| Corporate quals, certifications, security posture (`boilerplate`) | **Reuse near-as-is** (it's about the company, not the RFP) |
| Past-performance write-ups (`past_performance`) | **Reuse the facts**, re-frame relevance to this RFP |
| Technical-approach narratives (`past_proposals`) | **Adapt** — keep structure/themes, swap in this RFP's scope + modern tech |
| Anything RFP-specific (scope, solution specifics, CLIN responses) | **Net-new** from the compliance matrix + Architect blueprint |

### 3.3 Anti-plagiarism + modernization (the Hadoop→modern case)

Two guardrails make reuse safe and current:

- **Adapt-don't-copy:** the Writer is instructed to rewrite, not lift; a similarity check against the retrieved chunk flags near-verbatim spans for the Reviewer.
- **Modernization override:** even if the retrieved winning proposal used Hadoop, the **Solution Architect's blueprint** (grounded in `market_tech` legacy→modern mappings + live cloud MCP) supplies the technology, so the new draft reuses the *winning narrative* but proposes the *modern stack*. This is the differentiator: old proposal's structure, today's tech.

---

## 4. How testing leverages existing proposals (held-out gold pairs)

Because §2 generates **RFP ↔ winning-proposal pairs**, we get ground truth for free.

```
Split the generated set:
  • CORPUS set  → loaded into Pinecone (the "existing proposals" the system draws from)
  • HELD-OUT set→ RFPs whose winning proposals are HIDDEN from the corpus (the gold)

Test run:
  feed a held-out RFP through the real pipeline (Analyst→Architect→Writer→Reviewer),
  letting it retrieve ONLY from the corpus set (related, not identical, won proposals)
  → produces a new draft proposal
```

The held-out winning proposal is the **reference** to score against; the *other* won proposals are what the system must learn from. This directly tests "can it write a good new proposal by leveraging existing ones?"

### 4.1 Eval metrics (LangSmith datasets)

- **Compliance coverage** — % of the held-out RFP's "shall" items addressed (target 100% mandatory).
- **Grounding** — % of generated sentences with a valid `source_id`.
- **Retrieval relevance** — did it pull the right corpus chunks for each requirement (relevance@k on labeled pairs)?
- **Responsiveness / win-theme coverage** — LLM-as-judge comparing the draft to the held-out reference on a Section-M-style rubric.
- **Modernization check** — when the seed was legacy, did the draft propose modern tech (not the legacy stack)?
- **Non-plagiarism** — max n-gram overlap with any single corpus chunk stays below a threshold.

These become CI gates: a build "passes" only above thresholds.

---

## 5. Where this plugs into the existing design

- Corpus + namespaces → `CaptureFlow_Design.md` §6 (RAG) and §8 (data plan).
- The retrieve→adapt→ground→comply loop → executed by the **Writer** (`CaptureFlow_Technical_Design.md` §2.8) using hybrid retrieval (§4) and the **Solution Architect** blueprint (§3).
- Eval metrics → `CaptureFlow_Design.md` §7.3 (LangSmith evals).
- DB → `CaptureFlow_UI_Design.md` §5/§7; SQLite (mock) → Supabase (hosted).

---

## 6. Build order for the mock-first slice

1. **Synthetic-data generator script** (`generate_corpus.py`) — produces the RFP↔proposal pairs, past-performance, market-tech KB, boilerplate as committed JSON fixtures.
2. **Loader** — chunk + dual-embed + upsert to Pinecone; seed the SQLite registry from fixtures.
3. **Writer + retrieval loop** against the corpus — first place we can see "new proposal from existing ones."
4. **Eval harness** on held-out pairs — proves the critical step works before any UI or live SAM.gov.

This makes the synthetic-data generator the natural **first thing to build** — it unblocks everything downstream and needs no external data.
