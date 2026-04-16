"""
Flask entry point for the Resume Tailor app.

Endpoints:
  GET  /               -> serves the upload form (templates/index.html)
  POST /tailor         -> accepts multipart form (resume PDF, jd, company,
                          full_name) and returns JSON with match score,
                          reasoning, and a download URL for the tailored PDF.
  GET  /download/<id>  -> streams the generated PDF with the conventional
                          gupta_anoushka_resume_<company>.pdf filename.
"""

from __future__ import annotations

import os
import re
import uuid
from pathlib import Path

from flask import (
    Flask,
    abort,
    jsonify,
    render_template,
    request,
    send_file,
)

from utils.pdf_parser import extract_contact, extract_text, split_sections
from utils.pdf_builder import build_pdf
from utils.scorer import score_match
from utils.tailor import tailor_resume

# dotenv is optional — the app also works with env vars exported manually.
try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

BASE_DIR = Path(__file__).parent.resolve()
UPLOAD_DIR = BASE_DIR / "uploads"
GENERATED_DIR = BASE_DIR / "generated"
UPLOAD_DIR.mkdir(exist_ok=True)
GENERATED_DIR.mkdir(exist_ok=True)

MAX_UPLOAD_MB = 10

app = Flask(__name__, static_folder="static", template_folder="templates")
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_MB * 1024 * 1024


def _slug(value: str) -> str:
    """Filesystem-safe slug for company names."""
    value = value.strip().lower()
    value = re.sub(r"[^a-z0-9]+", "_", value)
    value = re.sub(r"_+", "_", value).strip("_")
    return value or "company"


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/tailor", methods=["POST"])
def tailor():
    resume_file = request.files.get("resume")
    jd_text = (request.form.get("job_description") or "").strip()
    company = (request.form.get("company") or "").strip()
    full_name_override = (request.form.get("full_name") or "").strip()

    if not resume_file or not resume_file.filename:
        return jsonify({"error": "Please upload a resume PDF."}), 400
    if not resume_file.filename.lower().endswith(".pdf"):
        return jsonify({"error": "Resume must be a .pdf file."}), 400
    if not jd_text:
        return jsonify({"error": "Please paste a job description."}), 400
    if not company:
        return jsonify({"error": "Please enter a company name."}), 400

    job_id = uuid.uuid4().hex[:12]
    upload_path = UPLOAD_DIR / f"{job_id}.pdf"
    resume_file.save(upload_path)

    try:
        raw_text = extract_text(str(upload_path))
    except Exception as exc:  # noqa: BLE001
        return jsonify({"error": f"Could not read PDF: {exc}"}), 400

    if not raw_text.strip():
        return jsonify({"error": "No text found in the PDF. Is it a scanned image?"}), 400

    sections = split_sections(raw_text)
    contact = extract_contact(sections.get("_header", []))
    if full_name_override:
        contact["name"] = full_name_override

    tailored_sections, jd_keywords = tailor_resume(sections, jd_text)
    score = score_match(jd_text, raw_text)

    company_slug = _slug(company)
    output_filename = f"gupta_anoushka_resume_{company_slug}.pdf"
    output_path = GENERATED_DIR / f"{job_id}__{output_filename}"

    try:
        build_pdf(str(output_path), contact, tailored_sections)
    except Exception as exc:  # noqa: BLE001
        return jsonify({"error": f"Could not build tailored PDF: {exc}"}), 500

    return jsonify(
        {
            "download_url": f"/download/{job_id}",
            "download_filename": output_filename,
            "score": score,
            "top_keywords": [kw for kw, _ in jd_keywords[:20]],
            "contact": contact,
        }
    )


@app.route("/download/<job_id>")
def download(job_id: str):
    if not re.fullmatch(r"[a-f0-9]{12}", job_id):
        abort(404)
    matches = list(GENERATED_DIR.glob(f"{job_id}__*.pdf"))
    if not matches:
        abort(404)
    path = matches[0]
    # The user-facing filename is the part after the double underscore.
    pretty_name = path.name.split("__", 1)[1]
    return send_file(
        path,
        mimetype="application/pdf",
        as_attachment=True,
        download_name=pretty_name,
    )


@app.errorhandler(413)
def too_large(_):
    return jsonify({"error": f"File too large. Max {MAX_UPLOAD_MB} MB."}), 413


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    app.run(host="127.0.0.1", port=port, debug=True)
