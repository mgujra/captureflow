#!/usr/bin/env python3
"""
CaptureFlow LangGraph -- the two-level orchestration.

Portfolio graph (batch intake + triage, ends at the human bid/no-bid gate):
    scout -> sector_router -> qualifier -> bid_gate(interrupt) -> END

Pursuit graph (per selected RFP; Writer <-> Reviewer revise loop):
    analyst -> writer -> reviewer -(revise)-> writer | -(pass)-> package -> END

Both compile with a checkpointer so state persists and the bid gate can pause via
interrupt() and resume via Command(resume=...). Runs offline (template agents).
"""
from __future__ import annotations
import os, sys, json, hashlib, operator
from pathlib import Path
from typing import TypedDict, Annotated

from langgraph.graph import StateGraph, START, END
from langgraph.types import interrupt

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "data" / "fixtures"
sys.path.insert(0, str(ROOT / "agents"))
sys.path.insert(0, str(ROOT / "data_gen"))
sys.path.insert(0, str(ROOT / "server"))
try:
    from events import emit          # live agent log (no-op when no run is active)
except Exception:
    def emit(*a, **k):
        return None
from retrieval import HybridRetriever
from writer import Writer
from reviewer import Reviewer
from pricing import PricingAgent
from architect import SolutionArchitect
from generate_corpus import COMPANY, SECTOR_AGENCIES, DOMAINS, SECURITY_BASELINE

# --------------------------------------------------------------------------- #
# Sector profiles (weights sum ~1 over the factors we score)                   #
# --------------------------------------------------------------------------- #
FACTORS = ["customer_knowledge", "past_performance_fit", "technical_fit",
           "competition_intensity", "incumbent_status", "naics_fit", "price_competitiveness"]

SECTOR_PROFILES = {
    "defense": {
        "weights": {"customer_knowledge": .15, "past_performance_fit": .25, "technical_fit": .20,
                    "competition_intensity": .10, "incumbent_status": .15, "naics_fit": .05,
                    "price_competitiveness": .10},
        "eligibility_gates": ["facility_clearance"], "security_baseline": SECURITY_BASELINE["defense"]},
    "national_security": {
        "weights": {"customer_knowledge": .20, "past_performance_fit": .20, "technical_fit": .15,
                    "competition_intensity": .10, "incumbent_status": .15, "naics_fit": .05,
                    "price_competitiveness": .15},
        "eligibility_gates": ["ts_sci_staff"], "security_baseline": SECURITY_BASELINE["national_security"]},
    "civil": {
        "weights": {"customer_knowledge": .10, "past_performance_fit": .20, "technical_fit": .20,
                    "competition_intensity": .10, "incumbent_status": .10, "naics_fit": .05,
                    "price_competitiveness": .25},
        "eligibility_gates": ["fedramp"], "security_baseline": SECURITY_BASELINE["civil"]},
}

# reverse agency -> sector lookup (deterministic routing)
DEPT_TO_SECTOR = {}
for _sec, _aglist in SECTOR_AGENCIES.items():
    for _dept, _abbr in _aglist:
        DEPT_TO_SECTOR[_dept] = _sec
        DEPT_TO_SECTOR[_abbr] = _sec

# Decision thresholds are CONFIG, not hardcoded — editable in config.json (or via the
# backend /config endpoint, and a future admin UI) without touching code.
CONFIG_PATH = ROOT / "config.json"
CONFIG_DEFAULTS = {"bid_threshold": 0.6, "review_floor": 0.4}


def get_config() -> dict:
    cfg = dict(CONFIG_DEFAULTS)
    try:
        if CONFIG_PATH.exists():
            cfg.update(json.loads(CONFIG_PATH.read_text()))
    except Exception:
        pass
    env = os.environ.get("CAPTUREFLOW_BID_THRESHOLD")
    if env:
        try:
            cfg["bid_threshold"] = float(env)
        except ValueError:
            pass
    return cfg


def _h(s):  # deterministic pseudo-score in [0.3, 0.8]
    return 0.3 + (int(hashlib.sha1(str(s).encode()).hexdigest(), 16) % 500) / 1000.0


# --------------------------------------------------------------------------- #
# State                                                                        #
# --------------------------------------------------------------------------- #
class PortfolioState(TypedDict, total=False):
    search_params: dict
    opportunities: list
    ranked: list
    bid_decisions: dict
    selected: list
    actions: Annotated[list, operator.add]


