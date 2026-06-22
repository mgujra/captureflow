#!/usr/bin/env python3
"""
Pricing agent -- builds the cost/price volume and a price-to-win (PTW) check.

Deterministic and offline: a labor basis-of-estimate against the company rate card,
cloud Other Direct Costs by domain, indirect rates + fee, multi-year escalation, and a
PTW comparison to a (synthetic) government estimate. Emits a PriceModel and writes a
formatted .xlsx whose totals are LIVE Excel formulas (not hardcoded numbers).

  python3 agents/pricing.py --notice EFSC-RFP-003
"""
from __future__ import annotations
import sys, json, argparse, hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "data" / "fixtures"
PRICE_DIR = ROOT / "data" / "price"
sys.path.insert(0, str(ROOT / "data_gen"))
from generate_corpus import COMPANY, DOMAINS

# --- cost model parameters (config) ---
HOURS_FT = 1920
LABOR_MIX = {"Program Manager": 0.5, "Solutions Architect": 1.0, "Senior Data Engineer": 1.0,
             "Data Engineer": 2.0, "Cloud Engineer": 1.0, "Cybersecurity Analyst": 0.5,
             "QA Engineer": 0.5}                      # FTEs by labor category
ODC_MONTHLY = {"data_pipeline": 25000, "cloud_platform": 20000, "cybersecurity": 12000,
               "software_dev": 8000, "geospatial": 30000, "health_it": 10000}
OVERHEAD, GA, FEE, ESC = 0.30, 0.10, 0.07, 0.03
OPTION_YEARS = 2


def _h01(s):
    return (int(hashlib.sha1(str(s).encode()).hexdigest(), 16) % 1000) / 1000.0


