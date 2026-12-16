"""Career path simulator endpoint."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..access import can_access_employee
from ..audit import log_audit
from ..auth import get_current_user
from ..database import get_db
from ..ml.career_simulator import simulate_career_path
from ..ml.gap_engine import GapEngine
from ..ml.normalizer import SkillNormalizer
from ..models import Course, Employee, JobRole, SkillVerification, User
from ..schemas import CareerPathOut, CareerPathRequest

router = APIRouter(prefix="/simulator", tags=["simulator"])
normalizer = SkillNormalizer()
gap_engine = GapEngine(normalizer)


@router.post("/career-path", response_model=CareerPathOut)
def career_path(
    payload: CareerPathRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    employee = db.get(Employee, payload.employee_id)
    if employee is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found")
    if not can_access_employee(db, current_user, employee):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot simulate career paths for this employee",
        )
    employees = [
        {
            "id": item.id,
            "code": item.code,
            "name": item.name,
            "current_role": item.current_role,
            "department": item.department,
            "years_experience": item.years_experience,
            "qualifications": item.qualifications,
            "raw_skills": item.raw_skills,
            "target_role_id": item.target_role_id,
        }
        for item in db.scalars(select(Employee).order_by(Employee.id)).all()
    ]
    roles = [
        {
            "id": role.id,
            "code": role.code,
            "title": role.title,
            "department": role.department,
            "seniority_level": role.seniority_level,
            "summary": role.summary,
            "required_skills": role.required_skills or [],
            "preferred_skills": role.preferred_skills or [],
        }
        for role in db.scalars(select(JobRole).order_by(JobRole.id)).all()
    ]
    courses = [
        {
            "id": course.id,
            "code": course.code,
            "title": course.title,
            "provider": course.provider,
            "level": course.level,
            "duration_hours": course.duration_hours,
            "target_skills": course.target_skills or [],
            "rating": course.rating,
        }
        for course in db.scalars(select(Course).order_by(Course.id)).all()
    ]
    verifications = {
        record.skill_id: {
            "self_rating": record.self_rating,
            "manager_rating": record.manager_rating,
            "assessment_score": record.assessment_score,
            "quiz_attempts": record.quiz_attempts,
            "note": record.note,
        }
        for record in db.scalars(
            select(SkillVerification).where(SkillVerification.employee_id == employee.id)
        ).all()
    }
    employee_data = {
        "id": employee.id,
        "code": employee.code,
        "name": employee.name,
        "current_role": employee.current_role,
        "department": employee.department,
        "years_experience": employee.years_experience,
        "qualifications": employee.qualifications,
        "raw_skills": employee.raw_skills,
        "target_role_id": employee.target_role_id,
    }
    result = simulate_career_path(
        employee_data,
        employees,
        roles,
        courses,
        selected_course_ids=payload.course_ids,
        weekly_study_hours=payload.weekly_study_hours,
        normalizer=normalizer,
        gap_engine=gap_engine,
        verifications=verifications,
    )
    log_audit(
        db,
        current_user,
        "simulator.career_path_run",
        "employee",
        employee.code,
        {"employee_id": employee.id, "course_ids": payload.course_ids},
        commit=True,
    )
    return result
