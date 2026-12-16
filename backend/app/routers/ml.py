"""K-Means learner segmentation endpoint."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import log_audit
from ..auth import get_current_user
from ..database import get_db
from ..ml.clustering import cluster_employees
from ..ml.gap_engine import GapEngine
from ..ml.normalizer import SkillNormalizer
from ..models import Employee, JobRole, SkillVerification, User
from ..schemas import ClustersOut

router = APIRouter(prefix="/ml", tags=["ml-segmentation"])
normalizer = SkillNormalizer()
gap_engine = GapEngine(normalizer)


@router.get("/clusters", response_model=ClustersOut)
def clusters(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    employees = [
        {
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
        for employee in db.scalars(select(Employee).order_by(Employee.id)).all()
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
    verifications: dict[int, dict[str, dict[str, Any]]] = {}
    for record in db.scalars(select(SkillVerification)).all():
        verifications.setdefault(record.employee_id, {})[record.skill_id] = {
            "self_rating": record.self_rating,
            "manager_rating": record.manager_rating,
            "assessment_score": record.assessment_score,
            "quiz_attempts": record.quiz_attempts,
            "note": record.note,
        }
    payload = cluster_employees(
        employees, roles, normalizer, gap_engine, verifications_by_employee=verifications
    )
    log_audit(
        db,
        current_user,
        "ml.clusters_view",
        "clusters",
        str(payload.get("k", "")),
        {"n_employees": payload.get("n_employees", 0)},
        commit=True,
    )
    return payload
