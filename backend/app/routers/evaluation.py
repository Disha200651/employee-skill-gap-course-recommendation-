from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import log_audit
from ..auth import require_hr
from ..config import DATA_DIR
from ..database import get_db
from ..ml.evaluator import run_benchmark
from ..ml.normalizer import SkillNormalizer
from ..models import Course, CourseInteraction, Employee, JobRole, User
from ..schemas import EvaluationMetricsOut

router = APIRouter(prefix="/evaluation", tags=["evaluation"])
normalizer = SkillNormalizer()


@router.get("/metrics", response_model=EvaluationMetricsOut)
def evaluation_metrics(
    _current_user: User = Depends(require_hr),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    benchmark_path = DATA_DIR / "evaluation_cases.json"
    try:
        payload = json.loads(benchmark_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Evaluation benchmark file is missing or invalid",
        ) from exc

    employees = [
        {
            "code": employee.code,
            "name": employee.name,
            "current_role": employee.current_role,
            "qualifications": employee.qualifications,
            "raw_skills": employee.raw_skills,
            "years_experience": employee.years_experience,
        }
        for employee in db.scalars(select(Employee).order_by(Employee.id)).all()
    ]
    roles = [
        {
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
            "skill_tags": course.skill_tags or [],
            "syllabus_keywords": course.syllabus_keywords or [],
            "description": course.description,
            "rating": course.rating,
            "url": course.url,
        }
        for course in db.scalars(select(Course).order_by(Course.id)).all()
    ]

    employees_by_id = {item.id: item for item in db.scalars(select(Employee)).all()}
    courses_by_id = {item.id: item for item in db.scalars(select(Course)).all()}
    interaction_records = [
        {
            "employee_code": employees_by_id[row.employee_id].code if row.employee_id in employees_by_id else "",
            "employee_id": row.employee_id,
            "course_code": courses_by_id[row.course_id].code if row.course_id in courses_by_id else "",
            "course_id": row.course_id,
            "status": row.status,
            "rating": row.rating,
        }
        for row in db.scalars(select(CourseInteraction).order_by(CourseInteraction.id)).all()
    ]
    log_audit(
        db,
        _current_user,
        "hr.evaluation_metrics_view",
        "benchmark",
        str(payload.get("benchmark_version", "1.0")),
        {"interaction_count": len(interaction_records)},
        commit=True,
    )
    try:
        return run_benchmark(
            employees=employees,
            roles=roles,
            courses=courses,
            cases=payload.get("cases", []),
            normalizer=normalizer,
            benchmark_version=str(payload.get("benchmark_version", "1.0")),
            interactions=interaction_records,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
