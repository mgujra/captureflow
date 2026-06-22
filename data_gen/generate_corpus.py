#!/usr/bin/env python3
"""
CaptureFlow synthetic-data generator.

Produces a coherent, fictional corpus for the mock-first pipeline:
  - company_profile.json   one fictional firm (Example Federal Services Co.)
  - market_tech.json       legacy -> modern technology mappings
  - boilerplate.json       reusable corporate / qualifications content
  - past_performance.json  CPARS-style project write-ups
  - rfps.json              synthetic solicitations (SOW + Section L/M + requirements)
  - proposals.json         WINNING proposals paired 1:1 to each RFP
  - split.json             corpus vs held-out (held-out proposals = eval gold)
  - corpus_chunks.jsonl    section-typed, metadata-tagged chunks (corpus only)

Two generation modes:
  --provider template   (default) deterministic, offline, NO API keys, NO paid calls
  --provider openai     uses OpenAI to expand each section (needs OPENAI_API_KEY)

The pairing (RFP first, then a proposal that answers it) guarantees the proposals
are responsive and gives us held-out gold pairs for evaluation.
"""
from __future__ import annotations
import argparse, json, hashlib, random
from datetime import date, timedelta
from pathlib import Path

# --------------------------------------------------------------------------- #
# Content banks (fictional)                                                    #
# --------------------------------------------------------------------------- #

COMPANY = {
    "name": "Example Federal Services Co.",
    "abbr": "EFSC",
    "naics": ["541512", "541511", "541519", "541513", "518210"],
    "certifications": ["CMMI Level 3 (DEV)", "ISO 9001:2015", "ISO 27001"],
    "clearances": ["Facility Clearance: Secret", "Cleared staff: up to TS/SCI"],
    "capabilities": [
        "Data engineering and analytics modernization",
        "Cloud migration and DevSecOps",
        "Zero-trust cybersecurity",
        "Custom software and digital services",
        "Geospatial and mission data systems",
    ],
    "rate_card": {  # fully loaded hourly rates (fictional, USD)
        "Program Manager": 195, "Solutions Architect": 210, "Senior Data Engineer": 175,
        "Data Engineer": 140, "Cloud Engineer": 160, "Cybersecurity Analyst": 165,
        "Site Reliability Engineer": 170, "Business Analyst": 130, "Scrum Master": 150,
        "QA Engineer": 125,
    },
    "key_personnel": [
        {"name": "A. Whitfield", "role": "Program Manager", "years": 18},
        {"name": "R. Okonkwo", "role": "Solutions Architect", "years": 15},
        {"name": "M. Delgado", "role": "Senior Data Engineer", "years": 12},
        {"name": "J. Park", "role": "Cybersecurity Lead", "years": 14},
    ],
}

SECTOR_AGENCIES = {
    "defense": [
        ("Department of the Air Force", "U.S. Air Force"),
        ("Department of the Navy", "U.S. Navy"),
        ("Department of the Army", "U.S. Army"),
        ("Defense Logistics Agency", "DLA"),
    ],
    "national_security": [
        ("National Geospatial-Intelligence Agency", "NGA"),
        ("Defense Intelligence Agency", "DIA"),
        ("Office of the Director of National Intelligence", "ODNI"),
    ],
    "civil": [
        ("Department of Veterans Affairs", "VA"),
        ("Department of Health and Human Services", "HHS"),
        ("Department of the Treasury (IRS)", "IRS"),
        ("Department of Homeland Security (CISA)", "CISA"),
    ],
}

SECURITY_BASELINE = {
    "defense": "DoD Impact Level 5 (DISA SRG)",
    "national_security": "IC ICD 503 / classified cloud enclave",
    "civil": "FedRAMP Moderate",
}

