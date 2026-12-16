"""Job-fit recommendations from profile details and resume evidence.

The matcher compares the user's merged skill profile and resume text with every
job role. It combines weighted skill readiness (same engine as gap analysis)
with semantic similarity to the role, skill coverage breadth, seniority fit,
and preferred-skill overlap so the result is explainable.
"""

from __future__ import annotations

import math
import re
from datetime import datetime, timezone
from typing import Any

from .gap_engine import GapEngine, role_profile_text, tfidf_pairwise_cosine
from .normalizer import SkillNormalizer, proficiency_label

FIT_WEIGHTS = {
    "readiness": 0.58,
    "semantic": 0.16,
    "coverage": 0.10,
    "seniority": 0.10,
    "preferred": 0.06,
}

SENIORITY_BANDS: dict[str, tuple[float, float, float, float]] = {
    # level: (low_years, high_years, under_penalty_per_year, over_penalty_per_year)
    "Junior": (0.0, 2.0, 15.0, 10.0),
    "Mid-Level": (2.0, 5.0, 20.0, 8.0),
    "Senior": (5.0, 9.0, 16.0, 5.0),
    "Lead": (8.0, 30.0, 15.0, 5.0),
}

TITLE_STOP_WORDS = {
    "a",
    "an",
    "and",
    "associate",
    "developer",
    "engineer",
    "junior",
    "lead",
    "level",
    "mid",
    "of",
    "senior",
    "the",
}

DEFAULT_WEEKLY_HOURS = 4.0


def _clip(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, value))


def _fit_label(score: float) -> str:
    if score >= 80:
        return "Strong match"
    if score >= 65:
        return "Good match"
    if score >= 50:
        return "Possible match"
    return "Stretch match"


def _title_tokens(title: str) -> list[str]:
    return [token for token in re.findall(r"[a-z0-9+#]+", str(title or "").lower()) if token]


def _title_alignment(current_role: str, role_title: str) -> str:
    left = _title_tokens(current_role)
    right = _title_tokens(role_title)
    if not left or not right:
        return "none"
    if " ".join(left) == " ".join(right):
        return "exact"
    left_core = [token for token in left if token not in TITLE_STOP_WORDS]
    right_core = [token for token in right if token not in TITLE_STOP_WORDS]
    for a in left_core:
        for b in right_core:
            if a == b or a.startswith(b) or b.startswith(a):
                return "related"
    return "none"


def _seniority_fit(years_experience: float, seniority_level: str) -> float:
    low, high, under_penalty, over_penalty = SENIORITY_BANDS.get(
        seniority_level, SENIORITY_BANDS["Mid-Level"]
    )
    years = max(0.0, float(years_experience or 0.0))
    if years < low:
        return round(_clip(100.0 - (low - years) * under_penalty), 2)
    if years > high:
        floor = 40.0 if seniority_level == "Junior" else 25.0
        return round(_clip(100.0 - (years - high) * over_penalty, low=floor), 2)
    return 100.0


def _seniority_reason(years_experience: float, seniority_level: str) -> str:
    low, high, _under, _over = SENIORITY_BANDS.get(
        seniority_level, SENIORITY_BANDS["Mid-Level"]
    )
    years = round(max(0.0, float(years_experience or 0.0)), 1)
    level = seniority_level if seniority_level in SENIORITY_BANDS else "Mid-Level"
    if years < low:
        return f"This {level} role expects more experience; it is a stretch for {years:g} year(s)."
    if years > high:
        return f"Your {years:g} years is above the {level} band; this may be a step down."
    return f"Your {years:g} year(s) of experience fits the {level} band."


