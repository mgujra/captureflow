// Single source of truth for agent descriptions — used by the Help page and tooltips.

export type AgentDoc = {
  key: string;
  name: string;
  phase: "Orchestration" | "Intake & triage" | "Human decision" | "Pursuit" | "Delivery";
  human?: boolean;
  role: string;            // one-line (used in tooltips)
  responsibilities: string[];
  guardrails: string[];
};

export const AGENTS: AgentDoc[] = [
  {
    key: "supervisor", name: "Supervisor", phase: "Orchestration",
    role: "Routes work between agents and decides when a human is needed.",
    responsibilities: [
      "Hands control to the right agent based on the opportunity's state.",
      "Escalates to a human when confidence is low or a policy flag is raised.",
      "Tracks progress and keeps a full audit trail of every hand-off.",
    ],
    guardrails: [
      "Can only route to an allow-listed set of next steps.",
      "Rules-first: most routing is deterministic code, not an LLM guess.",
      "Enforces a cost budget per run.",
    ],
  },
  {
    key: "scout", name: "Scout", phase: "Intake & triage",
    role: "Pulls new opportunities from public federal feeds (SAM.gov).",
    responsibilities: [
      "Searches SAM.gov by NAICS, set-aside, and keywords.",
      "Normalizes and de-duplicates notices into a clean list.",
    ],
    guardrails: [
      "Uses only public data; never fabricates a notice.",
      "Respects API rate limits; falls back to a cached sample for demos.",
    ],
  },
  {
    key: "router", name: "Sector Router", phase: "Intake & triage",
    role: "Classifies each opportunity as Defense, National Security, or Civil.",
    responsibilities: [
      "Maps the issuing agency to a sector and loads that sector's profile.",
      "Sets the right security baseline (FedRAMP / IL5 / IC ICD 503).",
    ],
    guardrails: [
      "Deterministic agency lookup first; an LLM is used only for ambiguous cases.",
      "Low-confidence classifications are routed to a human.",
    ],
  },
  {
    key: "qualifier", name: "Qualifier", phase: "Intake & triage",
    role: "Scores probability of win (Pwin) and ranks opportunities.",
    responsibilities: [
      "Computes a sector-weighted Pwin from fit, past performance, and competition.",
      "Flags ineligible opportunities (e.g., missing clearance) before they reach you.",
    ],
    guardrails: [
      "The LLM proposes factor scores; the weighted Pwin is computed in code (not guessed).",
      "Every factor is grounded in evidence.",
    ],
  },
  {
    key: "bid", name: "Bid / no-bid decision", phase: "Human decision", human: true,
    role: "You decide which opportunities to pursue.",
    responsibilities: [
      "Review the ranked list, Pwin breakdown, and the agents' evidence.",
      "Approve a bid, decline, or ask for more information.",
    ],
    guardrails: [
      "Your decision always overrides the agents.",
      "Nothing advances to proposal work without your approval.",
    ],
  },
  {
    key: "analyst", name: "Analyst", phase: "Pursuit",
    role: "Shreds the RFP into a compliance matrix.",
    responsibilities: [
      "Captures every 'shall/must' requirement as a trackable line item.",
      "Extracts the Section L format and Section M evaluation factors.",
    ],
    guardrails: [
      "Preserves the exact obligation wording; no loose paraphrasing.",
      "Flags ambiguous requirements instead of guessing.",
    ],
  },
  {
    key: "architect", name: "Solution Architect", phase: "Pursuit",
    role: "Designs a modern technical solution and a bill of materials.",
    responsibilities: [
      "Searches the market-tech knowledge base for legacy → modern mappings.",
      "Recommends a modern stack (e.g., Hadoop → managed cloud) and a cost BOM.",
    ],
    guardrails: [
      "Cloud data is read-only — it never provisions anything.",
      "Never invents a service name, capability, or price.",
    ],
  },
  {
    key: "writer", name: "Writer", phase: "Pursuit",
    role: "Drafts the proposal, grounded in past wins and the blueprint.",
    responsibilities: [
      "Writes each section to address every requirement in the compliance matrix.",
      "Reuses winning structure and themes; proposes the modern stack.",
    ],
    guardrails: [
      "Every claim carries a citation to its source.",
      "Inserts a [GAP] marker rather than inventing unsupported content.",
      "Adapts — it does not copy past proposals verbatim.",
    ],
  },
  {
    key: "reviewer", name: "Reviewer", phase: "Pursuit",
    role: "The compliance and grounding gate (pass / revise).",
    responsibilities: [
      "Independently re-checks that every requirement is addressed.",
      "Verifies grounding and Section M coverage; loops back to the Writer if needed.",
    ],
    guardrails: [
      "Hard gate: cannot pass below 100% mandatory coverage or the grounding threshold.",
      "Re-derives coverage itself — it does not trust the Writer's self-report.",
    ],
  },
  {
    key: "pricing", name: "Pricing", phase: "Pursuit",
    role: "Builds the cost/price volume and a price-to-win check.",
    responsibilities: [
      "Builds a labor estimate from the rate card and folds in the Architect's cloud BOM.",
      "Applies indirects, fee, and escalation; produces an Excel price volume.",
    ],
    guardrails: [
      "Labor rates come only from the approved rate card.",
      "Totals are live spreadsheet formulas; price-to-win is advisory only.",
    ],
  },
  {
    key: "final", name: "Pricing & final review", phase: "Human decision", human: true,
    role: "You approve the proposal and price before delivery.",
    responsibilities: [
      "Review the draft, compliance matrix, and price volume.",
      "Adjust rates/fee if needed, then approve.",
    ],
    guardrails: [
      "The package is only assembled and delivered after your approval.",
    ],
  },
  {
    key: "email", name: "Deliver (Email agent)", phase: "Delivery",
    role: "Emails the final documents to a specified recipient.",
    responsibilities: [
      "Sends the Word proposal and Excel price volume via an MCP email server.",
    ],
    guardrails: [
      "Only sends approved artifacts; falls back to a safe offline outbox in demos.",
    ],
  },
];

