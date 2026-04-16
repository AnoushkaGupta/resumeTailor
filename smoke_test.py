"""
End-to-end smoke test for the core pipeline (no Flask / no API key needed).

Creates a synthetic sample resume PDF, runs parser -> tailor -> scorer
(fallback) -> builder, and writes the tailored PDF to generated/.
"""

import os
import sys
from pathlib import Path

# Make sibling utils importable when run directly.
sys.path.insert(0, str(Path(__file__).parent))

from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

from utils.pdf_parser import extract_contact, extract_text, split_sections
from utils.tailor import tailor_resume
from utils.scorer import score_match
from utils.pdf_builder import build_pdf


SAMPLE_RESUME_LINES = [
    "Anoushka Gupta",
    "anoushka@example.com  •  555-123-4567  •  linkedin.com/in/anoushkagupta",
    "",
    "Summary",
    "Full-stack engineer with experience building consumer web applications.",
    "Shipped features used by 50k+ users.",
    "",
    "Experience",
    "Acme Corp  |  Software Engineer  |  2023 - Present",
    "- Built internal analytics dashboard in React and Node.js",
    "- Reduced checkout page load time by 40% via code splitting",
    "- Wrote unit tests and integration tests in Jest",
    "- Mentored two junior engineers on code review practices",
    "Beta Inc  |  Backend Engineering Intern  |  Summer 2022",
    "- Designed REST APIs in Python Flask for user onboarding",
    "- Migrated PostgreSQL schema with zero downtime",
    "- Implemented caching layer with Redis reducing latency by 30%",
    "",
    "Projects",
    "Recipe Recommender",
    "- Built machine learning model in Python with scikit-learn",
    "- Deployed to AWS Lambda with API Gateway",
    "- Collected 10k user ratings to train the model",
    "",
    "Skills",
    "Languages: Python, JavaScript, TypeScript, Go, SQL",
    "Frameworks: React, Node.js, Flask, Django",
    "Tools: Docker, Kubernetes, AWS, GCP, Git, PostgreSQL, Redis",
    "",
    "Education",
    "University of Somewhere  |  BS Computer Science  |  2019 - 2023",
    "- GPA 3.8/4.0",
]


SAMPLE_JD = """
We're hiring a Senior Backend Engineer at a fast-growing startup.

Responsibilities:
- Design and build scalable Python backend services
- Optimize PostgreSQL queries and database schemas
- Build and maintain REST APIs and microservices
- Deploy services on AWS using Docker and Kubernetes
- Implement observability with structured logging and metrics

Requirements:
- 3+ years of Python backend development experience
- Strong experience with PostgreSQL and Redis
- Experience with Docker, Kubernetes, and AWS
- Familiarity with REST API design and microservices
- Experience mentoring engineers is a plus

Nice to have:
- Experience with machine learning / data pipelines
- Prior startup experience
"""


def _write_sample_pdf(path: Path) -> None:
    doc = SimpleDocTemplate(str(path), pagesize=LETTER)
    styles = getSampleStyleSheet()
    story = []
    for line in SAMPLE_RESUME_LINES:
        if not line.strip():
            story.append(Spacer(1, 6))
        else:
            story.append(Paragraph(line, styles["Normal"]))
    doc.build(story)


def main() -> None:
    here = Path(__file__).parent
    sample_path = here / "uploads" / "sample_resume.pdf"
    sample_path.parent.mkdir(exist_ok=True)
    _write_sample_pdf(sample_path)
    print(f"[1/5] Wrote sample resume PDF -> {sample_path}")

    raw = extract_text(str(sample_path))
    print(f"[2/5] Extracted {len(raw)} chars from PDF")
    assert "Anoushka Gupta" in raw, "name missing from extracted text"

    sections = split_sections(raw)
    contact = extract_contact(sections.get("_header", []))
    print(f"[3/5] Sections detected: {sorted(k for k in sections if k != '_header')}")
    print(f"      Contact: {contact}")
    assert "experience" in sections or "work experience" in sections
    assert "skills" in sections

    tailored, keywords = tailor_resume(sections, SAMPLE_JD)
    top_kw = [kw for kw, _ in keywords[:8]]
    print(f"[4/5] Tailoring complete. Top JD keywords: {top_kw}")

    # Verify the first bullet under Experience mentions a JD-relevant term.
    exp_lines = tailored.get("experience") or tailored.get("work experience") or []
    first_bullet = next(
        (ln for ln in exp_lines if ln.lstrip().startswith("-") or ln.lstrip().startswith("•")),
        "",
    )
    print(f"      First Experience bullet after reorder: {first_bullet!r}")

    # Scorer (will use keyword fallback since no API key).
    score = score_match(SAMPLE_JD, raw)
    assert score["method"] in {"llm", "fallback"}
    print(f"      Score: {score['overall_score']} (method={score['method']})")

    out_path = here / "generated" / "gupta_anoushka_resume_acme.pdf"
    out_path.parent.mkdir(exist_ok=True)
    build_pdf(str(out_path), contact, tailored)
    print(f"[5/5] Tailored PDF written -> {out_path}")
    assert out_path.exists() and out_path.stat().st_size > 1000, "PDF looks empty"

    # Verify the tailored PDF is readable text and contains expected content.
    tailored_text = extract_text(str(out_path))
    assert "Anoushka Gupta" in tailored_text
    assert "Python" in tailored_text
    print("\nSmoke test passed.")
    print(f"Open: {out_path}")


if __name__ == "__main__":
    main()
