"""Skill verification, manager endorsements, and quick skill check quizzes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..access import base_proficiency, can_access_employee
from ..audit import log_audit
from ..auth import get_current_user
from ..database import get_db
from ..ml.normalizer import SkillNormalizer
from ..ml.proficiency import (
    build_skill_quiz,
    grade_skill_quiz,
    serialize_verification,
)
from ..models import Employee, SkillVerification, User
from ..schemas import (
    QuizResultOut,
    QuizSubmitRequest,
    SkillQuizOut,
    VerificationOut,
    VerificationUpdate,
)

router = APIRouter(prefix="/skills", tags=["skill-verification"])
normalizer = SkillNormalizer()


def _record_to_dict(record: SkillVerification) -> dict[str, Any]:
    return {
        "self_rating": record.self_rating,
        "manager_rating": record.manager_rating,
        "assessment_score": record.assessment_score,
        "quiz_attempts": record.quiz_attempts,
        "note": record.note,
        "updated_at": record.updated_at,
    }


def _get_employee(db: Session, employee_id: int) -> Employee:
    employee = db.get(Employee, employee_id)
    if employee is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found")
    return employee


def _resolve_skill(skill_id_or_name: str) -> str:
    text = str(skill_id_or_name or "").strip()
    if text in normalizer.skills:
        return text
    resolved, _method, _score = normalizer.normalize_name(text)
    if not resolved:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Skill not found in taxonomy")
    return resolved


@router.get("/verifications", response_model=list[VerificationOut])
def list_verifications(
    employee_id: int = Query(gt=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    employee = _get_employee(db, employee_id)
    if not can_access_employee(db, current_user, employee):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot view skill verifications for this employee",
        )
    rows = db.scalars(
        select(SkillVerification).where(SkillVerification.employee_id == employee.id)
    ).all()
    parsed = normalizer.normalize_raw_skills(employee.raw_skills or "")
    base_by_skill = {item["skill_id"]: float(item["proficiency"]) for item in parsed["skills"]}
    return [
        serialize_verification(
            employee.id,
            row.skill_id,
            _record_to_dict(row),
            normalizer,
            base_proficiency=base_by_skill.get(row.skill_id, row.self_rating or 0.0),
        )
        for row in rows
    ]


@router.post("/verifications", response_model=VerificationOut)
def upsert_verification(
    payload: VerificationUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    employee = _get_employee(db, payload.employee_id)
    if not can_access_employee(db, current_user, employee):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot update skill verifications for this employee",
        )
    if payload.manager_rating is not None and current_user.role not in {"manager", "hr_manager"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only managers or HR can set a manager rating",
        )
    skill_id = _resolve_skill(payload.skill_id)
    record = db.scalar(
        select(SkillVerification).where(
            SkillVerification.employee_id == employee.id,
            SkillVerification.skill_id == skill_id,
        )
    )
    if record is None:
        record = SkillVerification(employee_id=employee.id, skill_id=skill_id)
        db.add(record)
    if payload.self_rating is not None:
        record.self_rating = payload.self_rating
    if payload.manager_rating is not None:
        record.manager_rating = payload.manager_rating
        record.manager_id = current_user.id
    if payload.assessment_score is not None:
        record.assessment_score = max(float(record.assessment_score or 0.0), payload.assessment_score)
    if payload.note:
        record.note = payload.note.strip()
    record.verified_by = current_user.id
    log_audit(
        db,
        current_user,
        "skill.verification_update",
        "employee_skill",
        f"{employee.id}:{skill_id}",
        {
            "employee_id": employee.id,
            "skill_id": skill_id,
            "self_rating": payload.self_rating,
            "manager_rating": payload.manager_rating,
            "assessment_score": payload.assessment_score,
        },
    )
    db.commit()
    db.refresh(record)
    return serialize_verification(
        employee.id,
        skill_id,
        _record_to_dict(record),
        normalizer,
        base_proficiency=base_proficiency(employee, skill_id, normalizer),
    )


@router.get("/{skill_id}/quiz", response_model=SkillQuizOut)
def get_skill_quiz(
    skill_id: str,
    _current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    resolved = _resolve_skill(skill_id)
    return build_skill_quiz(resolved, normalizer)


@router.post("/{skill_id}/quiz/submit", response_model=QuizResultOut)
def submit_skill_quiz(
    skill_id: str,
    payload: QuizSubmitRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    resolved = _resolve_skill(skill_id)
    employee = _get_employee(db, payload.employee_id)
    if not can_access_employee(db, current_user, employee):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot submit a quiz for this employee",
        )
    graded = grade_skill_quiz(resolved, payload.answers, normalizer)
    record = db.scalar(
        select(SkillVerification).where(
            SkillVerification.employee_id == employee.id,
            SkillVerification.skill_id == resolved,
        )
    )
    if record is None:
        record = SkillVerification(employee_id=employee.id, skill_id=resolved)
        db.add(record)
    record.quiz_attempts = int(record.quiz_attempts or 0) + 1
    record.assessment_score = max(float(record.assessment_score or 0.0), float(graded["score"]))
    if payload.self_rating is not None:
        record.self_rating = payload.self_rating
    record.verified_by = current_user.id
    log_audit(
        db,
        current_user,
        "skill.quiz_submit",
        "employee_skill",
        f"{employee.id}:{resolved}",
        {"employee_id": employee.id, "skill_id": resolved, "score": graded["score"]},
    )
    db.commit()
    db.refresh(record)
    base = base_proficiency(employee, resolved, normalizer)
    if payload.self_rating is not None:
        base = max(base, payload.self_rating) if base > 0 else payload.self_rating
    verification = serialize_verification(
        employee.id,
        resolved,
        _record_to_dict(record),
        normalizer,
        base_proficiency=base,
    )
    return {**graded, "verification": verification}
