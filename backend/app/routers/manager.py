"""Manager team analytics, SPOF detection, and skill endorsements."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..access import base_proficiency, manager_department
from ..audit import log_audit
from ..auth import require_manager
from ..database import get_db
from ..ml.gap_engine import GapEngine
from ..ml.normalizer import SkillNormalizer
from ..ml.proficiency import apply_verification, serialize_verification
from ..models import Employee, JobRole, ManagerProfile, SkillVerification, User
from ..schemas import EndorsementRequest, TeamAnalyticsOut, VerificationOut

router = APIRouter(prefix="/manager", tags=["manager"])
normalizer = SkillNormalizer()
gap_engine = GapEngine(normalizer)


def _employee_data(employee: Employee) -> dict[str, Any]:
    return {
        "id": employee.id,
        "code": employee.code,
        "name": employee.name,
        "current_role": employee.current_role,
        "department": employee.department,
        "years_experience": employee.years_experience,
        "qualifications": employee.qualifications,
        "raw_skills": employee.raw_skills,
    }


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


def _verification_records(db: Session) -> dict[int, dict[str, dict[str, Any]]]:
    output: dict[int, dict[str, dict[str, Any]]] = {}
    for record in db.scalars(select(SkillVerification)).all():
        output.setdefault(record.employee_id, {})[record.skill_id] = {
            "self_rating": record.self_rating,
            "manager_rating": record.manager_rating,
            "assessment_score": record.assessment_score,
            "quiz_attempts": record.quiz_attempts,
            "note": record.note,
            "updated_at": record.updated_at,
        }
    return output


@router.get("/team-analytics", response_model=TeamAnalyticsOut)
def team_analytics(
    department: str | None = Query(default=None),
    current_user: User = Depends(require_manager),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if current_user.role == "manager":
        own_department = manager_department(db, current_user)
        if department and department != own_department:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Managers can only view their own department",
            )
        department = own_department
    else:
        department = (department or "").strip()

    query = select(Employee).order_by(Employee.id)
    if department:
        query = query.where(Employee.department == department)
    employees = db.scalars(query).all()
    roles = {role.id: role for role in db.scalars(select(JobRole)).all()}
    verifications_by_employee = _verification_records(db)

    critical_map: dict[str, dict[str, Any]] = {}
    for employee in employees:
        target_role = roles.get(employee.target_role_id) if employee.target_role_id else None
        if target_role is None:
            continue
        for requirement in target_role.required_skills or []:
            skill_id = str(requirement.get("skill_id") or "")
            if not skill_id or skill_id not in normalizer.skills:
                continue
            existing = critical_map.get(skill_id)
            weight = float(requirement.get("weight", 3))
            target = float(requirement.get("target_proficiency", 3))
            if existing is None:
                skill = normalizer.get_skill(skill_id)
                critical_map[skill_id] = {
                    "skill_id": skill_id,
                    "name": skill["name"],
                    "category": skill["category"],
                    "domain": skill.get("domain", ""),
                    "criticality": weight,
                    "target_proficiency": target,
                    "required_by": 1,
                }
            else:
                existing["criticality"] = max(existing["criticality"], weight)
                existing["target_proficiency"] = max(existing["target_proficiency"], target)
                existing["required_by"] += 1

    critical_skills = sorted(
        critical_map.values(),
        key=lambda row: (-row["criticality"], -row["required_by"], row["name"]),
    )[:16]

    members: list[dict[str, Any]] = []
    skill_holders: dict[str, list[tuple[str, float]]] = {row["skill_id"]: [] for row in critical_skills}
    for employee in employees:
        parsed = normalizer.normalize_raw_skills(employee.raw_skills or "")
        base_by_skill = {item["skill_id"]: float(item["proficiency"]) for item in parsed["skills"]}
        employee_verifications = verifications_by_employee.get(employee.id, {})
        matrix: dict[str, dict[str, Any]] = {}
        for skill_id, base in base_by_skill.items():
            record = employee_verifications.get(skill_id)
            effective, badges = apply_verification(base, record)
            matrix[skill_id] = {
                "skill_id": skill_id,
                "name": normalizer.skills[skill_id]["name"] if skill_id in normalizer.skills else skill_id,
                "domain": normalizer.skill_domain(skill_id),
                "proficiency": round(base, 2),
                "effective_proficiency": round(effective, 2),
                "manager_rating": record.get("manager_rating") if record else None,
                "assessment_score": record.get("assessment_score") if record else None,
                "verification_badges": badges,
            }
        for record_skill_id, record in employee_verifications.items():
            if record_skill_id not in matrix and record_skill_id in normalizer.skills:
                base = base_by_skill.get(record_skill_id, 0.0)
                effective, badges = apply_verification(base, record)
                matrix[record_skill_id] = {
                    "skill_id": record_skill_id,
                    "name": normalizer.get_skill(record_skill_id)["name"],
                    "domain": normalizer.skill_domain(record_skill_id),
                    "proficiency": round(base, 2),
                    "effective_proficiency": round(effective, 2),
                    "manager_rating": record.get("manager_rating"),
                    "assessment_score": record.get("assessment_score"),
                    "verification_badges": badges,
                }
        for skill_id in skill_holders:
            effective = float(matrix.get(skill_id, {}).get("effective_proficiency", 0.0))
            if effective >= 3.0:
                skill_holders[skill_id].append((employee.name, effective))

        target_role = roles.get(employee.target_role_id) if employee.target_role_id else None
        readiness = None
        if target_role is not None:
            try:
                gap = gap_engine.compute(
                    _employee_data(employee),
                    _role_data(target_role),
                    normalized_skills=parsed["skills"],
                    verifications=employee_verifications,
                )
                readiness = gap["readiness_pct"]
            except Exception:
                readiness = None
        members.append(
            {
                "employee_id": employee.id,
                "code": employee.code,
                "name": employee.name,
                "email": employee.email,
                "current_role": employee.current_role,
                "department": employee.department,
                "target_role_title": target_role.title if target_role else None,
                "years_experience": employee.years_experience,
                "readiness_pct": readiness,
                "skills": matrix,
            }
        )

    spofs: list[dict[str, Any]] = []
    for skill in critical_skills:
        holders = skill_holders.get(skill["skill_id"], [])
        count = len(holders)
        if count <= 1:
            if count == 1:
                message = f"SPOF: Only 1 engineer has {skill['name']} >= 3 ({holders[0][0]})"
            else:
                message = f"Coverage gap: No engineer has {skill['name']} >= 3"
            spofs.append(
                {
                    "skill_id": skill["skill_id"],
                    "name": skill["name"],
                    "domain": skill["domain"],
                    "holders": count,
                    "threshold": 3,
                    "severity": "critical" if count == 0 else "warning",
                    "holders_names": [name for name, _ in holders],
                    "message": message,
                }
            )
        skill["holders_count"] = count
        skill["coverage_gap"] = count <= 1

    log_audit(
        db,
        current_user,
        "manager.team_analytics_view",
        "team",
        department or "all",
        {"team_size": len(members), "spof_count": len(spofs)},
        commit=True,
    )
    return {
        "department": department or "All departments",
        "team_size": len(members),
        "critical_skills": critical_skills,
        "members": members,
        "spofs": spofs,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


@router.put("/employees/{employee_id}/skills/{skill_id}", response_model=VerificationOut)
def endorse_skill(
    employee_id: int,
    skill_id: str,
    payload: EndorsementRequest,
    current_user: User = Depends(require_manager),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    employee = db.get(Employee, employee_id)
    if employee is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found")
    if current_user.role == "manager":
        own_department = manager_department(db, current_user)
        if own_department != employee.department:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Managers can only endorse direct reports in their department",
            )
    resolved = skill_id if skill_id in normalizer.skills else normalizer.normalize_name(skill_id)[0]
    if not resolved:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Skill not found in taxonomy")
    record = db.scalar(
        select(SkillVerification).where(
            SkillVerification.employee_id == employee.id,
            SkillVerification.skill_id == resolved,
        )
    )
    if record is None:
        record = SkillVerification(employee_id=employee.id, skill_id=resolved)
        db.add(record)
    previous = record.manager_rating
    record.manager_rating = payload.manager_rating
    record.manager_id = current_user.id
    record.verified_by = current_user.id
    record.note = payload.note.strip()
    log_audit(
        db,
        current_user,
        "manager.skill_endorsed",
        "employee_skill",
        f"{employee.id}:{resolved}",
        {
            "employee_id": employee.id,
            "skill_id": resolved,
            "previous_rating": previous,
            "new_rating": payload.manager_rating,
            "note": payload.note.strip(),
        },
    )
    db.commit()
    db.refresh(record)
    return serialize_verification(
        employee.id,
        resolved,
        {
            "self_rating": record.self_rating,
            "manager_rating": record.manager_rating,
            "assessment_score": record.assessment_score,
            "quiz_attempts": record.quiz_attempts,
            "note": record.note,
            "updated_at": record.updated_at,
        },
        normalizer,
        base_proficiency=base_proficiency(employee, resolved, normalizer),
    )
