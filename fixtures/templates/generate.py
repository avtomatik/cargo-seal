"""Development-only: regenerate synthetic template with python-docx installed."""

from pathlib import Path

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


def field(p, name):
    element = OxmlElement("w:fldSimple")
    element.set(qn("w:instr"), f" MERGEFIELD {name} ")
    run = OxmlElement("w:r")
    text = OxmlElement("w:t")
    text.text = f"«{name}»"
    run.append(text)
    element.append(run)
    p._p.append(element)


def main():
    doc = Document()
    sec = doc.sections[0]
    sec.top_margin = sec.bottom_margin = Inches(0.8)
    sec.left_margin = sec.right_margin = Inches(0.8)
    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(11)
    doc.add_heading("Marine cargo request", 0)
    p = doc.add_paragraph()
    field(p, "draft_status")
    for label, key in [
        ("Request reference", "request_id"),
        ("Vessel", "vessel"),
        ("IMO", "imo"),
        ("Loading port", "loadport"),
        ("Discharge port", "disport"),
        ("Declared currency", "ccy"),
        ("Declared insured amount", "sum_insured"),
        ("BL total at 100% (USD)", "total_value_usd_100"),
    ]:
        p = doc.add_paragraph()
        p.add_run(label + ": ").bold = True
        field(p, key)
    doc.add_heading("Bills of lading", level=1)
    t = doc.add_table(rows=2, cols=4)
    t.style = "Light Shading Accent 1"
    for i, (label, key) in enumerate(
        [
            ("Number", "bl_number"),
            ("Date", "bl_date"),
            ("Weight (MT)", "bl_weight_mt"),
            ("Value (USD, 100%)", "bl_value_usd_100"),
        ]
    ):
        t.cell(0, i).text = label
        field(t.cell(1, i).paragraphs[0], key)
    doc.add_paragraph(
        "Source observations only. No underwriting decision, policy attachment or coverage is implied."
    )
    sec.footer.paragraphs[0].add_run(
        "Cargo Seal | Synthetic demonstration template"
    ).font.color.rgb = RGBColor.from_string("64748B")
    doc.save(Path(__file__).with_name("request-draft.docx"))


if __name__ == "__main__":
    main()
