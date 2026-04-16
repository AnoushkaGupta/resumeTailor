"""
Resume PDF parsing utilities.

Extracts raw text from a PDF resume and attempts to split it into
logical sections (Contact, Summary, Experience, Education, Skills,
Projects, etc.) using common heading heuristics.
"""

import re
from typing import Dict, List, Optional

import pdfplumber


# Common section headings on English-language resumes.
# Order matters only for logging; detection is case-insensitive.
SECTION_HEADINGS = [
    "contact",
    "summary",
    "objective",
    "profile",
    "about",
    "experience",
    "work experience",
    "professional experience",
    "employment",
    "education",
    "skills",
    "technical skills",
    "core competencies",
    "projects",
    "personal projects",
    "certifications",
    "awards",
    "honors",
    "publications",
    "languages",
    "interests",
    "volunteer",
    "leadership",
    "activities",
]


def extract_text(pdf_path: str) -> str:
    """Return all text from a PDF joined with newlines."""
    pages = []
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            text = page.extract_text() or ""
            pages.append(text)
    return "\n".join(pages)


def _looks_like_heading(line: str) -> Optional[str]:
    """
    Return the canonical heading name if `line` looks like a resume
    section heading; else None.
    """
    if not line:
        return None
    stripped = line.strip()
    # Headings are usually short and title-case or ALL CAPS.
    if len(stripped) > 40:
        return None
    # Strip trailing punctuation/underscores/dashes.
    clean = re.sub(r"[^A-Za-z &/]", "", stripped).strip().lower()
    if not clean:
        return None
    for heading in SECTION_HEADINGS:
        if clean == heading:
            return heading
    return None


def split_sections(text: str) -> Dict[str, List[str]]:
    """
    Split a resume's raw text into sections keyed by canonical
    heading. Lines before any detected heading land in the
    `_header` section (typically name + contact info).
    """
    sections: Dict[str, List[str]] = {"_header": []}
    current = "_header"
    for raw_line in text.splitlines():
        line = raw_line.rstrip()
        heading = _looks_like_heading(line)
        if heading is not None:
            current = heading
            sections.setdefault(current, [])
            continue
        if line.strip():
            sections.setdefault(current, []).append(line)
    return sections


def extract_contact(header_lines: List[str]) -> Dict[str, str]:
    """Pull name, email, phone, and links out of the resume header."""
    contact: Dict[str, str] = {"name": "", "email": "", "phone": "", "links": ""}
    if not header_lines:
        return contact

    # First non-empty line is usually the name.
    for line in header_lines:
        if line.strip():
            contact["name"] = line.strip()
            break

    full_text = " ".join(header_lines)

    email_match = re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", full_text)
    if email_match:
        contact["email"] = email_match.group(0)

    phone_match = re.search(
        r"(\+?\d{1,2}[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}",
        full_text,
    )
    if phone_match:
        contact["phone"] = phone_match.group(0).strip()

    links = re.findall(
        r"(https?://\S+|linkedin\.com/\S+|github\.com/\S+|[\w-]+\.(?:com|dev|io|me)/\S*)",
        full_text,
        flags=re.IGNORECASE,
    )
    if links:
        contact["links"] = " | ".join(dict.fromkeys(links))  # de-dupe, preserve order

    return contact