# domain -> scope verbs, requirement seeds, modern + legacy tech
DOMAINS = {
    "data_engineering": {
        "title": "Enterprise Data Platform Modernization",
        "tech_domain": "data_pipeline",
        "legacy": ["on-prem Hadoop/HDFS", "hand-coded ETL", "Oracle data warehouse"],
        "modern": ["S3 data lake", "AWS Glue + Apache Spark", "Kinesis streaming", "dbt", "Redshift/lakehouse"],
        "reqs": [
            "ingest streaming and batch data from at least five source systems",
            "provide a governed data catalog with row-level access control",
            "deliver near-real-time analytics dashboards to mission users",
            "achieve 99.9% pipeline availability with automated data-quality checks",
        ],
    },
    "cloud_migration": {
        "title": "Cloud Migration and DevSecOps",
        "tech_domain": "cloud_platform",
        "legacy": ["on-prem VMware", "monolithic Java application", "manual deployments"],
        "modern": ["containerized microservices on EKS", "Terraform IaC", "CI/CD with GitHub Actions", "blue/green deploys"],
        "reqs": [
            "migrate twelve legacy applications to the cloud with minimal downtime",
            "implement infrastructure-as-code for all provisioned resources",
            "establish a CI/CD pipeline with automated security scanning",
            "provide continuous monitoring and rollback capability",
        ],
    },
    "cyber_zero_trust": {
        "title": "Zero Trust Network Implementation",
        "tech_domain": "cybersecurity",
        "legacy": ["perimeter firewall model", "static VPN access"],
        "modern": ["identity-based microsegmentation", "ICAM/SSO", "continuous device posture", "SIEM with UEBA"],
        "reqs": [
            "implement a zero-trust architecture aligned to the agency reference model",
            "enforce least-privilege access with continuous authentication",
            "integrate centralized logging and 24x7 threat monitoring",
            "support phased rollout across three operating environments",
        ],
    },
    "custom_software": {
        "title": "Digital Services and Custom Software",
        "tech_domain": "software_dev",
        "legacy": ["legacy COBOL forms", "waterfall delivery"],
        "modern": ["React front-end", "API-first services", "human-centered design", "agile/scaled-agile delivery"],
        "reqs": [
            "deliver a Section 508-compliant, user-centered web application",
            "expose secure, documented APIs for downstream consumers",
            "operate in two-week agile sprints with demonstrable increments",
            "achieve an ATO-ready security posture at delivery",
        ],
    },
    "geospatial": {
        "title": "Geospatial Analytics Support",
        "tech_domain": "geospatial",
        "legacy": ["desktop GIS workstations", "manual imagery triage"],
        "modern": ["cloud-native geospatial pipeline", "ML-assisted object detection", "STAC imagery catalog"],
        "reqs": [
            "process high-volume imagery into analysis-ready data products",
            "apply ML-assisted detection to reduce analyst workload",
            "publish products through a standards-based discovery service",
            "maintain provenance and chain-of-custody for all products",
        ],
    },
    "health_it": {
        "title": "Health Data Interoperability",
        "tech_domain": "health_it",
        "legacy": ["point-to-point HL7 interfaces", "siloed clinical databases"],
        "modern": ["FHIR APIs", "event-driven integration", "consent-aware data sharing"],
        "reqs": [
            "implement FHIR-based interoperability across four clinical systems",
            "ensure HIPAA-aligned handling of protected health information",
            "provide consent management and audit logging",
            "deliver population-health analytics to program staff",
        ],
    },
}

CONTRACT_TYPES = ["FFP", "T&M", "CPFF"]
SET_ASIDES = ["None (full and open)", "None (full and open)", "Small Business (subcontract goals)"]

WIN_THEMES = [
    "low-risk, proven delivery team with relevant agency experience",
    "modern, managed-cloud architecture that reduces total cost of ownership",
    "security-first engineering with continuous ATO",
    "measurable mission outcomes delivered in the first 90 days",
    "human-centered design that drives user adoption",
    "automation that cuts manual effort and improves data quality",
]

EVAL_FACTORS = [
    "Technical Approach", "Management Approach", "Past Performance", "Price",
]

