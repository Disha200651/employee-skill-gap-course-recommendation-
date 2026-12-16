"""Career path simulator: compare roles and project readiness after courses."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from .clustering import (
    build_profile_features,
    cluster_employees,
    nearest_cluster_label,
)
from .gap_engine import GapEngine
from .normalizer import SkillNormalizer


def _simulate_skills(
    base_skills: list[dict[str, Any]],
    selected_courses: list[dict[str, Any]],
    normalizer: SkillNormalizer,
) -> list[dict[str, Any]]:
    """Apply a hypothetical course boost: target skills rise to at least level 4."""
    simulated: dict[str, dict[str, Any]] = {str(item["skill_id"]): dict(item) for item in base_skills}
    for course in selected_courses:
        raw_targets = course.get("target_skills") or []
        if isinstance(raw_targets, str):
            raw_targets = [part for part in raw_targets.split(";") if part.strip()]
        targets, _unmatched = normalizer.normalize_skill_names(raw_targets)
        for target in targets:
            skill_id = target["skill_id"]
            existing = simulated.get(skill_id)
            if existing is None:
                skill = normalizer.get_skill(skill_id)
                simulated[skill_id] = {
                    "skill_id": skill_id,
                    "name": skill["name"],
                    "category": skill["category"],
                    "domain": skill["domain"],
                    "proficiency": 4.0,
                    "normalized_proficiency": 0.8,
                    "proficiency_level": "Advanced",
                    "raw": None,
                    "match_method": "simulation",
                    "match_score": 100.0,
                }
            else:
                boosted = max(float(existing.get("proficiency") or 0.0), 4.0)
                existing["proficiency"] = boosted
                existing["normalized_proficiency"] = round(boosted / 5.0, 4)
                existing["proficiency_level"] = "Advanced" if boosted >= 4 else "Intermediate"
    return list(simulated.values())


def _role_target_features(
    role: dict[str, Any],
    employee: dict[str, Any],
    normalizer: SkillNormalizer,
    feature_names: list[str],
) -> dict[str, float]:
    domain_buckets: dict[str, list[float]] = {domain: [] for domain in normalizer.domains}
    total_skills = 0
    for requirement in role.get("required_skills", []) or []:
        skill_id = str(requirement.get("skill_id") or "")
        if not skill_id:
            continue
        total_skills += 1
        domain = normalizer.skill_domain(skill_id)
        domain_buckets.setdefault(domain, []).append(float(requirement.get("target_proficiency", 3)))
    features: dict[str, float] = {}
    for name in feature_names:
        if name.startswith("domain::"):
            domain = name.split("::", 1)[1]
            values = domain_buckets.get(domain, [])
            features[name] = round(float(np.mean(values)), 3) if values else 0.0
        elif name == "total_skills":
            features[name] = float(total_skills)
        elif name == "years_experience":
            features[name] = float(employee.get("years_experience") or 0.0)
        elif name == "role_readiness_pct":
            features[name] = 100.0
    return features


def simulate_career_path(
    employee: dict[str, Any],
    employees: list[dict[str, Any]],
    roles: list[dict[str, Any]],
    courses: list[dict[str, Any]],
    selected_course_ids: list[int] | None = None,
    weekly_study_hours: float | None = None,
    normalizer: SkillNormalizer | None = None,
    gap_engine: GapEngine | None = None,
    verifications: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    normalizer = normalizer or SkillNormalizer()
    gap_engine = gap_engine or GapEngine(normalizer)
    weekly = float(weekly_study_hours) if weekly_study_hours and weekly_study_hours > 0 else 4.0
    selected_course_ids = selected_course_ids or []

    base_raw = normalizer.normalize_raw_skills(employee.get("raw_skills", ""))
    base_skills = base_raw["skills"]
    course_by_id = {int(course["id"]): course for course in courses if course.get("id") is not None}
    selected_courses = [course_by_id[cid] for cid in selected_course_ids if cid in course_by_id]
    simulated_skills = _simulate_skills(base_skills, selected_courses, normalizer)

    # Baseline clustering across all employees, then assign current and projected profiles.
    employee_rows = list(employees)
    employee_ids = {int(item.get("id") or 0) for item in employee_rows}
    if int(employee.get("id") or 0) not in employee_ids:
        employee_rows.append(employee)
    cluster_payload, bundle = cluster_employees(
        employee_rows,
        roles,
        normalizer,
        gap_engine,
        return_model=True,
    )
    roles_by_id = {int(role["id"]): role for role in roles if role.get("id") is not None}
    feature_names: list[str] = cluster_payload.get("feature_names", [])

    current_vector, current_features, _ = build_profile_features(
        employee, roles_by_id, normalizer, gap_engine, normalized_skills=base_skills,
        verifications=verifications,
    )
    projected_vector, projected_features, _ = build_profile_features(
        employee, roles_by_id, normalizer, gap_engine, normalized_skills=simulated_skills,
        verifications=verifications,
    )
    current_cluster = nearest_cluster_label(current_features, bundle)
    projected_cluster = nearest_cluster_label(projected_features, bundle)

    role_rows: list[dict[str, Any]] = []
    for role in roles:
        gap_now = gap_engine.compute(
            employee, role, normalized_skills=base_skills, verifications=verifications
        )
        gap_projected = gap_engine.compute(
            employee, role, normalized_skills=simulated_skills, verifications=verifications
        )
        gaps = gap_projected.get("gap_skills", [])
        missing_core = [
            gap["name"]
            for gap in gaps
            if gap.get("demand_tier") in {"core", "rising"}
        ][:5]
        estimated_hours = sum(int(gap.get("estimated_hours") or 0) for gap in gaps)
        estimated_weeks = max(1, int(math.ceil(estimated_hours / weekly))) if estimated_hours else 0
        target_features = _role_target_features(role, employee, normalizer, feature_names)
        target_cluster = nearest_cluster_label(target_features, bundle)
        role_rows.append(
            {
                "role_id": role.get("id"),
                "role_code": role.get("code"),
                "role_title": role.get("title"),
                "department": role.get("department", ""),
                "readiness_pct": round(float(gap_now.get("readiness_pct") or 0.0), 2),
                "projected_readiness_pct": round(float(gap_projected.get("readiness_pct") or 0.0), 2),
                "readiness_delta": round(
                    float(gap_projected.get("readiness_pct") or 0.0)
                    - float(gap_now.get("readiness_pct") or 0.0),
                    2,
                ),
                "missing_core_skills": missing_core,
                "gap_count": len(gaps),
                "estimated_upskilling_hours": estimated_hours,
                "estimated_weeks": estimated_weeks,
                "target_cluster": target_cluster,
                "cluster_shift": f"{current_cluster} -> {target_cluster}",
                "top_gap": gaps[0]["name"] if gaps else None,
            }
        )
    role_rows.sort(key=lambda row: (-float(row["projected_readiness_pct"]), float(row["estimated_weeks"])))
    best_fit = role_rows[0] if role_rows else None
    return {
        "employee_id": int(employee.get("id") or 0),
        "employee_name": str(employee.get("name") or ""),
        "current_cluster": current_cluster,
        "projected_cluster": projected_cluster,
        "simulated_courses": [
            {
                "course_id": course.get("id"),
                "code": course.get("code"),
                "title": course.get("title"),
                "duration_hours": course.get("duration_hours"),
                "target_skills": course.get("target_skills", []),
            }
            for course in selected_courses
        ],
        "weekly_study_hours": weekly,
        "best_fit_role": best_fit,
        "roles": role_rows,
    }
