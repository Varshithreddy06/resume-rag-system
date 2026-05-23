import re
from pathlib import Path

import pdfplumber
import docx


SECTION_HEADERS: dict[str, list[str]] = {
    "contact": ["contact", "personal information", "personal info"],
    "summary": ["summary", "objective", "profile", "about me", "professional summary"],
    "experience": [
        "experience", "work experience", "employment history",
        "work history", "professional experience", "career history",
    ],
    "education": ["education", "academic background", "qualifications", "academic history"],
    "skills": [
        "skills", "technical skills", "core competencies",
        "competencies", "technologies", "technical expertise",
    ],
    "projects": ["projects", "personal projects", "side projects", "portfolio", "key projects"],
    "certifications": ["certifications", "certificates", "licenses", "credentials"],
    "awards": ["awards", "honors", "recognition", "achievements"],
}


def _is_section_header(line: str) -> str | None:
    stripped = line.strip()
    if not stripped or len(stripped) > 60:
        return None
    lower = stripped.lower()
    for section, keywords in SECTION_HEADERS.items():
        if any(lower == kw or lower.startswith(kw) for kw in keywords):
            return section
    return None


def _parse_pdf(file_path: str) -> str:
    parts = []
    with pdfplumber.open(file_path) as pdf:
        for page in pdf.pages:
            text = page.extract_text()
            if text:
                parts.append(text)
    return "\n".join(parts)


def _parse_docx(file_path: str) -> str:
    doc = docx.Document(file_path)
    return "\n".join(p.text for p in doc.paragraphs)


def _parse_txt(file_path: str) -> str:
    return Path(file_path).read_text(encoding="utf-8")


def _extract_sections(text: str) -> dict[str, str]:
    sections: dict[str, str] = {"full_text": text}
    lines = text.splitlines()

    current_section = "header"
    buffer: list[str] = []

    for line in lines:
        matched = _is_section_header(line)
        if matched:
            if buffer:
                sections[current_section] = "\n".join(buffer).strip()
            current_section = matched
            buffer = []
        else:
            buffer.append(line)

    if buffer:
        sections[current_section] = "\n".join(buffer).strip()

    return sections


def parse_resume(file_path: str) -> dict[str, str]:
    ext = Path(file_path).suffix.lower()
    if ext == ".pdf":
        text = _parse_pdf(file_path)
    elif ext == ".docx":
        text = _parse_docx(file_path)
    else:
        text = _parse_txt(file_path)

    sections = _extract_sections(text)
    return sections