# --------------------------------------------------------------------------- #
# Seed grid: deliberate variety incl. legacy eras and a couple of losses      #
# --------------------------------------------------------------------------- #

def build_seeds():
    """(domain, sector, tech_era, contract_type, outcome) tuples."""
    return [
        ("data_engineering", "civil",            "legacy", "FFP",  "win"),
        ("data_engineering", "defense",          "modern", "CPFF", "win"),
        ("cloud_migration",  "defense",          "legacy", "FFP",  "win"),
        ("cloud_migration",  "civil",            "modern", "T&M",  "win"),
        ("cyber_zero_trust", "civil",            "modern", "FFP",  "win"),
        ("cyber_zero_trust", "national_security","modern", "CPFF", "loss"),
        ("custom_software",  "civil",            "legacy", "T&M",  "win"),
        ("custom_software",  "defense",          "modern", "FFP",  "win"),
        ("geospatial",       "national_security","modern", "CPFF", "win"),
        ("geospatial",       "defense",          "legacy", "T&M",  "win"),
        ("health_it",        "civil",            "legacy", "FFP",  "win"),
        ("health_it",        "civil",            "modern", "T&M",  "loss"),
        ("data_engineering", "civil",            "modern", "FFP",  "win"),
        ("cloud_migration",  "national_security","modern", "CPFF", "win"),
        ("cyber_zero_trust", "defense",          "legacy", "FFP",  "win"),
    ]

# --------------------------------------------------------------------------- #
# Text generation (template mode; OpenAI hook optional)                        #
# --------------------------------------------------------------------------- #

class Generator:
    def __init__(self, provider="template", rng=None):
        self.provider = provider
        self.rng = rng or random.Random(7)
        self._client = None
        if provider == "openai":
            from openai import OpenAI  # lazy import
            self._client = OpenAI()

    VOICE = {
        "offeror": ("You are an offeror writing a federal PROPOSAL. Use first-person active voice "
                    "('We will...', 'Our team...'). Be concise and specific, 3-5 sentences. "
                    "No marketing fluff. Never write 'the contractor' or third person."),
        "government": ("You are a government author writing a SOLICITATION. Use third-person government "
                       "voice ('The Government requires...', 'The contractor shall...'). "
                       "Be concise and specific, 3-5 sentences."),
    }

    def expand(self, instruction: str, fallback: str, voice: str = "offeror") -> str:
        """Return LLM-expanded prose (openai) or the deterministic fallback (template).

        voice: 'offeror' for proposal sections (first person), 'government' for RFP text.
        """
        if self.provider != "openai":
            return fallback
        resp = self._client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": self.VOICE[voice]},
                {"role": "user", "content": instruction},
            ],
            temperature=0.7,
        )
        return resp.choices[0].message.content.strip()


# --------------------------------------------------------------------------- #
# Builders                                                                     #
# --------------------------------------------------------------------------- #

def _hash(*parts) -> str:
    return hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest()[:10]

def make_market_tech():
    out = []
    for dkey, d in DOMAINS.items():
        for legacy in d["legacy"]:
            out.append({
                "id": "mt_" + _hash(dkey, legacy),
                "tech_domain": d["tech_domain"],
                "legacy": legacy,
                "modern": d["modern"],
                "tradeoffs": f"Modern managed services replace {legacy}: lower operational burden, "
                             f"elastic scale, and stronger security posture, at the cost of cloud "
                             f"spend that must be governed.",
                "when_to_prefer_legacy": "Only when a requirement mandates on-prem/air-gapped operation "
                                         "without an accredited cloud option.",
            })
    return out