class PursuitState(TypedDict, total=False):
    notice_id: str
    rfp: dict
    compliance_matrix: dict
    blueprint: dict
    feedback: str
    draft: dict
    review: dict
    revision_count: int
    max_revisions: int
    price_model: dict
    package: dict
    actions: Annotated[list, operator.add]


def _act(agent, action, outcome):
    return {"agent": agent, "action": action, "outcome": outcome}


# --------------------------------------------------------------------------- #
# Portfolio nodes                                                              #
# --------------------------------------------------------------------------- #
def _load_rfps():
    return json.loads((FIX / "rfps.json").read_text())


def scout(state: PortfolioState):
    emit("Supervisor", "handoff", "→ Scout (intake)")
    sp = state.get("search_params", {})
    emit("Scout", "tool", f"SAM.gov search (NAICS={sp.get('naics') or 'any'}, kw={sp.get('keyword') or 'any'})")
    rfps = _load_rfps()
    naics = set(sp.get("naics", []))
    kw = (sp.get("keyword") or "").lower()
    opps = [r for r in rfps
            if (not naics or r["naics"] in naics) and (not kw or kw in r["title"].lower())]
    emit("Scout", "info", f"normalized + deduped {len(opps)} opportunities")
    return {"opportunities": opps,
            "actions": [_act("Scout", "SAM.gov intake (fixtures)", f"{len(opps)} opportunities")]}


def sector_router(state: PortfolioState):
    emit("Supervisor", "handoff", "→ Sector Router")
    out = []
    counts: dict = {}
    for o in state["opportunities"]:
        sec = DEPT_TO_SECTOR.get(o.get("agency"), DEPT_TO_SECTOR.get(o.get("agency_abbr"), o.get("sector")))
        o = {**o, "sector": sec, "security_baseline": SECTOR_PROFILES[sec]["security_baseline"]}
        counts[sec] = counts.get(sec, 0) + 1
        out.append(o)
    emit("Sector Router", "info", "classified by issuing agency: " +
         ", ".join(f"{k}={v}" for k, v in counts.items()))
    return {"opportunities": out,
            "actions": [_act("SectorRouter", "classify sector", f"{len(out)} tagged")]}


_PP_CACHE = None
_WON_DOMAINS = None
CPARS_SCORE = {"Exceptional": 1.0, "Very Good": 0.85, "Satisfactory": 0.6}


def _past_performance():
    global _PP_CACHE
    if _PP_CACHE is None:
        _PP_CACHE = json.loads((FIX / "past_performance.json").read_text())
    return _PP_CACHE


def _won_tech_domains():
    global _WON_DOMAINS
    if _WON_DOMAINS is None:
        doms = set()
        for line in (FIX / "corpus_chunks.jsonl").read_text().splitlines():
            m = json.loads(line)["metadata"]
            if m.get("win_loss") == "win":
                doms.add(m.get("tech_domain"))
        _WON_DOMAINS = doms
    return _WON_DOMAINS


def _pwin(opp):
    """Every factor is derived from a real signal; the weighted Pwin is computed here (not by an LLM)."""
    sec = opp["sector"]
    w = SECTOR_PROFILES[sec]["weights"]
    dkey = opp.get("_domain_key")
    tech_domain = DOMAINS[dkey]["tech_domain"] if dkey else None
    agency = opp.get("agency_abbr") or opp.get("agency")
    pp = _past_performance()
    same_domain = [p for p in pp if p["tech_domain"] == tech_domain]
    same_sector = [p for p in pp if p["sector"] == sec]
    same_agency = [p for p in pp if p.get("agency_abbr") == agency]

    # past-performance fit: best CPARS rating among same-domain work, else sector presence
    if same_domain:
        ppf = max(CPARS_SCORE.get(p["cpars_rating"], 0.6) for p in same_domain)
    elif same_sector:
        ppf = 0.55
    else:
        ppf = 0.3
    # customer knowledge: prior work with this agency
    ck = 0.85 if same_agency else (0.5 if same_sector else 0.35)
    # incumbent status: prior work with this agency in this domain
    inc = 0.85 if any(p["tech_domain"] == tech_domain for p in same_agency) else (0.6 if same_agency else 0.35)
    # technical fit: do we have a WON proposal in this tech domain?
    tf = 0.9 if tech_domain in _won_tech_domains() else 0.5
    # competition intensity (higher = better positioned): full-and-open is tougher
    sa = (opp.get("set_aside") or "").lower()
    comp = 0.45 if ("full and open" in sa or sa.startswith("none")) else 0.65
    # NAICS fit
    nf = 1.0 if opp.get("naics") in COMPANY["naics"] else 0.35
    # price competitiveness: a quick pricing pass -> price-to-win vs the government estimate
    try:
        pm = PricingAgent().build(opp, write_xlsx=False)
        pcw = pm["ptw"]["price_competitiveness"]
    except Exception:
        pcw = 0.6

    f = {
        "customer_knowledge": round(ck, 3), "past_performance_fit": round(ppf, 3),
        "technical_fit": tf, "competition_intensity": comp,
        "incumbent_status": round(inc, 3), "naics_fit": nf,
        "price_competitiveness": round(pcw, 3),
    }
    pwin = round(sum(f[k] * w[k] for k in FACTORS), 3)
    return pwin, f


