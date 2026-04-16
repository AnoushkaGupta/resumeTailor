"""
LLM-based job/resume match scoring via the Anthropic API.

The scorer prompts Claude to evaluate a resume against a job
description and return a JSON object with an overall 0-100 match
score plus component subscores and short reasoning.

If ANTHROPIC_API_KEY is not configured or the API call fails, a
deterministic keyword-overlap fallback is used so the app still works
offline.
"""

from __future__ import annotations

import json
import os
import re
from collections import Counter
from typing import Dict, List

from .tailor import STOPWORDS, TECH_WHITELIST, _tokenize


SYSTEM_PROMPT = """You are an expert technical recruiter evaluating how well a candidate's resume matches a specific job description.

You must output ONLY a valid JSON object (no markdown fences, no prose before or after) with this exact shape:

{
  "overall_score": <integer 0-100>,
  "subscores": {
    "skills_match": <integer 0-100>,
    "experience_match": <integer 0-100>,
    "keyword_coverage": <integer 0-100>,
    "seniority_fit": <integer 0-100>
  },
  "strengths": [<up to 4 short strings>],
  "gaps": [<up to 4 short strings>],
  "summary": "<1-2 sentence overall assessment>"
}

Scoring guidelines:
- overall_score should reflect a weighted holistic judgment, not a simple average.
- Reward concrete, quantifiable evidence (years, metrics, named tools) over vague claims.
- Penalize large mismatches in seniority or required domain knowledge.
- Keep strengths and gaps concise (under 12 words each)."""


USER_PROMPT_TEMPLATE = """Job description:
<jd>
{jd}
</jd>

Resume:
<resume>
{resume}
</resume>

Evaluate the match and respond with JSON only."""


def _keyword_overlap_fallback(jd_text: str, resume_text: str) -> Dict:
    """Deterministic fallback when the API is unavailable."""
    def keywords(text: str) -> Counter:
        tokens = [
            t for t in _tokenize(text)
            if t in TECH_WHITELIST or (t not in STOPWORDS and len(t) >= 3 and not t.isdigit())
        ]
        return Counter(tokens)

    jd_kw = keywords(jd_text)
    resume_kw = keywords(resume_text)

    jd_top = [w for w, _ in jd_kw.most_common(40)]
    if not jd_top:
        return {
            "overall_score": 0,
            "subscores": {
                "skills_match": 0,
                "experience_match": 0,
                "keyword_coverage": 0,
                "seniority_fit": 0,
            },
            "strengths": [],
            "gaps": ["Not enough text in job description to score."],
            "summary": "Unable to compute score — job description appears empty.",
            "method": "fallback",
        }

    covered = [w for w in jd_top if w in resume_kw]
    coverage_pct = int(round(100 * len(covered) / len(jd_top)))

    missing = [w for w in jd_top[:15] if w not in resume_kw][:4]
    hits = covered[:4]

    return {
        "overall_score": coverage_pct,
        "subscores": {
            "skills_match": coverage_pct,
            "experience_match": coverage_pct,
            "keyword_coverage": coverage_pct,
            "seniority_fit": 50,
        },
        "strengths": [f"Resume mentions '{w}'" for w in hits] or ["Some keyword overlap present"],
        "gaps": [f"No mention of '{w}'" for w in missing] or ["Minimal gaps detected by keyword overlap"],
        "summary": (
            f"Keyword-based estimate: resume covers {len(covered)}/{len(jd_top)} "
            f"top JD keywords (~{coverage_pct}%). Configure ANTHROPIC_API_KEY for a "
            "richer LLM-based assessment."
        ),
        "method": "fallback",
    }


def _parse_json_safe(raw: str) -> Dict | None:
    """
    Best-effort extraction of a JSON object from the model's output.
    Tolerates accidental ```json fences.
    """
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    match = re.search(r"\{.*\}", text, flags=re.DOTALL)
    if not match:
        return None
    try:
        return json.loads(match.group(0))
    except json.JSONDecodeError:
        return None


def score_match(jd_text: str, resume_text: str) -> Dict:
    """
    Score a resume vs. job description using the Anthropic API with
    a deterministic fallback.
    """
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        result = _keyword_overlap_fallback(jd_text, resume_text)
        return result

    try:
        # Import lazily so the app still boots without the SDK installed.
        import anthropic

        client = anthropic.Anthropic(api_key=api_key)
        # Truncate very long inputs to keep costs predictable.
        jd_clip = jd_text[:8000]
        resume_clip = resume_text[:8000]

        message = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=800,
            system=SYSTEM_PROMPT,
            messages=[
                {
                    "role": "user",
                    "content": USER_PROMPT_TEMPLATE.format(
                        jd=jd_clip, resume=resume_clip
                    ),
                }
            ],
        )
        raw = "".join(
            block.text for block in message.content if getattr(block, "type", "") == "text"
        )
        parsed = _parse_json_safe(raw)
        if not parsed:
            fallback = _keyword_overlap_fallback(jd_text, resume_text)
            fallback["summary"] = (
                "LLM response couldn't be parsed; using keyword-overlap estimate. "
                + fallback["summary"]
            )
            return fallback

        parsed["method"] = "llm"
        # Minor sanity-clamping so downstream UI never shows weird values.
        overall = int(parsed.get("overall_score", 0))
        parsed["overall_score"] = max(0, min(100, overall))
        for key, value in list(parsed.get("subscores", {}).items()):
            try:
                parsed["subscores"][key] = max(0, min(100, int(value)))
            except (TypeError, ValueError):
                parsed["subscores"][key] = 0
        return parsed

    except Exception as exc:  # noqa: BLE001 - we intentionally swallow and fall back
        fallback = _keyword_overlap_fallback(jd_text, resume_text)
        fallback["summary"] = f"LLM call failed ({exc.__class__.__name__}); " + fallback["summary"]
        return fallback