def make_boilerplate():
    items = [
        ("corporate_overview", f"{COMPANY['name']} delivers data, cloud, cyber, and digital services to "
                               "federal missions. Our delivery model pairs senior architects with agile "
                               "engineering teams and a continuous-ATO security practice."),
        ("certifications", "Our quality and security posture includes " + ", ".join(COMPANY["certifications"]) +
                           ". " + " ".join(COMPANY["clearances"]) + "."),
        ("security_approach", "We engineer to a continuous-ATO model: security controls are implemented as "
                              "code, evidence is collected automatically, and authorizing officials receive "
                              "near-real-time control status."),
        ("quality_approach", "Our CMMI Level 3 processes provide repeatable estimation, peer review, and "
                             "measurable defect containment across the delivery lifecycle."),
    ]
    return [{"id": "bp_" + _hash(t), "topic": t, "text": txt} for t, txt in items]

def make_past_performance(rng):
    out = []
    for dkey, d in DOMAINS.items():
        for sector, agencies in SECTOR_AGENCIES.items():
            if rng.random() < 0.45:
                continue
            dept, abbr = rng.choice(agencies)
            value = rng.choice([4.5, 8.2, 12.0, 18.5, 24.0])
            out.append({
                "id": "pp_" + _hash(dkey, abbr),
                "project": f"{d['title']} for {abbr}",
                "agency": dept, "agency_abbr": abbr, "sector": sector,
                "tech_domain": d["tech_domain"],
                "contract_value_m": value,
                "period": "2021-2024",
                "role": "Prime",
                "cpars_rating": rng.choice(["Exceptional", "Very Good", "Very Good", "Satisfactory"]),
                "summary": f"{COMPANY['abbr']} delivered {d['title'].lower()} for {abbr}, "
                           f"modernizing {rng.choice(d['legacy'])} to {', '.join(d['modern'][:2])}. "
                           f"Outcomes included improved availability, reduced manual effort, and an "
                           f"accredited security posture.",
            })
    return out

def make_rfp(gen, rng, idx, seed):
    dkey, sector, era, ctype, outcome = seed
    d = DOMAINS[dkey]
    dept, abbr = rng.choice(SECTOR_AGENCIES[sector])
    naics = rng.choice(COMPANY["naics"])
    posted = date(2026, 1, 1) + timedelta(days=rng.randint(0, 150))
    due = posted + timedelta(days=rng.choice([21, 30, 35, 45]))
    notice_id = f"EFSC-RFP-{idx:03d}"
    reqs = []
    for i, r in enumerate(d["reqs"], 1):
        reqs.append({
            "id": f"C.{i}", "section": "C", "mandatory": True,
            "text": f"The contractor shall {r}.",
        })
    # a couple of Section L (instructions) and M (evaluation) derived items
    section_L = {
        "volumes": ["Volume I - Technical", "Volume II - Management", "Volume III - Price"],
        "page_limit_technical": rng.choice([20, 25, 30]),
        "format": "12-pt serif, single-spaced, 1-inch margins; submit PDF + price in Excel",
    }
    section_M = {
        "factors": EVAL_FACTORS,
        "basis": "Best value tradeoff; non-price factors when combined are more important than price",
    }
    background = gen.expand(
        f"Write a 3-sentence background/SOW intro for a {abbr} solicitation titled '{d['title']}' "
        f"({sector} sector). The incumbent environment uses {', '.join(d['legacy'])}.",
        fallback=(f"{dept} ({abbr}) requires support to deliver {d['title'].lower()}. "
                  f"The current environment relies on {', '.join(d['legacy'])}, which limits scalability, "
                  f"security, and mission responsiveness. The Government seeks a contractor to modernize "
                  f"these capabilities under a {ctype} contract at the {SECURITY_BASELINE[sector]} baseline."),
        voice="government",
    )
    return {
        "notice_id": notice_id, "title": d["title"], "agency": dept, "agency_abbr": abbr,
        "sector": sector, "naics": naics, "set_aside": rng.choice(SET_ASIDES),
        "contract_type": ctype, "tech_era": era,
        "security_baseline": SECURITY_BASELINE[sector],
        "posted_date": posted.isoformat(), "due_date": due.isoformat(),
        "background": background, "scope": [r["text"] for r in reqs],
        "section_L": section_L, "section_M": section_M, "requirements": reqs,
        "_domain_key": dkey, "_outcome": outcome,
    }

