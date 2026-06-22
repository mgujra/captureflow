#!/usr/bin/env python3
"""
Export an approved draft to a formatted Word proposal (.docx).

This is the POST-REVIEW rendering step: JSON is the canonical agent format; this turns an
approved draft into a customer-facing document organized by the RFP's Section L volumes.
Internal grounding citations ([ch_...]) are stripped from the prose (they are traceability
metadata, not proposal content); a compliance matrix is included as the traceability artifact.

  python3 agents/export_docx.py --notice EFSC-RFP-001
"""
from __future__ import annotations
import sys, json, re, argparse
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "data" / "fixtures"
DRAFTS = ROOT / "data" / "drafts"
EXPORTS = ROOT / "data" / "exports"
sys.path.insert(0, str(ROOT / "agents"))
sys.path.insert(0, str(ROOT / "data_gen"))
from pricing import PricingAgent
from generate_corpus import COMPANY

CITE = re.compile(r"\s*\[(?:ch|pp|bp|mt)_[0-9a-f]+\]")

SECTION_TITLES = {
    "exec_summary": "Executive Summary",
    "technical_approach": "Technical Approach",
    "management_approach": "Management Approach",
    "staffing": "Staffing and Key Personnel",
    "past_performance": "Past Performance",
}
# RFP Section L volume -> proposal sections it contains
VOLUMES = [
    ("Volume I - Technical", ["exec_summary", "technical_approach"]),
    ("Volume II - Management", ["management_approach", "staffing", "past_performance"]),
    ("Volume III - Price", []),  # price table rendered specially
]


def clean(text):
    return CITE.sub("", text).strip()


def _page_number_footer(section):
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement
    p = section.footer.paragraphs[0]
    p.text = ""
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run("Page ")
    fld1 = OxmlElement('w:fldChar'); fld1.set(qn('w:fldCharType'), 'begin')
    instr = OxmlElement('w:instrText'); instr.set(qn('xml:space'), 'preserve'); instr.text = 'PAGE'
    fld2 = OxmlElement('w:fldChar'); fld2.set(qn('w:fldCharType'), 'end')
    r = run._r
    r.append(fld1); r.append(instr); r.append(fld2)


def build(notice, draft, rfp, price_model, out_dir=None):
    from docx import Document
    from docx.shared import Inches, Pt, RGBColor
    from docx.enum.text import WD_ALIGN_PARAGRAPH

    doc = Document()
    # US Letter, 1" margins (per docx formatting guidance)
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Inches(8.5), Inches(11)
    sec.top_margin = sec.bottom_margin = sec.left_margin = sec.right_margin = Inches(1)
    sec.header.paragraphs[0].text = f"{COMPANY['name']}  |  Solicitation {rfp['notice_id']}"
    _page_number_footer(sec)

    # base font
    doc.styles["Normal"].font.name = "Calibri"
    doc.styles["Normal"].font.size = Pt(11)

    # ---- title block ----
    t = doc.add_paragraph(); t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = t.add_run(rfp["title"]); run.bold = True; run.font.size = Pt(22)
    sub = doc.add_paragraph(); sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sub.add_run(f"Proposal in response to {rfp['agency']} ({rfp['agency_abbr']})").italic = True
    meta = doc.add_paragraph(); meta.alignment = WD_ALIGN_PARAGRAPH.CENTER
    meta.add_run(f"Solicitation {rfp['notice_id']}  •  NAICS {rfp['naics']}  •  "
                 f"{rfp['contract_type']}  •  Submitted {date.today().isoformat()}")
    doc.add_paragraph(f"Submitted by: {COMPANY['name']}").alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.add_page_break()

    # ---- compliance matrix (traceability) ----
    doc.add_heading("Compliance Matrix", level=1)
    doc.add_paragraph("Mapping of solicitation requirements to this proposal’s response.")
    reqs = rfp["requirements"]
    addressed = set(draft["compliance"]["requirements_addressed"])
    tbl = doc.add_table(rows=1, cols=3); tbl.style = "Light Grid Accent 1"
    h = tbl.rows[0].cells
    h[0].text, h[1].text, h[2].text = "Req ID", "Requirement", "Addressed"
    for r in reqs:
        row = tbl.add_row().cells
        row[0].text = r["id"]
        row[1].text = clean(r["text"])
        row[2].text = "Yes" if r["id"] in addressed else "No"
    doc.add_page_break()

    # ---- Volumes I & II (narrative) ----
    for vol_title, keys in VOLUMES:
        doc.add_heading(vol_title, level=1)
        if vol_title.startswith("Volume III"):
            _price_section(doc, price_model)
        else:
            for k in keys:
                if k in draft["sections"]:
                    doc.add_heading(SECTION_TITLES.get(k, k.title()), level=2)
                    for para in clean(draft["sections"][k]).split("\n"):
                        if para.strip():
                            doc.add_paragraph(para.strip())
        doc.add_page_break()

    out_dir = Path(out_dir) if out_dir else EXPORTS
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{notice}_proposal.docx"
    doc.save(path)
    return str(path)


def _price_section(doc, m):
    from docx.shared import Pt
    doc.add_paragraph("Summary of the proposed price. The detailed cost volume is provided "
                      "as the accompanying Excel workbook.")
    tbl = doc.add_table(rows=1, cols=2); tbl.style = "Light Grid Accent 1"
    tbl.rows[0].cells[0].text = "Element"
    tbl.rows[0].cells[1].text = "Value"
    rows = [("Contract type", m["contract_type"])]
    for y in m["by_year"]:
        rows.append((y["year"] + " year", f"${y['total']:,.0f}"))
    rows += [("Total evaluated price", f"${m['total_evaluated_price']:,.0f}"),
             ("Government estimate (IGCE)", f"${m['ptw']['igce']:,.0f}"),
             ("Price competitiveness (0-1)", str(m["ptw"]["price_competitiveness"]))]
    for label, val in rows:
        c = tbl.add_row().cells
        c[0].text = label; c[1].text = val


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--notice", default=None)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    rfps = {r["notice_id"]: r for r in json.loads((FIX / "rfps.json").read_text())}
    notice = args.notice or next(iter(json.loads((FIX / "split.json").read_text())["held_out"]))
    dpath = DRAFTS / f"{notice}.json"
    if not dpath.exists():
        raise SystemExit(f"draft not found: {dpath}  (run: python3 agents/writer.py --notice {notice})")
    draft = json.loads(dpath.read_text())
    rfp = rfps[notice]
    price_model = PricingAgent().build(rfp, write_xlsx=False)

    path = build(notice, draft, rfp, price_model, out_dir=args.out)
    print(f"[export_docx] {notice} -> {path}")
    print(f"  volumes: {[v[0] for v in VOLUMES]}")
    print(f"  total evaluated price: ${price_model['total_evaluated_price']:,.0f}")


if __name__ == "__main__":
    main()
