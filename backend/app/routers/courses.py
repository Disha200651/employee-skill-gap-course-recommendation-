from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..access import can_access_employee
from ..audit import log_audit
from ..auth import get_current_user, require_hr
from ..database import get_db
from ..domain import build_course_targets, generate_unique_code, sanitize_code
from ..ml.normalizer import SkillNormalizer
from ..models import Course, CourseInteraction, Employee, User
from ..schemas import (
    CourseCreate,
    CourseFeedbackRequest,
    CourseInteractionOut,
    CourseOut,
    CourseUpdate,
)

router = APIRouter(prefix="/courses", tags=["courses"])
normalizer = SkillNormalizer()


def serialize_course(course: Course) -> dict[str, Any]:
    return {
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
        "created_at": course.created_at,
        "updated_at": course.updated_at,
    }


def _clean_list(values: list[str] | None) -> list[str]:
    cleaned: list[str] = []
    for value in values or []:
        text = str(value).strip()
        if text and text not in cleaned:
            cleaned.append(text)
    return cleaned


def _get_course(db: Session, course_id: int) -> Course:
    course = db.get(Course, course_id)
    if course is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Course not found")
    return course


@router.get("", response_model=list[CourseOut])
def list_courses(
    _current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    courses = db.scalars(select(Course).order_by(Course.id)).all()
    return [serialize_course(course) for course in courses]


def _interaction_out(row: CourseInteraction, course: Course | None) -> dict[str, Any]:
    return {
        "id": row.id,
        "employee_id": row.employee_id,
        "course_id": row.course_id,
        "course_code": course.code if course else "",
        "course_title": course.title if course else "",
        "status": row.status,
        "rating": row.rating,
        "skill_boost": row.skill_boost_json or {},
        "updated_at": row.updated_at,
    }


@router.get("/interactions", response_model=list[CourseInteractionOut])
def list_course_interactions(
    employee_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    employee = db.get(Employee, employee_id)
    if employee is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found")
    if not can_access_employee(db, current_user, employee):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot view course feedback for this employee",
        )
    rows = db.scalars(
        select(CourseInteraction).where(CourseInteraction.employee_id == employee.id).order_by(CourseInteraction.id)
    ).all()
    courses = {course.id: course for course in db.scalars(select(Course)).all()}
    return [_interaction_out(row, courses.get(row.course_id)) for row in rows]


@router.post("/{course_id}/feedback", response_model=CourseInteractionOut)
def course_feedback(
    course_id: int,
    payload: CourseFeedbackRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    course = _get_course(db, course_id)
    employee = db.get(Employee, payload.employee_id)
    if employee is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found")
    if not can_access_employee(db, current_user, employee):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot submit feedback for this employee",
        )
    canonical_boost: dict[str, float] = {}
    for key, value in (payload.skill_boost or {}).items():
        text = str(key).strip()
        resolved = text if text in normalizer.skills else normalizer.normalize_name(text)[0]
        if not resolved:
            continue
        canonical_boost[resolved] = round(max(1.0, min(5.0, float(value))), 2)

    if canonical_boost and payload.status == "completed":
        parsed = normalizer.normalize_raw_skills(employee.raw_skills or "")
        skill_map = {item["skill_id"]: float(item["proficiency"]) for item in parsed["skills"]}
        for skill_id, level in canonical_boost.items():
            skill_map[skill_id] = max(skill_map.get(skill_id, 0.0), level)
        employee.raw_skills = "; ".join(
            f"{normalizer.get_skill(skill_id)['name']}:{round(level, 2):g}"
            for skill_id, level in sorted(skill_map.items(), key=lambda pair: (-pair[1], pair[0]))
        )

    row = db.scalar(
        select(CourseInteraction).where(
            CourseInteraction.employee_id == employee.id,
            CourseInteraction.course_id == course.id,
        )
    )
    if row is None:
        row = CourseInteraction(employee_id=employee.id, course_id=course.id)
        db.add(row)
    row.status = payload.status
    if payload.rating is not None:
        row.rating = payload.rating
    if canonical_boost:
        row.skill_boost_json = canonical_boost
    log_audit(
        db,
        current_user,
        "course.feedback_submit",
        "course_interaction",
        f"{employee.id}:{course.code}",
        {
            "employee_id": employee.id,
            "course_id": course.id,
            "status": payload.status,
            "rating": payload.rating,
            "skill_boost": canonical_boost,
        },
    )
    db.commit()
    db.refresh(row)
    return _interaction_out(row, course)


@router.get("/{course_id}", response_model=CourseOut)
def get_course(
    course_id: int,
    _current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return serialize_course(_get_course(db, course_id))


@router.post("", response_model=CourseOut, status_code=status.HTTP_201_CREATED)
def create_course(
    payload: CourseCreate,
    _current_user: User = Depends(require_hr),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        targets = build_course_targets(payload.target_skills, normalizer)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    code = sanitize_code(payload.code) if payload.code else None
    if code is None:
        code = generate_unique_code(db, Course, "CRS")
    elif db.scalar(select(Course.id).where(Course.code == code)) is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A course with this code already exists")

    course = Course(
        code=code,
        title=payload.title.strip(),
        provider=payload.provider.strip(),
        level=payload.level,
        duration_hours=payload.duration_hours,
        target_skills=targets,
        skill_tags=_clean_list(payload.skill_tags),
        syllabus_keywords=_clean_list(payload.syllabus_keywords),
        description=payload.description.strip(),
        rating=payload.rating,
        url=payload.url,
    )
    db.add(course)
    db.commit()
    db.refresh(course)
    return serialize_course(course)


@router.put("/{course_id}", response_model=CourseOut)
def update_course(
    course_id: int,
    payload: CourseUpdate,
    _current_user: User = Depends(require_hr),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    course = _get_course(db, course_id)
    data = payload.model_dump(exclude_unset=True)

    if "target_skills" in data and data["target_skills"] is not None:
        try:
            data["target_skills"] = build_course_targets(data["target_skills"], normalizer)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    for field in ("skill_tags", "syllabus_keywords"):
        if field in data and data[field] is not None:
            data[field] = _clean_list(data[field])
    for field in ("title", "provider", "description"):
        if field in data and isinstance(data[field], str):
            data[field] = data[field].strip()
    if "url" in data and data["url"] is not None:
        data["url"] = data["url"].strip() or None

    for field, value in data.items():
        if value is not None or field == "url":
            setattr(course, field, value)

    db.commit()
    db.refresh(course)
    return serialize_course(course)