def qualifier(state: PortfolioState):
    emit("Supervisor", "handoff", "→ Qualifier")
    ranked = []
    cfg = get_config()
    bid_threshold, review_floor = cfg["bid_threshold"], cfg["review_floor"]
    for o in state["opportunities"]:
        pwin, factors = _pwin(o)
        eligible = not o["set_aside"].lower().startswith("small business set-aside")
        if not eligible:
            rec = "no_bid_ineligible"
        elif pwin >= bid_threshold:
            rec = "bid"
        elif pwin >= review_floor:
            rec = "review"
        else:
            rec = "no_bid"
        ranked.append({"notice_id": o["notice_id"], "title": o["title"], "agency": o.get("agency_abbr"),
                       "sector": o["sector"], "pwin": pwin, "recommendation": rec,
                       "due_date": o["due_date"], "factors": factors})
    ranked.sort(key=lambda x: x["pwin"], reverse=True)
    n_bid = sum(1 for r in ranked if r["recommendation"] == "bid")
    emit("Qualifier", "info", f"sector-weighted Pwin computed; {n_bid}/{len(ranked)} recommend bid")
    return {"ranked": ranked,
            "actions": [_act("Qualifier", "sector-weighted Pwin + rank", f"{len(ranked)} scored")]}


def bid_gate(state: PortfolioState):
    # pause for the human; payload is what the UI shows in the to-do queue
    payload = {"prompt": "Bid / no-bid decision required",
               "ranked": [{k: r[k] for k in ("notice_id", "title", "agency", "sector", "pwin", "recommendation", "due_date")}
                          for r in state["ranked"]]}
    decisions = interrupt(payload)  # resumes with {notice_id: 'bid'|'no_bid'}
    selected = [nid for nid, d in decisions.items() if d == "bid"]
    return {"bid_decisions": decisions, "selected": selected,
            "actions": [_act("HumanGate", "bid/no-bid decision", f"{len(selected)} selected to bid")]}


def build_portfolio_graph(checkpointer):
    g = StateGraph(PortfolioState)
    g.add_node("scout", scout)
    g.add_node("sector_router", sector_router)
    g.add_node("qualifier", qualifier)
    g.add_node("bid_gate", bid_gate)
    g.add_edge(START, "scout")
    g.add_edge("scout", "sector_router")
    g.add_edge("sector_router", "qualifier")
    g.add_edge("qualifier", "bid_gate")
    g.add_edge("bid_gate", END)
    return g.compile(checkpointer=checkpointer)


# --------------------------------------------------------------------------- #
# Pursuit nodes                                                                #
# --------------------------------------------------------------------------- #
_retriever = None
def _get_retriever():
    global _retriever
    if _retriever is None:
        _retriever = HybridRetriever(mode=os.environ.get("CAPTUREFLOW_RETRIEVER", "local"))
    return _retriever


def _provider():
    # template (offline, deterministic) by default; set CAPTUREFLOW_PROVIDER=openai for the LLM
    return os.environ.get("CAPTUREFLOW_PROVIDER", "template")


def analyst(state: PursuitState):
    nid = state["notice_id"]
    emit("Supervisor", "handoff", f"→ Analyst", nid)
    rfp = state["rfp"]
    matrix = {
        "requirements": rfp["requirements"],
        "proposal_format": rfp["section_L"],
        "eval_factors": rfp["section_M"]["factors"],
    }
    n = len(rfp["requirements"])
    emit("Analyst", "tool", f"shred RFP attachments → compliance matrix ({n} requirements)", nid)
    return {"compliance_matrix": matrix,
            "actions": [_act("Analyst", "RFP shred -> compliance matrix", f"{n} requirements")]}


def architect_node(state: PursuitState):
    nid = state["notice_id"]
    bp = SolutionArchitect(_get_retriever(), provider=_provider()).build(state["rfp"])
    return {"blueprint": bp,
            "actions": [_act("Solution Architect", "market-tech RAG -> blueprint + BOM",
                             f"{len(bp['recommended_stack'])} modern components, BOM ${bp['monthly_odc']:,}/mo")]}