def make_proposal(gen, rng, rfp):
    d = DOMAINS[rfp["_domain_key"]]
    era = rfp["tech_era"]
    abbr = rfp["agency_abbr"]
    # modernization: even legacy-era seeds propose modern tech in the WINNING proposal
    tech = d["modern"]
    legacy_alt = ", ".join(d["legacy"]) if era == "legacy" else ""
    themes = rng.sample(WIN_THEMES, 3)
    year = rng.choice([2023, 2024, 2025])

    sections = {}
    sections["exec_summary"] = gen.expand(
        f"Write a 4-sentence executive summary for a winning {abbr} proposal on '{d['title']}', "
        f"emphasizing these win themes: {themes}.",
        fallback=(f"{COMPANY['name']} is pleased to propose {d['title'].lower()} for {abbr}. "
                  f"Our solution is built on {', '.join(tech[:3])}, delivering a modern, secure, "
                  f"and scalable capability. We win on {themes[0]} and {themes[1]}. "
                  f"Our team reduces risk through proven delivery and a continuous-ATO security model."),
    )
    sections["technical_approach"] = gen.expand(
        f"Write a 5-sentence technical approach for '{d['title']}' using {tech}. Address: "
        f"{'; '.join(r['text'] for r in rfp['requirements'])}.",
        fallback=(
            f"Our technical approach modernizes the environment using {', '.join(tech)}. "
            + " ".join(
                f"To {r['text'].replace('The contractor shall ', '').rstrip('.')}, "
                f"we apply {tech[i % len(tech)]} with automated testing and monitoring."
                for i, r in enumerate(rfp["requirements"])
            )
            + (f" Where the legacy environment relied on {legacy_alt}, we migrate to managed cloud services "
               f"to improve scale and security." if legacy_alt else "")
        ),
    )
    sections["management_approach"] = gen.expand(
        f"Write a 4-sentence management approach (agile, risk, staffing) for {abbr}.",
        fallback=(f"We deliver in two-week agile sprints led by a dedicated Program Manager and Scrum Master. "
                  f"Risk is managed through a living register with weekly burndown and Government visibility. "
                  f"Our CMMI Level 3 processes ensure repeatable estimation and peer review. "
                  f"Staffing blends senior architects with cleared engineers sized to the {rfp['contract_type']} scope."),
    )
    pm = COMPANY["key_personnel"][0]
    sa = COMPANY["key_personnel"][1]
    sections["staffing"] = (
        f"Key personnel include {pm['name']} (Program Manager, {pm['years']} yrs) and "
        f"{sa['name']} (Solutions Architect, {sa['years']} yrs). The team is staffed from our "
        f"rate-card labor categories and meets the {rfp['security_baseline']} clearance requirements."
    )
    sections["past_performance"] = (
        f"{COMPANY['abbr']} has delivered comparable {d['title'].lower()} engagements across the "
        f"{rfp['sector']} sector, with CPARS ratings of Very Good to Exceptional, demonstrating "
        f"relevant scope, complexity, and agency context."
    )
    # simple price summary (formula-style values come later from the Pricing agent)
    base_hours = rng.choice([12000, 18000, 24000])
    blended = rng.choice([155, 165, 175])
    price = base_hours * blended
    sections["pricing_summary"] = (
        f"Proposed {rfp['contract_type']} price reflects approximately {base_hours:,} labor hours at a "
        f"blended rate of ${blended}/hr plus cloud Other Direct Costs, for an estimated "
        f"${price:,} base-year value. Option years apply 3% escalation."
    )

    return {
        "doc_id": f"PROP-{rfp['notice_id']}",
        "notice_id": rfp["notice_id"],
        "win_loss": rfp["_outcome"],
        "win_themes": themes,
        "tech_stack": tech,
        "legacy_alt": legacy_alt,
        "year": year,
        "sections": sections,
    }

