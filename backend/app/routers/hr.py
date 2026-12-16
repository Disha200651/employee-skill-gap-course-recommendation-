"""HR build-vs-hire analyzer."""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import log_audit
from ..auth import require_hr
from ..database import get_db
from ..ml.gap_engine import GapEngine
from ..ml.normalizer import SkillNormalizer
from ..ml.proficiency import apply_verification
from ..models import Employee, JobRole, SkillVerification, User
from ..schemas import BuildVsHireOut, WorkforceAnalyticsOut

router = APIRouter(prefix="/hr", tags=["hr"])
normalizer = SkillNormalizer()
gap_engine = GapEngine(normalizer)


def _role_data(role: JobRole) -> dict[str, Any]:
    return {
        "id": role.id,
        "code": role.code,
        "title": role.title,
        "department": role.department,
        "seniority_level": role.seniority_level,
        "summary": role.summary,
        "required_skills": role.required_skills or [],
        "preferred_skills": role.preferred_skills or [],
    }


def _verifications(db: Session) -> dict[int, dict[str, dict[str, Any]]]:
    output: dict[int, dict[str, dict[str, Any]]] = {}
    for record in db.scalars(select(SkillVerification)).all():
        output.setdefault(record.employee_id, {})[record.skill_id] = {
            "self_rating": record.self_rating,
            "manager_rating": record.manager_rating,
            "assessment_score": record.assessment_score,
            "quiz_attempts": record.quiz_attempts,
            "note": record.note,
        }
    return output


EXPERIENCE_BANDS = [
    ("0-2 yrs", 0.0, 2.0),
    ("2-5 yrs", 2.0, 5.0),
    ("5-9 yrs", 5.0, 9.0),
    ("9+ yrs", 9.0, math.inf),
]
READINESS_BANDS = [
    ("0-25%", 0.0, 25.0),
    ("25-50%", 25.0, 50.0),
    ("50-75%", 50.0, 75.0),
    ("75-100%", 75.0, 100.01),
]


def _band_label(value: float, bands: list[tuple[str, float, float]]) -> str:
    for label, low, high in bands:
        if low <= value < high:
            return label
    return bands[-1][0]


