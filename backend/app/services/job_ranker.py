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

    matched: List[str] = []
    for sk in resume_norm:
        pattern = r"(?<![a-z0-9])" + re.escape(sk.lower()) + r"(?![a-z0-9])"
        if re.search(pattern, job_text):
            matched.append(sk)

    missing: List[str] = []
    resume_set = {s.lower() for s in resume_norm}
    for jsk in job_skills:
        if jsk.lower() not in resume_set:
            missing.append(jsk)

    if job_skills:
        # Favor exact required-skill coverage
        job_matched = [j for j in job_skills if j.lower() in resume_set]
        score = len(job_matched) / max(1, len(job_skills))
        if not matched:
            matched = job_matched
    elif resume_norm:
        score = len(matched) / min(max(1, len(resume_norm)), 8)
    else:
        score = 0.2

    return min(1.0, score), matched[:6], missing[:3]


def _role_relevance(profile: Dict[str, Any], job: Dict[str, Any]) -> float:
    target_roles = " ".join(profile.get("target_roles") or [])
    summary = str(profile.get("summary") or "")
    prof_tokens = _norm_tokens(f"{target_roles} {summary}") - {"the", "and", "for", "with", "in", "of", "to", "a"}
    title_tokens = _norm_tokens(str(job.get("title") or ""))
    desc_tokens = _norm_tokens(str(job.get("description") or ""))

    if not prof_tokens:
        return 0.3
    title_hit = len(prof_tokens & title_tokens) / max(1, len(title_tokens))
    desc_hit = len(prof_tokens & desc_tokens) / max(1, min(len(prof_tokens), 20))
    return min(1.0, 0.65 * title_hit + 0.35 * desc_hit)


def _experience_fit(years_exp: Optional[float], job: Dict[str, Any]) -> float:
    req = _extract_years_from_text(f"{job.get('experience', '')} {job.get('description', '')}")
    if years_exp is None or req is None:
        return 0.7  # Neutral when unstated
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
        return 0.7
    pref_tokens = _norm_tokens(preferred_loc)
    return 1.0 if (pref_tokens & _norm_tokens(loc_text)) else 0.4


def rank_jobs(
    candidates: List[Dict[str, Any]],
    profile: Dict[str, Any],
    top_n: int = 5,
) -> List[Dict[str, Any]]:
    """Deduplicate by URL (or title+company) and return top N scored recommendations."""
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