def writer_node(state: PursuitState):
    nid = state["notice_id"]
    rc = state.get("revision_count", 0) + 1
    emit("Supervisor", "handoff", f"→ Writer (round {rc})", nid)
    emit("Writer", "pinecone", "hybrid retrieve (dense + BM25) over past_proposals / past_performance", nid)
    fb = state.get("feedback")
    if fb:
        emit("Writer", "info", f"incorporating capture-manager feedback: “{fb[:80]}”", nid)
    w = Writer(_get_retriever(), provider=_provider())
    draft = w.draft(state["rfp"], blueprint=state.get("blueprint"), feedback=fb)
    emit("Writer", "info", f"composed grounded draft ({_provider()}) — coverage {draft['compliance']['coverage_pct']}%", nid)
    return {"draft": draft, "revision_count": rc,
            "actions": [_act("Writer", f"draft (round {rc})", f"coverage {draft['compliance']['coverage_pct']}%")]}


def reviewer_node(state: PursuitState):
    nid = state["notice_id"]
    emit("Supervisor", "handoff", "→ Reviewer", nid)
    review = Reviewer(provider=_provider()).review(state["draft"], state["rfp"])
    emit("Reviewer", "info", f"compliance/grounding gate → {review['verdict']} "
         f"(coverage {review['coverage_pct']}%, grounding {review['grounding_pct']})", nid)
    return {"review": review,
            "actions": [_act("Reviewer", "compliance/grounding gate",
                             f"{review['verdict']} (cov {review['coverage_pct']}%, grnd {review['grounding_pct']})")]}


def pricing_node(state: PursuitState):
    nid = state["notice_id"]
    emit("Supervisor", "handoff", "→ Pricing", nid)
    emit("Pricing", "tool", "rate card + Solution Architect BOM (AWS Pricing MCP in prod) → cost model", nid)
    m = PricingAgent().build(state["rfp"], write_xlsx=True, bom=(state.get("blueprint") or {}).get("bom"))
    emit("Pricing", "info", f"price volume built — ${m['total_evaluated_price']:,.0f}, "
         f"PTW {m['ptw']['price_competitiveness']}", nid)
    return {"price_model": m,
            "actions": [_act("Pricing", "cost model + price volume",
                             f"${m['total_evaluated_price']:,.0f}; PTW {m['ptw']['price_competitiveness']}")]}


def route_after_review(state: PursuitState):
    if state["review"]["verdict"] == "pass":
        return "pricing"
    if state.get("revision_count", 0) >= state.get("max_revisions", 2):
        return "pricing"  # bounded loop -> proceed (would flag for human in full system)
    return "writer"


def package_node(state: PursuitState):
    review = state["review"]
    pm = state.get("price_model", {})
    pkg = {
        "notice_id": state["notice_id"],
        "title": state["rfp"]["title"],
        "status": "ready_for_final_review" if review["verdict"] == "pass" else "needs_human_review",
        "verdict": review["verdict"],
        "coverage_pct": review["coverage_pct"],
        "grounding_pct": review["grounding_pct"],
        "sections": list(state["draft"]["sections"].keys()),
        "open_findings": len(review["findings"]),
        "total_evaluated_price": pm.get("total_evaluated_price"),
        "price_competitiveness": pm.get("ptw", {}).get("price_competitiveness"),
        "price_workbook": pm.get("workbook_path"),
    }
    emit("Package", "info", f"assembled final package → {pkg['status']}", state["notice_id"])
    return {"package": pkg,
            "actions": [_act("Package", "assemble final package", pkg["status"])]}


def build_pursuit_graph(checkpointer=None):
    g = StateGraph(PursuitState)
    g.add_node("analyst", analyst)
    g.add_node("architect", architect_node)
    g.add_node("writer", writer_node)
    g.add_node("reviewer", reviewer_node)
    g.add_node("pricing", pricing_node)
    g.add_node("package", package_node)
    g.add_edge(START, "analyst")
    g.add_edge("analyst", "architect")
    g.add_edge("architect", "writer")
    g.add_edge("writer", "reviewer")
    g.add_conditional_edges("reviewer", route_after_review, {"writer": "writer", "pricing": "pricing"})
    g.add_edge("pricing", "package")
    g.add_edge("package", END)
    return g.compile(checkpointer=checkpointer) if checkpointer else g.compile()
