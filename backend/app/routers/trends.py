"""Role skill demand and trend endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import get_current_user
from ..database import get_db
from ..ml.gap_engine import GapEngine
from ..ml.normalizer import SkillNormalizer
from ..models import Employee, JobRole, QuestionnaireResponse, SkillVerification, User
from ..schemas import RoleTrendsOut

router = APIRouter(prefix="/trends", tags=["trends"])
normalizer = SkillNormalizer()
gap_engine = GapEngine(normalizer)


def _role_payload(role: JobRole) -> dict[str, Any]:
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


@router.get("/roles/{role_id}", response_model=RoleTrendsOut)
def role_trends(
    role_id: int,
    employee_id: int | None = Query(default=None, gt=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    role = db.get(JobRole, role_id)
    if role is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job role not found")
    role_data = _role_payload(role)
    if employee_id is None:
        return gap_engine.trend_catalog.build_role_trends(role_data)

    employee = db.get(Employee, employee_id)
    if employee is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found")
    if current_user.role != "hr_manager" and current_user.employee_id != employee.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only view trends for your own profile",
        )
    parsed = normalizer.normalize_raw_skills(employee.raw_skills or "")
    stored = db.scalar(
        select(QuestionnaireResponse).where(
            QuestionnaireResponse.employee_id == employee.id,
            QuestionnaireResponse.role_id == role.id,
        )
    )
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
    verification_rows = db.scalars(
        select(SkillVerification).where(SkillVerification.employee_id == employee.id)
    ).all()
    verifications = {
        row.skill_id: {
            "self_rating": row.self_rating,
            "manager_rating": row.manager_rating,
            "assessment_score": row.assessment_score,
            "quiz_attempts": row.quiz_attempts,
            "note": row.note,
        }
        for row in verification_rows
    }
    result = gap_engine.compute(
        employee_data,
        role_data,
        normalized_skills=parsed["skills"],
        unmatched_skills=parsed["unmatched_skills"],
        answers=stored.answers_json if stored else None,
        weekly_study_hours=stored.weekly_study_hours if stored else None,
        verifications=verifications,
    )
    return result["trends"]