export const AGENT_ROLE: Record<string, string> =
  Object.fromEntries(AGENTS.map((a) => [a.key, `${a.name}: ${a.role}`]));

// Opportunity statuses — an agent action is usually what moves an opportunity between these.
export const STATUSES: { status: string; meaning: string; by: string }[] = [
  { status: "New", meaning: "Ingested from SAM.gov, not yet scored.", by: "Scout" },
  { status: "Triaged", meaning: "Scored and ranked; not currently flagged to bid.", by: "Qualifier" },
  { status: "Awaiting bid", meaning: "Recommended to bid — waiting for your decision.", by: "Qualifier → you" },
  { status: "No-bid", meaning: "Declined by you, or auto-flagged ineligible (e.g., clearance gap).", by: "You / Qualifier" },
  { status: "Drafting", meaning: "Agents are building the proposal (Analyst → Architect → Writer).", by: "Pursuit agents" },
  { status: "Awaiting pricing", meaning: "Draft passed review and is priced — waiting for your final approval.", by: "Reviewer + Pricing → you" },
  { status: "Submitted", meaning: "Proposal package complete and ready to deliver.", by: "Package / Email agent" },
];

export const CROSS_GUARDRAILS: { title: string; body: string }[] = [
  { title: "Grounded & cited", body: "Every factual claim traces to a source document — no unsupported statements." },
  { title: "Humans hold the key decisions", body: "Agents inform; you make the bid/no-bid and final pricing calls. Nothing ships without approval." },
  { title: "Compliance is a hard gate", body: "A proposal cannot pass review below 100% of mandatory requirements addressed." },
  { title: "Public + synthetic data only", body: "Opportunities come from public SAM.gov; the proposal corpus is synthetic. No proprietary data." },
  { title: "Deterministic where it matters", body: "Pwin math, sector routing, and price totals are computed in code/formulas — not left to a model." },
  { title: "Full audit trail", body: "Every agent action is logged and streamed live, so you can see exactly what happened and when." },
];