class PricingAgent:
    def build(self, rfp, write_xlsx=True, out_dir=None, bom=None):
        rates = COMPANY["rate_card"]
        domain = DOMAINS[rfp["_domain_key"]]["tech_domain"] if rfp.get("_domain_key") else "software_dev"

        # labor basis-of-estimate (rates ONLY from the rate card)
        labor, gaps = [], []
        direct_labor = 0.0
        for cat, fte in LABOR_MIX.items():
            if cat not in rates:
                gaps.append(f"missing rate-card category: {cat}")
                continue
            hours = round(fte * HOURS_FT)
            ext = hours * rates[cat]
            direct_labor += ext
            labor.append({"category": cat, "hours": hours, "rate": rates[cat], "extended": ext})

        if bom:                                  # cloud ODCs from the Solution Architect's BOM
            odc_annual = sum(b.get("monthly_cost", 0) for b in bom) * 12
            odc_source = "solution_architect_bom"
        else:
            odc_annual = ODC_MONTHLY.get(domain, 10000) * 12
            odc_source = "domain_default"
        overhead = direct_labor * OVERHEAD
        subtotal = direct_labor + overhead + odc_annual
        ga = subtotal * GA
        cost = subtotal + ga
        fee = cost * FEE
        base_total = cost + fee

        by_year = []
        for n in range(OPTION_YEARS + 1):
            mult = (1 + ESC) ** n
            by_year.append({"year": "Base" if n == 0 else f"Option {n}", "total": round(base_total * mult, 2)})
        total = round(sum(y["total"] for y in by_year), 2)

        # CLINs (one per year)
        clins = [{"clin": f"000{i+1}", "title": rfp["title"], "type": rfp["contract_type"],
                  "period": y["year"], "value": y["total"]} for i, y in enumerate(by_year)]

        # price-to-win vs a synthetic government estimate (IGCE)
        igce = round(total * (0.92 + 0.20 * _h01(rfp["notice_id"])), 2)
        gap = round((total - igce) / igce, 3)
        price_competitiveness = round(max(0.0, min(1.0, 1 - gap)), 3)

        model = {
            "notice_id": rfp["notice_id"], "contract_type": rfp["contract_type"],
            "labor_boe": labor, "direct_labor": round(direct_labor, 2),
            "indirects": {"overhead_pct": OVERHEAD, "ga_pct": GA, "overhead": round(overhead, 2), "ga": round(ga, 2)},
            "odc_annual": odc_annual, "odc_source": odc_source, "fee_pct": FEE, "fee": round(fee, 2),
            "escalation_pct": ESC, "by_year": by_year, "clins": clins,
            "total_evaluated_price": total,
            "ptw": {"igce": igce, "gap": gap, "price_competitiveness": price_competitiveness},
            "assumptions": [f"{OPTION_YEARS} option years at {int(ESC*100)}% escalation",
                            f"overhead {int(OVERHEAD*100)}%, G&A {int(GA*100)}%, fee {int(FEE*100)}%",
                            f"cloud ODC estimated for domain '{domain}'"],
            "gaps": gaps,
        }
        if write_xlsx:
            try:
                model["workbook_path"] = self._write_xlsx(model, rfp, out_dir)
            except Exception as e:           # never let workbook I/O break the pipeline
                model["workbook_error"] = str(e)
        return model

    def _write_xlsx(self, m, rfp, out_dir):
        from openpyxl import Workbook
        from openpyxl.styles import Font
        out_dir = Path(out_dir) if out_dir else PRICE_DIR
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / f"{rfp['notice_id']}_price_volume.xlsx"

        wb = Workbook()
        cb = wb.active
        cb.title = "Cost Buildup"
        bold = Font(bold=True)
        cb.append(["Category", "Hours", "Rate", "Extended (Base Yr)"])
        for c in cb[1]:
            c.font = bold
        r0 = 2
        for ln in m["labor_boe"]:
            cb.append([ln["category"], ln["hours"], ln["rate"], f"=B{cb.max_row+1}*C{cb.max_row+1}"])
        r1 = cb.max_row
        cb.append(["Direct Labor Subtotal", "", "", f"=SUM(D{r0}:D{r1})"]); rd = cb.max_row
        cb.append([f"Overhead ({int(OVERHEAD*100)}%)", "", "", f"=D{rd}*{OVERHEAD}"]); roh = cb.max_row
        cb.append(["Cloud ODC (annual)", "", "", m["odc_annual"]]); rodc = cb.max_row
        cb.append(["Subtotal", "", "", f"=D{rd}+D{roh}+D{rodc}"]); rsub = cb.max_row
        cb.append([f"G&A ({int(GA*100)}%)", "", "", f"=D{rsub}*{GA}"]); rga = cb.max_row
        cb.append(["Cost", "", "", f"=D{rsub}+D{rga}"]); rcost = cb.max_row
        cb.append([f"Fee ({int(FEE*100)}%)", "", "", f"=D{rcost}*{FEE}"]); rfee = cb.max_row
        cb.append(["Base Year Total", "", "", f"=D{rcost}+D{rfee}"]); rbase = cb.max_row
        for row in (rd, rsub, rcost, rbase):
            cb[f"A{row}"].font = bold

        yr = wb.create_sheet("By Year")
        yr.append(["Year", "Value"])
        yr["A1"].font = bold; yr["B1"].font = bold
        yr.append(["Base", f"='Cost Buildup'!D{rbase}"])
        for n in range(1, OPTION_YEARS + 1):
            yr.append([f"Option {n}", f"=B2*(1+{ESC})^{n}"])
        yr.append(["Total Evaluated Price", f"=SUM(B2:B{2+OPTION_YEARS})"])
        yr[f"A{yr.max_row}"].font = bold

        cl = wb.create_sheet("CLIN Summary")
        cl.append(["CLIN", "Title", "Type", "Period", "Value"])
        for c in cl[1]:
            c.font = bold
        for i, c in enumerate(m["clins"]):
            cl.append([c["clin"], c["title"], c["type"], c["period"], f"='By Year'!B{2+i}"])

        asmp = wb.create_sheet("Assumptions & PTW")
        asmp.append(["Assumptions"]); asmp["A1"].font = bold
        for a in m["assumptions"]:
            asmp.append([a])
        asmp.append([])
        asmp.append(["Price-to-Win"]); asmp[f"A{asmp.max_row}"].font = bold
        asmp.append(["Government estimate (IGCE)", m["ptw"]["igce"]])
        asmp.append(["Our total evaluated price", m["total_evaluated_price"]])
        asmp.append(["Gap vs IGCE", m["ptw"]["gap"]])
        asmp.append(["Price competitiveness (0-1)", m["ptw"]["price_competitiveness"]])

        wb.save(path)
        return str(path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--notice", default=None)
    args = ap.parse_args()
    rfps = {r["notice_id"]: r for r in json.loads((FIX / "rfps.json").read_text())}
    notice = args.notice or list(rfps)[0]
    m = PricingAgent().build(rfps[notice])
    print(f"[pricing] {notice}  contract={m['contract_type']}")
    print(f"  direct labor: ${m['direct_labor']:,.0f}  | ODC/yr: ${m['odc_annual']:,}  | fee: ${m['fee']:,.0f}")
    print(f"  by year: " + ", ".join(f"{y['year']}=${y['total']:,.0f}" for y in m["by_year"]))
    print(f"  TOTAL EVALUATED PRICE: ${m['total_evaluated_price']:,.0f}")
    print(f"  PTW: IGCE=${m['ptw']['igce']:,.0f}  gap={m['ptw']['gap']:+.1%}  "
          f"price_competitiveness={m['ptw']['price_competitiveness']}")
    print(f"  gaps: {m['gaps'] or 'none'}")
    print(f"  workbook: {m.get('workbook_path', m.get('workbook_error'))}")


if __name__ == "__main__":
    main()
