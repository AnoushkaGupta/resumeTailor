# Resume Tailor

A simple full-stack web app that takes a **PDF resume** and a **job description**, tailors the resume to the JD using rule-based keyword matching, scores the match with Claude, and returns a polished PDF named `gupta_anoushka_resume_<company>.pdf`.

## Architecture

- **Backend:** Python + Flask
- **PDF in:** `pdfplumber` extracts text; a heuristic splits it into sections (Summary, Experience, Skills, etc.).
- **Tailoring:** deterministic keyword-overlap scoring — Skills are re-ordered, experience bullets are re-ranked so JD-relevant accomplishments surface first, and a tailored summary is generated.
- **Match score:** calls the Anthropic API (`claude-sonnet-4-6`) for a structured 0–100 assessment with subscores, strengths, and gaps. Falls back to keyword-overlap if no API key is set.
- **PDF out:** `reportlab` renders a clean, single-column resume.
- **Frontend:** vanilla HTML + JS (no build step).

## Setup

```bash
cd resume-tailor
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### API key (optional but recommended)

For LLM-based match scoring, export your Anthropic API key before running the app:

```bash
export ANTHROPIC_API_KEY="sk-ant-..."
```

Or drop it into a `.env` file in the project root:

```
ANTHROPIC_API_KEY=sk-ant-...
```

Without a key the app still works — it uses keyword-overlap scoring and marks the report as "Keyword fallback".

## Run

```bash
python3 app.py
```

Then open http://127.0.0.1:5000 in your browser.

## Use

1. Upload your resume (PDF only).
2. Enter the company name (this becomes the filename suffix).
3. Optionally override the name shown on the tailored PDF.
4. Paste the full job description.
5. Click **Tailor my resume**.

You'll see a match dial, subscores, strengths/gaps, top JD keywords, and a download link for the tailored PDF (`gupta_anoushka_resume_<company>.pdf`).

## Project layout

```
resume-tailor/
├── app.py                  # Flask routes
├── requirements.txt
├── templates/
│   └── index.html          # UI
├── utils/
│   ├── pdf_parser.py       # PDF -> text -> sections
│   ├── tailor.py           # Rule-based keyword tailoring
│   ├── scorer.py           # Anthropic-API match scoring (+ fallback)
│   └── pdf_builder.py      # Tailored PDF rendering via ReportLab
├── uploads/                # Raw uploaded resumes (ignored)
└── generated/              # Tailored PDFs (ignored)
```

## Notes / caveats

- **Rule-based tailoring is conservative.** It only reorders and re-emphasizes; it never rewrites bullets, fabricates experience, or adds skills you don't have. If you want more aggressive rewriting, swap `utils/tailor.py`'s logic for an LLM call.
- **PDF parsing is heuristic.** Unusual layouts (two columns, fancy sidebars, scanned images) may not split into sections correctly. In that case, the raw text still reaches the scorer, but the rendered PDF may look different from the original.
- **No OCR.** Scanned-image PDFs will fail with "No text found".
- **Filename assumption.** The filename prefix `gupta_anoushka_` is hard-coded as requested. Adjust `app.py` (look for `output_filename`) if you want it parameterized.