# --------------------------------------------------------------------------- #
# Chunking                                                                     #
# --------------------------------------------------------------------------- #

def chunk_proposal(proposal, rfp):
    chunks = []
    for stype, text in proposal["sections"].items():
        # one chunk per section here; real loader can split further on length
        chunks.append({
            "chunk_id": "ch_" + _hash(proposal["doc_id"], stype),
            "doc_id": proposal["doc_id"],
            "notice_id": rfp["notice_id"],
            "section_type": stype,
            "text": text,
            "metadata": {
                "sector": rfp["sector"], "agency": rfp["agency_abbr"], "naics": rfp["naics"],
                "win_loss": proposal["win_loss"], "tech_domain": DOMAINS[rfp["_domain_key"]]["tech_domain"],
                "legacy_alt": proposal["legacy_alt"], "year": proposal["year"],
                "contract_type": rfp["contract_type"], "section_type": stype,
            },
        })
    return chunks

# --------------------------------------------------------------------------- #
# Main                                                                         #
# --------------------------------------------------------------------------- #

def main():
    ap = argparse.ArgumentParser(description="Generate CaptureFlow synthetic corpus.")
    ap.add_argument("--provider", choices=["template", "openai"], default="template")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--holdout", type=int, default=3, help="number of WON proposals held out as eval gold")
    default_out = Path(__file__).resolve().parent.parent / "data" / "fixtures"
    ap.add_argument("--out", type=Path, default=default_out)
    args = ap.parse_args()

    rng = random.Random(args.seed)
    gen = Generator(provider=args.provider, rng=rng)
    args.out.mkdir(parents=True, exist_ok=True)

    seeds = build_seeds()
    rfps, proposals = [], []
    for i, seed in enumerate(seeds, 1):
        rfp = make_rfp(gen, rng, i, seed)
        prop = make_proposal(gen, rng, rfp)
        rfps.append(rfp)
        proposals.append(prop)

    # split: hold out N winning proposals as eval gold; their RFPs stay, proposals hidden from corpus
    wins = [p for p in proposals if p["win_loss"] == "win"]
    held = set(p["notice_id"] for p in rng.sample(wins, min(args.holdout, len(wins))))
    split = {
        "held_out": sorted(held),
        "corpus": sorted(p["notice_id"] for p in proposals if p["notice_id"] not in held),
    }

    # corpus chunks exclude held-out proposals (so the system must generalize, not copy gold)
    rfp_by_id = {r["notice_id"]: r for r in rfps}
    corpus_chunks = []
    for prop in proposals:
        if prop["notice_id"] in held:
            continue
        corpus_chunks.extend(chunk_proposal(prop, rfp_by_id[prop["notice_id"]]))

    artifacts = {
        "company_profile.json": COMPANY,
        "market_tech.json": make_market_tech(),
        "boilerplate.json": make_boilerplate(),
        "past_performance.json": make_past_performance(rng),
        "rfps.json": rfps,
        "proposals.json": proposals,
        "split.json": split,
    }
    for name, data in artifacts.items():
        (args.out / name).write_text(json.dumps(data, indent=2))
    with (args.out / "corpus_chunks.jsonl").open("w") as f:
        for ch in corpus_chunks:
            f.write(json.dumps(ch) + "\n")

    # summary
    print(f"[generate_corpus] provider={args.provider}  out={args.out}")
    print(f"  RFPs:            {len(rfps)}")
    print(f"  Proposals:       {len(proposals)}  (wins={len(wins)}, losses={len(proposals)-len(wins)})")
    print(f"  Held-out (gold): {len(held)}  -> {sorted(held)}")
    print(f"  Corpus chunks:   {len(corpus_chunks)}")
    print(f"  Past-perf recs:  {len(artifacts['past_performance.json'])}")
    print(f"  Market-tech:     {len(artifacts['market_tech.json'])}")
    print("  Files written:   " + ", ".join(artifacts.keys()) + ", corpus_chunks.jsonl")


if __name__ == "__main__":
    main()
