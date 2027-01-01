"""Custom job deduplication, 45/30/15/10 weighted re-ranking, and skill-gap analysis.

Formula:
  - 45% Skill overlap (normalized resume vs. job skills/description)
  - 30% Role & project relevance (lexical + semantic overlap)
  - 15% Experience level fit
  - 10% Location or remote preference

Guarantee: Exact portal URLs from MCP are preserved verbatim — never fabricated.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Set


_SKILL_ALIASES: Dict[str, str] = {
    "react.js": "react",
    "reactjs": "react",
    "react": "react",
    "next.js": "nextjs",
    "nextjs": "nextjs",
    "next": "nextjs",
    "node.js": "nodejs",
    "nodejs": "nodejs",
    "node": "nodejs",
    "vue.js": "vue",
    "vuejs": "vue",
    "vue": "vue",
    "angular.js": "angular",
    "angularjs": "angular",
    "angular": "angular",
    "express.js": "express",
    "expressjs": "express",
    "express": "express",
    "javascript": "javascript",
    "js": "javascript",
    "ecmascript": "javascript",
    "es6": "javascript",
    "typescript": "typescript",
    "ts": "typescript",
    "html5": "html",
    "html": "html",
    "css3": "css",
    "css": "css",
    "tailwind css": "tailwindcss",
    "tailwindcss": "tailwindcss",
    "tailwind": "tailwindcss",
    "redux toolkit": "redux",
    "redux": "redux",
    "postgresql": "postgresql",
    "postgres": "postgresql",
    "psql": "postgresql",
    "mongodb": "mongodb",
    "mongo": "mongodb",
    "scikit-learn": "scikit-learn",
    "sklearn": "scikit-learn",
    "rest api": "rest api",
    "rest apis": "rest api",
    "restful api": "rest api",
    "restful apis": "rest api",
    "rest": "rest api",
    "machine learning": "machine learning",
    "ml": "machine learning",
    "deep learning": "deep learning",
    "dl": "deep learning",
    "natural language processing": "nlp",
    "nlp": "nlp",
    "retrieval augmented generation": "rag",
    "retrieval-augmented generation": "rag",
    "rag": "rag",
    "large language model": "llm",
    "large language models": "llm",
    "llm": "llm",
    "llms": "llm",
    "ci/cd": "ci/cd",
    "cicd": "ci/cd",
    "docker": "docker",
    "kubernetes": "kubernetes",
    "k8s": "kubernetes",
    "amazon web services": "aws",
    "aws": "aws",
    "google cloud platform": "gcp",
    "google cloud": "gcp",
    "gcp": "gcp",
    "c++": "c++",
    "cpp": "c++",
    "power bi": "power bi",
    "powerbi": "power bi",
}

_ROLE_STOPWORDS: Set[str] = {
    "the", "and", "for", "with", "in", "of", "to", "a", "an", "on", "at", "by",
    "or", "is", "are", "from", "using", "build", "building", "experience",
    "experienced", "years", "year", "strong", "skills", "skill", "work",
    "working", "team", "role", "roles", "engineer", "developer", "senior",
    "junior", "intern", "lead", "software",
}


def _canonical_skill(skill: str) -> str:
    """Normalize skill variants (e.g., React.js -> react, HTML5 -> html, CSS3 -> css)."""
    cleaned = re.sub(r"\s+", " ", skill.strip().lower())
    if cleaned in _SKILL_ALIASES:
        return _SKILL_ALIASES[cleaned]
    if cleaned.endswith(".js") and len(cleaned) > 4:
        base = cleaned[:-3]
        return _SKILL_ALIASES.get(base, base)
    # Strip trailing version digits on well-known web standards (e.g. css3 -> css, html5 -> html)
    stripped_ver = re.sub(r"^([a-z]{3,})\d+$", r"\1", cleaned)
    if stripped_ver in _SKILL_ALIASES:
        return _SKILL_ALIASES[stripped_ver]
    return cleaned


def _norm_tokens(text: str) -> Set[str]:
    return set(re.findall(r"[a-z0-9+#]+", text.lower()))


def _extract_years_from_text(text: str) -> Optional[float]:
    if not text:
        return None
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:\+|to\s*\d+)?\s*(?:years?|yrs?)", text.lower())
    return float(m.group(1)) if m else None


def _skill_overlap(resume_skills: List[str], job: Dict[str, Any]) -> tuple[float, List[str], List[str]]:
    job_text = f"{job.get('title', '')} {job.get('description', '')} {' '.join(job.get('skills', []))}".lower()
    resume_norm = [s.strip() for s in resume_skills if s.strip()]
    job_skills = [s.strip() for s in (job.get("skills") or []) if s.strip()]

    # Build canonical -> display label map and all searchable alias forms
    resume_canon_to_label: Dict[str, str] = {}
    for sk in resume_norm:
        canon = _canonical_skill(sk)
        resume_canon_to_label.setdefault(canon, sk)
    resume_canon_set = set(resume_canon_to_label.keys())

    # Collect alias variants for each canonical resume skill (skip 1-2 char ambiguous forms like "js" inside random prose)
    canon_variants: Dict[str, Set[str]] = {c: {c} for c in resume_canon_set}
    for alias, canon in _SKILL_ALIASES.items():
        if canon in canon_variants and len(alias) >= 3:
            canon_variants[canon].add(alias)
    for sk in resume_norm:
        canon = _canonical_skill(sk)
        low = sk.strip().lower()
        if len(low) >= 2:
            canon_variants.setdefault(canon, set()).add(low)

    matched: List[str] = []
    matched_canons: Set[str] = set()
    for canon, variants in canon_variants.items():
        for variant in variants:
            pattern = r"(?<![a-z0-9])" + re.escape(variant) + r"(?![a-z0-9])"
            if re.search(pattern, job_text):
                matched_canons.add(canon)
                matched.append(resume_canon_to_label.get(canon, variant))
                break

    missing: List[str] = []
    seen_missing: Set[str] = set()
    job_canon_skills: List[tuple[str, str]] = []
    seen_job_canons: Set[str] = set()
    for jsk in job_skills:
        jcanon = _canonical_skill(jsk)
        if jcanon not in seen_job_canons:
            seen_job_canons.add(jcanon)
            job_canon_skills.append((jcanon, jsk))
        if jcanon not in resume_canon_set and jcanon not in matched_canons and jcanon not in seen_missing:
            seen_missing.add(jcanon)
            missing.append(jsk)

    if job_canon_skills:
        # Favor canonical required-skill coverage (also credits skills matched inside job description)
        job_matched = [label for jcanon, label in job_canon_skills if jcanon in resume_canon_set or jcanon in matched_canons]
        score = len(job_matched) / max(1, len(job_canon_skills))
        if job_matched:
            matched = job_matched
    elif resume_norm:
        score = len(matched_canons) / min(max(1, len(resume_canon_set)), 8)
    else:
        score = 0.0

    return min(1.0, score), matched[:6], missing[:3]


def _role_relevance(profile: Dict[str, Any], job: Dict[str, Any]) -> float:
    target_roles = " ".join(profile.get("target_roles") or [])
    summary = str(profile.get("summary") or "")
    prof_tokens = _norm_tokens(f"{target_roles} {summary}") - _ROLE_STOPWORDS
    title_tokens = _norm_tokens(str(job.get("title") or "")) - _ROLE_STOPWORDS
    desc_tokens = _norm_tokens(str(job.get("description") or "")) - _ROLE_STOPWORDS

    if not prof_tokens:
        return 0.0
    title_hit = len(prof_tokens & title_tokens) / max(1, len(title_tokens)) if title_tokens else 0.0
    desc_hit = len(prof_tokens & desc_tokens) / max(1, min(len(prof_tokens), 20)) if desc_tokens else 0.0
    return min(1.0, 0.65 * title_hit + 0.35 * desc_hit)


def _experience_fit(years_exp: Optional[float], job: Dict[str, Any]) -> float:
    req = _extract_years_from_text(f"{job.get('experience', '')} {job.get('description', '')}")
    if years_exp is None or req is None:
        return 0.5  # Modest neutral when unstated (avoids inflating unrelated roles)
    diff = years_exp - req
    if diff >= 0 and diff <= 4:
        return 1.0
    if -1.5 <= diff < 0:
        return 0.75
    if diff > 4:
        return 0.65
    return 0.35


def _location_fit(preferred_loc: Optional[str], job: Dict[str, Any]) -> float:
    loc_text = f"{job.get('location', '')} {job.get('description', '')}".lower()
    if "remote" in loc_text:
        return 1.0 if not preferred_loc or "remote" in preferred_loc.lower() else 0.85
    if not preferred_loc:
        return 0.5
    pref_tokens = _norm_tokens(preferred_loc)
    return 1.0 if (pref_tokens & _norm_tokens(loc_text)) else 0.35


def rank_jobs(
    candidates: List[Dict[str, Any]],
    profile: Dict[str, Any],
    top_n: int = 5,
    min_score: int = 0,
    require_relevance: bool = False,
) -> List[Dict[str, Any]]:
    """Deduplicate by URL (or title+company) and return top N scored recommendations.

    When `require_relevance=True`, drops unrelated roles that have zero matched skills
    AND weak role relevance, or fall below `min_score`.
    """
    by_key: Dict[str, Dict[str, Any]] = {}
    for job in candidates:
        url = (job.get("url") or "").strip().lower()
        key = url if url else f"{job.get('title', '').strip().lower()}|{job.get('company', '').strip().lower()}"
        if key not in by_key:
            by_key[key] = dict(job)
        else:
            existing = by_key[key]
            # Merge richer fields (e.g., company/skills from resume search over keyword search)
            if existing.get("company") in ("", "Alumnx Jobs Portal") and job.get("company") not in ("", "Alumnx Jobs Portal"):
                existing["company"] = job["company"]
            if not existing.get("skills") and job.get("skills"):
                existing["skills"] = job["skills"]
            if not existing.get("experience") and job.get("experience"):
                existing["experience"] = job["experience"]
            if not existing.get("location") and job.get("location"):
                existing["location"] = job["location"]
    unique = list(by_key.values())

    resume_skills = list(profile.get("skills") or [])
    years_exp = profile.get("years_experience")
    pref_loc = profile.get("preferred_location")

    ranked: List[Dict[str, Any]] = []
    for job in unique:
        s_skill, matched, missing = _skill_overlap(resume_skills, job)
        s_role = _role_relevance(profile, job)
        s_exp = _experience_fit(years_exp, job)
        s_loc = _location_fit(pref_loc, job)

        total = 100.0 * (0.45 * s_skill + 0.30 * s_role + 0.15 * s_exp + 0.10 * s_loc)
        match_score = int(round(max(0.0, min(100.0, total))))

        if require_relevance:
            if not matched and s_role < 0.25:
                continue
            if match_score < min_score:
                continue

        if matched:
            reason = f"Matches {', '.join(matched[:3])} and aligns with your background."
        else:
            reason = "Relevant role aligned with your target career path."

        ranked.append(
            {
                "title": job.get("title", "Role"),
                "company": job.get("company", "Alumnx Jobs Portal"),
                "location": job.get("location", "Not specified"),
                "url": job.get("url", ""),  # Exact portal link, verbatim!
                "match_score": match_score,
                "score_breakdown": {
                    "skills": round(s_skill * 45, 1),
                    "relevance": round(s_role * 30, 1),
                    "experience": round(s_exp * 15, 1),
                    "location": round(s_loc * 10, 1),
                },
                "matched_skills": matched,
                "missing_skills": missing,
                "reason": reason,
            }
        )

    ranked.sort(key=lambda j: j["match_score"], reverse=True)
    return ranked[:top_n]
