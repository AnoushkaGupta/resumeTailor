"""
Clean, single-column PDF resume builder using ReportLab.

Takes a dict of tailored sections (keyed by canonical section name)
and a contact dict, and writes a polished PDF to disk.
"""

from __future__ import annotations

import re
from typing import Dict, List

from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    HRFlowable,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
)


# Canonical section name -> display heading shown in the PDF.
SECTION_DISPLAY_NAMES = {
    "summary": "SUMMARY",
    "objective": "OBJECTIVE",
    "profile": "PROFILE",
    "about": "ABOUT",
    "experience": "EXPERIENCE",
    "work experience": "EXPERIENCE",
    "professional experience": "EXPERIENCE",
    "employment": "EXPERIENCE",
    "education": "EDUCATION",
    "skills": "SKILLS",
    "technical skills": "SKILLS",
    "core competencies": "CORE COMPETENCIES",
    "projects": "PROJECTS",
    "personal projects": "PROJECTS",
    "certifications": "CERTIFICATIONS",
    "awards": "AWARDS",
    "honors": "HONORS",
    "publications": "PUBLICATIONS",
    "languages": "LANGUAGES",
    "interests": "INTERESTS",
    "volunteer": "VOLUNTEER",
    "leadership": "LEADERSHIP",
    "activities": "ACTIVITIES",
}

# Order in which to render sections (sections not in this list are
# appended after in the order they appear in the input).
PREFERRED_ORDER = [
    "summary", "objective", "profile", "about",
    "skills", "technical skills", "core competencies",
    "experience", "work experience", "professional experience", "employment",
    "projects", "personal projects",
    "education",
    "certifications", "awards", "honors",
    "publications", "languages",
    "leadership", "activities", "volunteer", "interests",
]


def _build_styles() -> Dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    styles = {
        "name": ParagraphStyle(
            "Name",
            parent=base["Heading1"],
            fontName="Helvetica-Bold",
            fontSize=18,
            leading=22,
            spaceAfter=2,
            alignment=TA_LEFT,
        ),
        "contact": ParagraphStyle(
            "Contact",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=9.5,
            leading=12,
            spaceAfter=2,
            textColor="#555555",
        ),
        "heading": ParagraphStyle(
            "SectionHeading",
            parent=base["Heading2"],
            fontName="Helvetica-Bold",
            fontSize=11,
            leading=13,
            spaceBefore=10,
            spaceAfter=2,
            textColor="#1f2937",
        ),
        "body": ParagraphStyle(
            "Body",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=10,
            leading=13,
            spaceAfter=2,
        ),
        "bullet": ParagraphStyle(
            "Bullet",
            parent=base["Normal"],
            fontName="Helvetica",
            fontSize=10,
            leading=13,
            leftIndent=14,
            bulletIndent=2,
            spaceAfter=1,
        ),
        "role": ParagraphStyle(
            "Role",
            parent=base["Normal"],
            fontName="Helvetica-Bold",
            fontSize=10.5,
            leading=13,
            spaceBefore=4,
            spaceAfter=1,
        ),
    }
    return styles


def _escape(text: str) -> str:
    """ReportLab Paragraph treats text as mini-HTML; escape angle brackets and ampersands."""
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


BULLET_PREFIX_RE = re.compile(r"^[-*•·▪●◦➤»]\s+")


def _is_bullet(line: str) -> bool:
    return bool(BULLET_PREFIX_RE.match(line.lstrip()))


def _strip_bullet(line: str) -> str:
    return BULLET_PREFIX_RE.sub("", line.lstrip())


def _ordered_section_keys(sections: Dict[str, List[str]]) -> List[str]:
    """Sections to render, in preferred order, skipping empty ones and _header."""
    ordered: List[str] = []
    seen = set()
    for key in PREFERRED_ORDER:
        if key in sections and sections[key] and key not in seen:
            ordered.append(key)
            seen.add(key)
    # Tack on anything else we didn't list explicitly.
    for key, lines in sections.items():
        if key == "_header" or key in seen:
            continue
        if lines:
            ordered.append(key)
            seen.add(key)
    return ordered


def build_pdf(
    output_path: str,
    contact: Dict[str, str],
    sections: Dict[str, List[str]],
) -> str:
    """Render the resume PDF and return the output path."""
    styles = _build_styles()

    doc = SimpleDocTemplate(
        output_path,
        pagesize=LETTER,
        leftMargin=0.75 * inch,
        rightMargin=0.75 * inch,
        topMargin=0.6 * inch,
        bottomMargin=0.6 * inch,
        title=f"Resume - {contact.get('name', '')}",
    )

    story: List = []

    # --- Header: name + contact line ---
    if contact.get("name"):
        story.append(Paragraph(_escape(contact["name"]), styles["name"]))

    contact_bits = [
        contact.get("email", ""),
        contact.get("phone", ""),
        contact.get("links", ""),
    ]
    contact_line = "  •  ".join(bit for bit in contact_bits if bit)
    if contact_line:
        story.append(Paragraph(_escape(contact_line), styles["contact"]))

    story.append(Spacer(1, 4))
    story.append(HRFlowable(width="100%", thickness=0.6, color="#d1d5db"))

    # --- Sections ---
    for key in _ordered_section_keys(sections):
        display = SECTION_DISPLAY_NAMES.get(key, key.upper())
        story.append(Paragraph(display, styles["heading"]))
        story.append(HRFlowable(width="100%", thickness=0.4, color="#e5e7eb", spaceAfter=3))

        lines = sections[key]
        for line in lines:
            if not line.strip():
                continue
            if _is_bullet(line):
                story.append(
                    Paragraph(_escape(_strip_bullet(line)), styles["bullet"], bulletText="•")
                )
            else:
                # Heuristic: lines that look like role/company headers get bolded.
                looks_like_role = bool(
                    re.search(r"\b(20\d{2}|19\d{2}|present|current)\b", line, re.IGNORECASE)
                ) or "|" in line or " – " in line or " - " in line
                style = styles["role"] if looks_like_role else styles["body"]
                story.append(Paragraph(_escape(line), style))

    doc.build(story)
    return output_path
