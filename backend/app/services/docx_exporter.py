import io
from docx import Document
from docx.shared import Pt, RGBColor, Inches
from docx.enum.text import WD_ALIGN_PARAGRAPH


def _heading(doc: Document, text: str, level: int = 1) -> None:
    para = doc.add_heading(text, level=level)
    para.alignment = WD_ALIGN_PARAGRAPH.LEFT
    run = para.runs[0] if para.runs else para.add_run(text)
    run.font.color.rgb = RGBColor(0x1F, 0x2D, 0x3D)


def _bullet(doc: Document, text: str) -> None:
    doc.add_paragraph(text, style="List Bullet")


def export_resume_to_docx(sections: dict[str, str], tailored_bullets: dict[str, list[str]] | None = None) -> bytes:
    doc = Document()

    # Page margins
    for section in doc.sections:
        section.top_margin = Inches(0.75)
        section.bottom_margin = Inches(0.75)
        section.left_margin = Inches(0.9)
        section.right_margin = Inches(0.9)

    SECTION_ORDER = [
        "header", "contact", "summary",
        "experience", "education", "skills",
        "projects", "certifications", "awards",
    ]

    written = set()

    for key in SECTION_ORDER:
        content = sections.get(key, "").strip()
        bullets = (tailored_bullets or {}).get(key, [])

        if not content and not bullets:
            continue

        label = key.replace("_", " ").title()
        if key not in ("header", "contact"):
            _heading(doc, label, level=1)

        if key in ("header", "contact"):
            for line in content.splitlines():
                if line.strip():
                    p = doc.add_paragraph(line.strip())
                    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        elif bullets:
            if content:
                doc.add_paragraph(content)
            doc.add_paragraph("Tailored highlights:", style="Intense Quote")
            for b in bullets:
                _bullet(doc, b)
        else:
            for line in content.splitlines():
                if line.strip():
                    _bullet(doc, line.strip())

        written.add(key)

    # Append any remaining sections not in the ordered list
    for key, content in sections.items():
        if key in written or key == "full_text" or not content.strip():
            continue
        label = key.replace("_", " ").title()
        _heading(doc, label, level=1)
        for line in content.splitlines():
            if line.strip():
                _bullet(doc, line.strip())

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
