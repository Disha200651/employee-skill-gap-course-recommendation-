from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import get_current_user, require_hr
from ..database import get_db
from ..domain import (
    build_preferred_skills,
    build_required_skills,
    create_skill_from_role,
    generate_unique_code,
    sanitize_code,
)
from ..ml.normalizer import SkillNormalizer
from ..ml.questionnaire import QuestionnaireCatalog
from ..models import Employee, JobRole, QuestionnaireResponse, User
from ..schemas import (
    QuestionnaireSubmit,
    RoleCreate,
    RoleOut,
    RoleQuestionnaireOut,
    RoleUpdate,
)

router = APIRouter(prefix="/roles", tags=["roles"])
normalizer = SkillNormalizer()
questionnaire_catalog = QuestionnaireCatalog(normalizer=normalizer)


def serialize_role(role: JobRole) -> dict[str, Any]:
    return {
        "id": role.id,
        "code": role.code,
        "title": role.title,
        "department": role.department,
        "seniority_level": role.seniority_level,
        "summary": role.summary,
        "required_skills": role.required_skills or [],
        "preferred_skills": role.preferred_skills or [],
        "created_at": role.created_at,
        "updated_at": role.updated_at,
    }


def _get_role(db: Session, role_id: int) -> JobRole:
    role = db.get(JobRole, role_id)
    if role is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job role not found")
    return role


@router.get("", response_model=list[RoleOut])
def list_roles(
    _current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    roles = db.scalars(select(JobRole).order_by(JobRole.id)).all()
    return [serialize_role(role) for role in roles]


@router.get("/{role_id}/questionnaire", response_model=RoleQuestionnaireOut)
def get_role_questionnaire(
    role_id: int,
    employee_id: int | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    role = _get_role(db, role_id)
    target_employee_id: int | None
    if current_user.role == "hr_manager":
        target_employee_id = employee_id
    else:
        if current_user.employee_id is None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No employee profile linked to this account")
        if employee_id is not None and employee_id != current_user.employee_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You can only view your own role questionnaire",
            )
        target_employee_id = current_user.employee_id

    saved: QuestionnaireResponse | None = None
    if target_employee_id is not None:
        saved = db.scalar(
            select(QuestionnaireResponse).where(
                QuestionnaireResponse.employee_id == target_employee_id,
                QuestionnaireResponse.role_id == role.id,
            )
        )
    base = questionnaire_catalog.for_role(serialize_role(role))
    return {
        **base,
        "answers": dict(saved.answers_json or {}) if saved else {},
        "weekly_study_hours": saved.weekly_study_hours if saved else None,
    }


@router.post("/questionnaire", response_model=RoleQuestionnaireOut)
def save_role_questionnaire(
    payload: QuestionnaireSubmit,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    role = _get_role(db, payload.role_id)
    employee = db.get(Employee, payload.employee_id)
    if employee is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found")
    if current_user.role != "hr_manager" and current_user.employee_id != employee.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only save answers for your own profile",
        )
    role_data = serialize_role(role)
    try:
        answers = questionnaire_catalog.validate_answers(role_data, payload.answers)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    saved = db.scalar(
        select(QuestionnaireResponse).where(
            QuestionnaireResponse.employee_id == employee.id,
            QuestionnaireResponse.role_id == role.id,
        )
    )
    if saved is None:
        saved = QuestionnaireResponse(
            employee_id=employee.id,
            role_id=role.id,
            answers_json=answers,
            weekly_study_hours=payload.weekly_study_hours,
            updated_by=current_user.id,
        )
        db.add(saved)
    else:
        saved.answers_json = answers
        saved.weekly_study_hours = payload.weekly_study_hours
        saved.updated_by = current_user.id
    db.commit()

    base = questionnaire_catalog.for_role(role_data)
    return {
        **base,
        "answers": answers,
        "weekly_study_hours": payload.weekly_study_hours,
    }


@router.get("/{role_id}", response_model=RoleOut)
def get_role(
    role_id: int,
    _current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return serialize_role(_get_role(db, role_id))


def _skill_creator(db: Session, actor: User, department: str | None):
    """Return a callback that adds unknown role skills to the taxonomy."""

    def create(raw_name: str) -> dict[str, Any] | None:
        return create_skill_from_role(
            db,
            normalizer,
            raw_name,
            domain=department or "",
            actor=actor,
        )

    return create


@router.post("", response_model=RoleOut, status_code=status.HTTP_201_CREATED)
def create_role(
    payload: RoleCreate,
    current_user: User = Depends(require_hr),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    creator = _skill_creator(db, current_user, payload.department)
    try:
        required = build_required_skills(payload.required_skills, normalizer, skill_creator=creator)
        preferred = build_preferred_skills(payload.preferred_skills, normalizer, skill_creator=creator)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    code = sanitize_code(payload.code) if payload.code else None
    if code is None:
        code = generate_unique_code(db, JobRole, "ROLE")
    elif db.scalar(select(JobRole.id).where(JobRole.code == code)) is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A role with this code already exists")

    role = JobRole(
        code=code,
        title=payload.title.strip(),
        department=payload.department.strip(),
        seniority_level=payload.seniority_level,
        summary=payload.summary.strip(),
        required_skills=required,
        preferred_skills=preferred,
    )
    db.add(role)
    db.commit()
    db.refresh(role)
    return serialize_role(role)


@router.put("/{role_id}", response_model=RoleOut)
def update_role(
    role_id: int,
    payload: RoleUpdate,
    current_user: User = Depends(require_hr),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    role = _get_role(db, role_id)
    data = payload.model_dump(exclude_unset=True)

    if "required_skills" in data and data["required_skills"] is not None:
        department = data.get("department") or role.department
        creator = _skill_creator(db, current_user, department)
        try:
            data["required_skills"] = build_required_skills(
                data["required_skills"], normalizer, skill_creator=creator
            )
        except ValueError as exc:
            db.rollback()
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    if "preferred_skills" in data and data["preferred_skills"] is not None:
        department = data.get("department") or role.department
        creator = _skill_creator(db, current_user, department)
        try:
            data["preferred_skills"] = build_preferred_skills(
                data["preferred_skills"], normalizer, skill_creator=creator
            )
        except ValueError as exc:
            db.rollback()
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    for field in ("title", "department", "summary"):
        if field in data and isinstance(data[field], str):
            data[field] = data[field].strip()
    for field, value in data.items():
        if value is not None:
            setattr(role, field, value)

    db.commit()
    db.refresh(role)
    return serialize_role(role)