@router.get("/workforce-analytics", response_model=WorkforceAnalyticsOut)
def workforce_analytics(
    current_user: User = Depends(require_hr),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    employees = db.scalars(select(Employee).order_by(Employee.id)).all()
    roles = {role.id: role for role in db.scalars(select(JobRole)).all()}
    verifications = _verifications(db)

    dept_stats: dict[str, dict[str, Any]] = {}
    role_counts: dict[str, int] = {}
    experience_counts = {label: 0 for label, _, _ in EXPERIENCE_BANDS}
    readiness_counts = {label: 0 for label, _, _ in READINESS_BANDS}
    skill_counts: dict[str, dict[str, Any]] = {}
    domain_counts: dict[str, int] = {}
    readiness_values: list[float] = []
    experience_values: list[float] = []
    total_holdings = 0

    for employee in employees:
        department = (employee.department or "Unassigned").strip() or "Unassigned"
        dept = dept_stats.setdefault(
            department,
            {"department": department, "employees": 0, "experience_total": 0.0, "readiness_total": 0.0, "readiness_count": 0},
        )
        dept["employees"] += 1
        dept["experience_total"] += float(employee.years_experience or 0.0)
        experience_values.append(float(employee.years_experience or 0.0))
        experience_counts[_band_label(float(employee.years_experience or 0.0), EXPERIENCE_BANDS)] += 1
        current_role = (employee.current_role or "Unassigned").strip() or "Unassigned"
        role_counts[current_role] = role_counts.get(current_role, 0) + 1

        parsed = normalizer.normalize_raw_skills(employee.raw_skills or "")
        employee_verifications = verifications.get(employee.id, {})
        for item in parsed["skills"]:
            skill_id = item["skill_id"]
            base = float(item.get("proficiency") or 0.0)
            record = employee_verifications.get(skill_id)
            effective, _badges = apply_verification(
                base,
                {"manager_rating": record.get("manager_rating"), "assessment_score": record.get("assessment_score")}
                if record
                else None,
            )
            entry = skill_counts.setdefault(
                skill_id,
                {
                    "skill_id": skill_id,
                    "name": normalizer.skills[skill_id]["name"] if skill_id in normalizer.skills else item.get("name", skill_id),
                    "domain": normalizer.skill_domain(skill_id),
                    "employee_count": 0,
                    "proficiency_total": 0.0,
                },
            )
            entry["employee_count"] += 1
            entry["proficiency_total"] += effective
            domain = normalizer.skill_domain(skill_id) or "Other"
            domain_counts[domain] = domain_counts.get(domain, 0) + 1
            total_holdings += 1

        target_role = roles.get(employee.target_role_id) if employee.target_role_id else None
        if target_role is not None:
            try:
                gap = gap_engine.compute(
                    {
                        "id": employee.id,
                        "code": employee.code,
                        "name": employee.name,
                        "current_role": employee.current_role,
                        "department": employee.department,
                        "years_experience": employee.years_experience,
                        "qualifications": employee.qualifications,
                        "raw_skills": employee.raw_skills,
                    },
                    _role_data(target_role),
                    normalized_skills=parsed["skills"],
                    unmatched_skills=parsed["unmatched_skills"],
                    verifications=employee_verifications,
                )
                readiness = round(float(gap.get("readiness_pct") or 0.0), 2)
            except Exception:
                readiness = None
            if readiness is not None:
                readiness_values.append(readiness)
                dept["readiness_total"] += readiness
                dept["readiness_count"] += 1
                readiness_counts[_band_label(readiness, READINESS_BANDS)] += 1

    by_department = sorted(
        [
            {
                "department": dept["department"],
                "employees": dept["employees"],
                "avg_experience": round(dept["experience_total"] / dept["employees"], 2) if dept["employees"] else 0.0,
                "avg_readiness": round(dept["readiness_total"] / dept["readiness_count"], 1) if dept["readiness_count"] else None,
            }
            for dept in dept_stats.values()
        ],
        key=lambda row: (-row["employees"], row["department"]),
    )

    top_skills = sorted(
        [
            {
                "skill_id": entry["skill_id"],
                "name": entry["name"],
                "domain": entry["domain"],
                "employee_count": entry["employee_count"],
                "avg_proficiency": round(entry["proficiency_total"] / entry["employee_count"], 2)
                if entry["employee_count"]
                else 0.0,
            }
            for entry in skill_counts.values()
        ],
        key=lambda row: (-row["employee_count"], -row["avg_proficiency"], row["name"]),
    )[:10]

    verified_skills = sum(
        1
        for employee_records in verifications.values()
        for record in employee_records.values()
        if record.get("manager_rating") is not None
        or record.get("assessment_score") is not None
        or (record.get("quiz_attempts") or 0) > 0
    )

    log_audit(
        db,
        current_user,
        "hr.workforce_analytics_view",
        "workforce",
        "all",
        {"employees": len(employees), "departments": len(by_department)},
        commit=True,
    )

    return {
        "total_employees": len(employees),
        "total_departments": len(by_department),
        "total_roles": len(roles),
        "avg_experience": round(sum(experience_values) / len(experience_values), 2) if experience_values else 0.0,
        "avg_readiness": round(sum(readiness_values) / len(readiness_values), 1) if readiness_values else 0.0,
        "readiness_evaluated": len(readiness_values),
        "verified_skills": verified_skills,
        "total_skill_holdings": total_holdings,
        "by_department": by_department,
        "by_current_role": [
            {"role": role, "count": count}
            for role, count in sorted(role_counts.items(), key=lambda pair: (-pair[1], pair[0]))
        ],
        "experience_bands": [
            {"band": label, "count": experience_counts[label]} for label, _, _ in EXPERIENCE_BANDS
        ],
        "readiness_bands": [
            {"band": label, "count": readiness_counts[label]} for label, _, _ in READINESS_BANDS
        ],
        "top_skills": top_skills,
        "top_domains": [
            {"domain": domain, "holdings": holdings}
            for domain, holdings in sorted(domain_counts.items(), key=lambda pair: (-pair[1], pair[0]))
        ],
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/build-vs-hire", response_model=BuildVsHireOut)
def build_vs_hire(
    role_id: int | None = Query(default=None, gt=0),
    threshold_pct: float = Query(default=70.0, ge=0, le=100),
    current_user: User = Depends(require_hr),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    roles = db.scalars(select(JobRole).order_by(JobRole.id)).all()
    if not roles:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No job roles available")
    selected = db.get(JobRole, role_id) if role_id else roles[0]
    if selected is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job role not found")

    role_payload = _role_data(selected)
    employees = db.scalars(select(Employee).order_by(Employee.id)).all()
    verifications = _verifications(db)
    candidates: list[dict[str, Any]] = []
    for employee in employees:
        parsed = normalizer.normalize_raw_skills(employee.raw_skills or "")
        employee_data = {
            "id": employee.id,
            "code": employee.code,
            "name": employee.name,
            "current_role": employee.current_role,
            "department": employee.department,
            "years_experience": employee.years_experience,
            "qualifications": employee.qualifications,
            "raw_skills": employee.raw_skills,
        }
        gap = gap_engine.compute(
            employee_data,
            role_payload,
            normalized_skills=parsed["skills"],
            unmatched_skills=parsed["unmatched_skills"],
            verifications=verifications.get(employee.id),
        )
        gaps = gap.get("gap_skills", [])
        missing_core = [
            item["name"]
            for item in gaps
            if item.get("demand_tier") in {"core", "rising"} or float(item.get("weight", 0)) >= 4
        ][:5]
        hours = sum(int(item.get("estimated_hours") or 0) for item in gaps)
        weeks = max(1, int(math.ceil(hours / 4.0))) if hours else 0
        candidates.append(
            {
                "employee_id": employee.id,
                "code": employee.code,
                "name": employee.name,
                "current_role": employee.current_role,
                "department": employee.department,
                "years_experience": employee.years_experience,
                "readiness_pct": round(float(gap.get("readiness_pct") or 0.0), 2),
                "gap_score": round(float(gap.get("gap_score") or 0.0), 2),
                "gap_count": len(gaps),
                "missing_core_skills": missing_core,
                "top_gap": gaps[0]["name"] if gaps else None,
                "estimated_upskilling_hours": hours,
                "estimated_weeks": weeks,
            }
        )
    candidates.sort(key=lambda row: (-row["readiness_pct"], row["estimated_weeks"], row["name"]))
    best = candidates[0] if candidates else None
    if best is None:
        recommendation = "Hire Externally"
        reason = "No internal employees are available for comparison."
    elif best["readiness_pct"] >= threshold_pct:
        recommendation = "Build Internally"
        reason = (
            f"{best['name']} reaches {best['readiness_pct']:.1f}% readiness for {selected.title}; "
            f"remaining gaps close in about {best['estimated_weeks']} week(s) at 4 h/week."
        )
    else:
        recommendation = "Hire Externally"
        reason = (
            f"Best internal readiness is {best['readiness_pct']:.1f}% (below the {threshold_pct:.0f}% threshold) "
            f"with about {best['estimated_weeks']} week(s) of upskilling; external hiring is faster."
        )

    log_audit(
        db,
        current_user,
        "hr.build_vs_hire_view",
        "job_role",
        selected.code,
        {"role_id": selected.id, "threshold_pct": threshold_pct, "recommendation": recommendation},
        commit=True,
    )
    return {
        "role": {"id": selected.id, "code": selected.code, "title": selected.title, "department": selected.department, "seniority_level": selected.seniority_level},
        "roles": [
            {"id": role.id, "code": role.code, "title": role.title, "department": role.department}
            for role in roles
        ],
        "threshold_pct": threshold_pct,
        "candidates": candidates,
        "recommendation": recommendation,
        "reason": reason,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