def _merge_skills(
    employee: dict[str, Any],
    resume_skills: list[dict[str, Any]] | None,
    normalizer: SkillNormalizer,
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Merge profile skills with resume skills, keeping the strongest evidence."""
    parsed_profile = normalizer.normalize_raw_skills(employee.get("raw_skills") or "")
    merged: dict[str, dict[str, Any]] = {}
    sources: dict[str, str] = {}
    for skill in parsed_profile["skills"]:
        skill_id = str(skill["skill_id"])
        merged[skill_id] = {
            **skill,
            "domain": normalizer.skill_domain(skill_id),
        }
        sources[skill_id] = "profile"

    for item in resume_skills or []:
        skill_id = str(item.get("skill_id") or "")
        if not skill_id or skill_id not in normalizer.skills:
            continue
        incoming = round(float(item.get("proficiency") or 3.0), 2)
        incoming = _clip(incoming, 1.0, 5.0)
        if skill_id not in merged:
            skill = normalizer.get_skill(skill_id)
            merged[skill_id] = {
                "skill_id": skill_id,
                "name": skill["name"],
                "category": skill["category"],
                "domain": normalizer.skill_domain(skill_id),
                "proficiency": incoming,
                "normalized_proficiency": round(incoming / 5.0, 4),
                "proficiency_level": proficiency_label(incoming),
                "raw": item.get("raw"),
                "match_method": item.get("match_method", "resume_alias"),
                "match_score": item.get("match_score", 100.0),
            }
            sources[skill_id] = "resume"
        else:
            if incoming > float(merged[skill_id].get("proficiency") or 0.0):
                merged[skill_id].update(
                    {
                        "proficiency": incoming,
                        "normalized_proficiency": round(incoming / 5.0, 4),
                        "proficiency_level": proficiency_label(incoming),
                    }
                )
            sources[skill_id] = "profile+resume"

    skills = sorted(
        merged.values(),
        key=lambda item: (-float(item.get("proficiency") or 0.0), str(item.get("name") or "")),
    )
    return skills, sources


def _top_domains(skills: list[dict[str, Any]], normalizer: SkillNormalizer) -> list[dict[str, Any]]:
    buckets: dict[str, list[float]] = {}
    for skill in skills:
        domain = skill.get("domain") or normalizer.skill_domain(str(skill.get("skill_id") or ""))
        buckets.setdefault(domain, []).append(float(skill.get("proficiency") or 0.0))
    rows = [
        {
            "domain": domain,
            "skill_count": len(values),
            "avg_proficiency": round(sum(values) / len(values), 2) if values else 0.0,
        }
        for domain, values in buckets.items()
    ]
    rows.sort(key=lambda row: (-row["skill_count"], -row["avg_proficiency"], row["domain"]))
    return rows[:3]


def _candidate_text(
    employee: dict[str, Any],
    skills: list[dict[str, Any]],
    resume_text: str,
) -> str:
    parts = [
        str(employee.get("current_role") or ""),
        str(employee.get("department") or ""),
        str(employee.get("qualifications") or ""),
    ]
    for skill in skills:
        parts.append(str(skill.get("name") or ""))
        parts.append(str(skill.get("category") or ""))
        parts.append(str(skill.get("domain") or ""))
    text = " ".join(part for part in parts if part).strip()
    resume_excerpt = str(resume_text or "").strip()[:60_000]
    return f"{text}\n{resume_excerpt}".strip()


def _fit_role(
    employee: dict[str, Any],
    role: dict[str, Any],
    skills: list[dict[str, Any]],
    candidate_text: str,
    normalizer: SkillNormalizer,
    gap_engine: GapEngine,
    verifications: dict[str, dict[str, Any]] | None,
) -> dict[str, Any]:
    gap = gap_engine.compute(
        employee,
        role,
        normalized_skills=skills,
        unmatched_skills=[],
        verifications=verifications,
    )
    matched = gap.get("matched_skills", []) or []
    gaps = gap.get("gap_skills", []) or []
    required_count = len(matched) + len(gaps)
    matched_count = len(matched)
    readiness_pct = round(float(gap.get("readiness_pct") or 0.0), 2)

    required_weight = sum(float(item.get("weight", 1.0)) for item in matched + gaps)
    present_weight = sum(float(item.get("weight", 1.0)) for item in matched) + sum(
        float(item.get("weight", 1.0))
        for item in gaps
        if float(item.get("current_proficiency") or 0.0) > 0.0
    )
    coverage_pct = (
        round(_clip(present_weight / required_weight * 100.0), 2) if required_weight > 0 else 100.0
    )

    semantic_similarity = tfidf_pairwise_cosine(candidate_text, role_profile_text(role))
    seniority_level = str(role.get("seniority_level") or "Mid-Level")
    years = round(float(employee.get("years_experience") or 0.0), 2)
    seniority_fit_pct = _seniority_fit(years, seniority_level)

    preferred_total = len(role.get("preferred_skills", []) or [])
    preferred_matches = list(gap.get("preferred_matches", []) or [])
    preferred_match_pct = (
        round(_clip(len(preferred_matches) / preferred_total * 100.0), 2)
        if preferred_total > 0
        else 100.0
    )

    fit_score = round(
        FIT_WEIGHTS["readiness"] * readiness_pct
        + FIT_WEIGHTS["semantic"] * semantic_similarity * 100.0
        + FIT_WEIGHTS["coverage"] * coverage_pct
        + FIT_WEIGHTS["seniority"] * seniority_fit_pct
        + FIT_WEIGHTS["preferred"] * preferred_match_pct,
        2,
    )

    matched_names = [str(item.get("name") or "") for item in matched if item.get("name")]
    missing_names = [str(item.get("name") or "") for item in gaps if item.get("name")]
    alignment = _title_alignment(str(employee.get("current_role") or ""), str(role.get("title") or ""))

    reasons: list[str] = []
    if matched_count > 0:
        top_matched = ", ".join(matched_names[:4])
        reasons.append(
            f"You match {matched_count} of {required_count} required skills"
            + (f", including {top_matched}." if top_matched else ".")
        )
    else:
        reasons.append(
            f"No required skills matched yet; this role is a stretch with {required_count} skill(s) to build."
        )
    if gaps:
        top_gaps = ", ".join(missing_names[:4])
        reasons.append(f"Closest gaps: {top_gaps}.")
    else:
        reasons.append("All required skills meet the target level.")
    if alignment == "exact":
        reasons.append("Matches your current job title.")
    elif alignment == "related":
        reasons.append(f"Close to your current title ({employee.get('current_role')}).")
    reasons.append(_seniority_reason(years, seniority_level))
    if preferred_matches:
        reasons.append(f"Preferred skills you already have: {', '.join(preferred_matches[:4])}.")

    estimated_hours = sum(int(item.get("estimated_hours") or 0) for item in gaps)
    estimated_weeks = (
        max(1, int(math.ceil(estimated_hours / DEFAULT_WEEKLY_HOURS))) if estimated_hours else 0
    )

    return {
        "role_id": role.get("id"),
        "role_code": str(role.get("code") or ""),
        "role_title": str(role.get("title") or ""),
        "department": str(role.get("department") or ""),
        "seniority_level": seniority_level,
        "fit_score": fit_score,
        "fit_label": _fit_label(fit_score),
        "readiness_pct": readiness_pct,
        "coverage_pct": coverage_pct,
        "semantic_similarity": round(semantic_similarity, 4),
        "seniority_fit_pct": seniority_fit_pct,
        "preferred_match_pct": preferred_match_pct,
        "matched_count": matched_count,
        "required_count": required_count,
        "matched_skills": matched_names,
        "missing_skills": missing_names,
        "preferred_matches": preferred_matches,
        "gap_count": len(gaps),
        "estimated_upskilling_hours": estimated_hours,
        "estimated_weeks": estimated_weeks,
        "title_alignment": alignment,
        "is_current_role": alignment == "exact",
        "reason": reasons[0] if reasons else "",
        "reasons": reasons,
    }


def recommend_roles(
    employee: dict[str, Any],
    roles: list[dict[str, Any]],
    normalizer: SkillNormalizer | None = None,
    gap_engine: GapEngine | None = None,
    resume_skills: list[dict[str, Any]] | None = None,
    resume_text: str = "",
    resume_source: str | None = None,
    resume_used: bool = False,
    resume_warnings: list[str] | None = None,
    verifications: dict[str, dict[str, Any]] | None = None,
    top_k: int = 5,
) -> dict[str, Any]:
    """Rank job roles by fit for one profile and optional resume evidence."""
    normalizer = normalizer or SkillNormalizer()
    gap_engine = gap_engine or GapEngine(normalizer)
    skills, sources = _merge_skills(employee, resume_skills, normalizer)
    profile_parsed = normalizer.normalize_raw_skills(employee.get("raw_skills") or "")
    profile_skill_ids = {str(item["skill_id"]) for item in profile_parsed["skills"]}
    resume_skill_ids = {
        str(item.get("skill_id"))
        for item in (resume_skills or [])
        if str(item.get("skill_id") or "") in normalizer.skills
    }

    candidate_text = _candidate_text(employee, skills, resume_text)
    recommendations: list[dict[str, Any]] = []
    for role in roles:
        if role.get("id") is None:
            continue
        recommendations.append(
            _fit_role(
                employee,
                role,
                skills,
                candidate_text,
                normalizer,
                gap_engine,
                verifications,
            )
        )

    recommendations.sort(
        key=lambda row: (
            -float(row["fit_score"]),
            -float(row["readiness_pct"]),
            -float(row["semantic_similarity"]),
            str(row["role_title"]),
        )
    )
    limit = max(1, min(int(top_k or 5), 20))
    recommendations = recommendations[:limit]

    warnings: list[str] = list(resume_warnings or [])
    if not skills:
        warnings.append(
            "No known technical skills found. Fit is based on resume text and profile details only."
        )
    elif resume_used and not resume_skill_ids:
        warnings.append(
            "The resume did not add known technical skills. Profile skills and details were used."
        )

    return {
        "resume_used": bool(resume_used),
        "resume_source": resume_source if resume_used else None,
        "profile_skills_found": len(profile_skill_ids),
        "resume_skills_found": len(resume_skill_ids),
        "total_skills_used": len(skills),
        "skill_sources": sources,
        "top_domains": _top_domains(skills, normalizer),
        "warnings": list(dict.fromkeys(warnings)),
        "best_fit_role": recommendations[0] if recommendations else None,
        "recommendations": recommendations,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
