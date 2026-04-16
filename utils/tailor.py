"""
Rule-based resume tailoring.

Given a parsed resume and a raw job description, this module:
  1. Extracts the most important keywords from the JD.
  2. Reorders the resume's Skills section to put matching skills first.
  3. Reorders bullet points inside each experience/project so the
     bullets that best align with the JD rise to the top.
  4. Generates a short tailored summary that emphasizes the user's
     strongest overlap with the JD.

No LLM calls happen here — everything is deterministic keyword math.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Dict, List, Tuple

# Generic English stopwords + common resume/JD filler words we don't
# want to treat as meaningful keywords.
STOPWORDS = {
    "a", "an", "and", "or", "but", "the", "of", "in", "on", "at", "to",
    "for", "with", "by", "from", "as", "is", "are", "was", "were", "be",
    "been", "being", "have", "has", "had", "do", "does", "did", "will",
    "would", "should", "could", "can", "may", "might", "must", "shall",
    "this", "that", "these", "those", "it", "its", "they", "them", "their",
    "we", "us", "our", "you", "your", "he", "she", "him", "her", "his",
    "i", "me", "my", "mine", "if", "then", "else", "than", "so", "not",
    "no", "yes", "up", "down", "out", "over", "under", "again", "further",
    "once", "here", "there", "when", "where", "why", "how", "all", "any",
    "both", "each", "few", "more", "most", "other", "some", "such", "only",
    "own", "same", "too", "very", "just", "also", "about", "across", "after",
    "before", "between", "during", "into", "through", "upon", "who", "whom",
    "which", "what", "including", "include", "etc",
    # Common JD filler
    "job", "role", "candidate", "applicant", "position", "opportunity",
    "company", "team", "teams", "work", "working", "employee", "employees",
    "year", "years", "ability", "able", "strong", "excellent", "good",
    "great", "new", "ideal", "preferred", "required", "requirements",
    "requirement", "responsibilities", "responsibility", "skills", "skill",
    "experience", "experiences", "knowledge", "understanding", "familiarity",
    "proficiency", "proficient", "plus", "bonus", "nice", "must", "please",
    "apply", "looking", "seeking", "hire", "hiring", "candidates", "join",
    "benefits", "salary", "remote", "hybrid", "onsite", "office", "full",
    "time", "part", "contract", "internship", "intern", "senior", "junior",
    "mid", "level", "entry", "staff", "principal", "lead", "manager",
    "engineer", "engineering", "software", "developer", "development",
    "make", "makes", "making", "made", "create", "creating", "created",
    "creates", "build", "builds", "building", "built", "use", "uses",
    "using", "used", "help", "helps", "helping", "helped", "like", "well",
    "across", "within", "between", "while", "without", "among", "since",
    "per", "one", "two", "three", "many", "multiple", "various", "several",
    "etc", "eg", "ie",
}

# Tech/tool tokens worth keeping even if short.
TECH_WHITELIST = {
    "ai", "ml", "ui", "ux", "qa", "ci", "cd", "db", "os", "vr", "ar",
    "js", "ts", "py", "go", "rb", "r", "c",
    "aws", "gcp", "sql", "nlp", "llm", "api", "apis", "rpc", "sdk",
    "css", "html", "dom", "tcp", "udp", "ssh", "ssl", "tls", "dns",
    "git", "svn", "npm", "yarn", "pip", "jvm",
}


def _tokenize(text: str) -> List[str]:
    """Lowercase token stream, preserving tech terms with dots or plus."""
    # Keep tokens like c++, node.js, c#, .net together.
    tokens = re.findall(r"[A-Za-z][A-Za-z0-9+#./-]*[A-Za-z0-9+#]|[A-Za-z]", text)
    return [t.lower() for t in tokens]


def _meaningful(token: str) -> bool:
    """Filter out stopwords and ultra-short junk tokens."""
    if token in TECH_WHITELIST:
        return True
    if token in STOPWORDS:
        return False
    if len(token) < 3:
        return False
    if token.isdigit():
        return False
    return True


def extract_jd_keywords(jd_text: str, top_n: int = 30) -> List[Tuple[str, int]]:
    """Return the top_n (keyword, count) pairs from the JD."""
    tokens = [t for t in _tokenize(jd_text) if _meaningful(t)]

    # Bigrams catch multi-word skills like "machine learning" or "data pipelines".
    bigrams: List[str] = []
    for i in range(len(tokens) - 1):
        bigrams.append(f"{tokens[i]} {tokens[i + 1]}")

    counter: Counter[str] = Counter()
    counter.update(tokens)
    # Weight bigrams a bit so they surface alongside unigrams.
    for bg in bigrams:
        counter[bg] += 1

    return counter.most_common(top_n)


def score_line_against_keywords(
    line: str, keywords: List[Tuple[str, int]]
) -> float:
    """
    Return a relevance score for a single line.

    Each keyword contributes its frequency weight if it appears in the
    line (case-insensitive). Bigrams score extra because they're
    stronger signals.
    """
    lower = line.lower()
    score = 0.0
    for kw, weight in keywords:
        if kw in lower:
            bonus = 1.5 if " " in kw else 1.0
            score += weight * bonus
    return score


def split_into_blocks(lines: List[str]) -> List[List[str]]:
    """
    Split a section's lines into 'blocks'.

    A block is a header line (role/company/date) followed by its
    bullet lines. This lets us reorder bullets inside a block without
    scrambling which company a bullet belongs to.
    """
    blocks: List[List[str]] = []
    current: List[str] = []
    for line in lines:
        # Bulletish markers: '-', '*', '•', '·', unicode dashes
        stripped = line.lstrip()
        is_bullet = bool(re.match(r"^[-*•·▪●◦➤»]\s", stripped)) or stripped.startswith("- ")
        if not is_bullet and current and any(
            re.match(r"^[-*•·▪●◦➤»]\s", ln.lstrip()) for ln in current
        ):
            # New non-bullet line after we had bullets -> new block
            blocks.append(current)
            current = [line]
        else:
            current.append(line)
    if current:
        blocks.append(current)
    return blocks


def reorder_bullets_in_block(
    block: List[str], keywords: List[Tuple[str, int]]
) -> List[str]:
    """Keep non-bullets in place; sort bullets within the block by score."""
    headers: List[str] = []
    bullets: List[str] = []
    for line in block:
        stripped = line.lstrip()
        if re.match(r"^[-*•·▪●◦➤»]\s", stripped):
            bullets.append(line)
        else:
            headers.append(line)

    if not bullets:
        return block

    scored = [
        (score_line_against_keywords(b, keywords), idx, b)
        for idx, b in enumerate(bullets)
    ]
    # Sort: higher score first, preserve original order for ties.
    scored.sort(key=lambda s: (-s[0], s[1]))
    reordered_bullets = [s[2] for s in scored]
    return headers + reordered_bullets


def tailor_skills_section(
    skills_lines: List[str], keywords: List[Tuple[str, int]]
) -> List[str]:
    """
    Re-rank tokens inside a Skills section so matching skills come first.

    Skills sections come in two common shapes:
      1. Comma/bullet-separated list of skills per line.
      2. Category: skill1, skill2, skill3.
    We handle both by splitting each line on commas, scoring each
    chunk, and re-joining with the highest-scoring chunks first.
    """
    if not skills_lines:
        return skills_lines

    keyword_set = {kw for kw, _ in keywords}
    reordered: List[str] = []

    for line in skills_lines:
        # Preserve "Category: ..." structure if present.
        if ":" in line:
            prefix, _, rest = line.partition(":")
            chunks = [c.strip() for c in re.split(r"[,;•|]", rest) if c.strip()]
        else:
            prefix = ""
            chunks = [c.strip() for c in re.split(r"[,;•|]", line) if c.strip()]

        if len(chunks) <= 1:
            reordered.append(line)
            continue

        def chunk_score(chunk: str) -> float:
            lower = chunk.lower()
            if lower in keyword_set:
                return 10.0
            return score_line_against_keywords(chunk, keywords)

        chunks_sorted = sorted(
            enumerate(chunks),
            key=lambda pair: (-chunk_score(pair[1]), pair[0]),
        )
        new_chunks = [c for _, c in chunks_sorted]
        if prefix:
            reordered.append(f"{prefix.strip()}: {', '.join(new_chunks)}")
        else:
            reordered.append(", ".join(new_chunks))
    return reordered


def build_tailored_summary(
    contact_name: str,
    existing_summary: List[str],
    keywords: List[Tuple[str, int]],
    top_skills_in_resume: List[str],
) -> str:
    """
    Generate a 1-2 sentence tailored summary.

    Uses the candidate's existing summary as raw material when
    available; otherwise falls back to a template that highlights the
    top matching skills.
    """
    top_match = [
        kw for kw, _ in keywords[:10]
        if any(kw in s.lower() for s in top_skills_in_resume)
    ][:5]

    if existing_summary:
        base = " ".join(existing_summary).strip()
        # Trim to ~2 sentences for readability.
        sentences = re.split(r"(?<=[.!?])\s+", base)
        base_short = " ".join(sentences[:2]).strip()
        if top_match:
            highlight = ", ".join(top_match)
            return f"{base_short} Focused on {highlight}."
        return base_short

    focus = ", ".join(top_match) if top_match else "full-stack problems"
    return (
        f"Results-driven engineer with hands-on experience in {focus}, "
        "looking to contribute measurable impact from day one."
    )


def tailor_resume(
    sections: Dict[str, List[str]], jd_text: str
) -> Tuple[Dict[str, List[str]], List[Tuple[str, int]]]:
    """
    Main entry point.

    Returns the tailored sections dict plus the JD keyword list
    (useful for display / debugging).
    """
    keywords = extract_jd_keywords(jd_text, top_n=40)

    tailored: Dict[str, List[str]] = {}
    for section, lines in sections.items():
        if section == "_header":
            tailored[section] = lines
            continue

        if section in {"skills", "technical skills", "core competencies"}:
            tailored[section] = tailor_skills_section(lines, keywords)
            continue

        if section in {
            "experience",
            "work experience",
            "professional experience",
            "employment",
            "projects",
            "personal projects",
            "leadership",
            "activities",
        }:
            blocks = split_into_blocks(lines)
            new_lines: List[str] = []
            for block in blocks:
                new_lines.extend(reorder_bullets_in_block(block, keywords))
            tailored[section] = new_lines
            continue

        # Leave summary/objective/education/etc. untouched.
        tailored[section] = lines

    # Generate a tailored summary if there's no existing one, or
    # augment the existing one.
    existing_summary_key = None
    for candidate in ("summary", "objective", "profile", "about"):
        if candidate in tailored and tailored[candidate]:
            existing_summary_key = candidate
            break

    existing_summary = tailored.get(existing_summary_key, []) if existing_summary_key else []
    top_skills = tailored.get("skills", []) + tailored.get("technical skills", [])
    summary_text = build_tailored_summary(
        contact_name="",
        existing_summary=existing_summary,
        keywords=keywords,
        top_skills_in_resume=top_skills,
    )
    tailored[existing_summary_key or "summary"] = [summary_text]

    return tailored, keywords
