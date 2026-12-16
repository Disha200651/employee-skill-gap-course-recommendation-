from __future__ import annotations

import re
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import log_audit
from ..auth import get_current_user, require_hr
from ..database import get_db
from ..ml.gap_engine import GapEngine
from ..ml.normalizer import (
    DOMAIN_BY_CATEGORY,
    SkillNormalizer,
    category_to_domain,
    clean_text,
    is_custom_skill,
    register_custom_skill,
)
from ..ml.recommender import CourseRecommender
from ..models import (
    AnalysisRun,
    Course,
    CourseInteraction,
    CustomSkill,
    Employee,
    JobRole,
    QuestionnaireResponse,
    SkillVerification,
    User,
)
from ..schemas import (
    GapAnalysisOut,
    GapComputeRequest,
    SkillCreate,
    SkillNormalizationOut,
    SkillNormalizeRequest,
    TaxonomyOut,
    TaxonomySkillOut,
)

router = APIRouter(tags=["gap-analysis"])
normalizer = SkillNormalizer()
gap_engine = GapEngine(normalizer)
recommender = CourseRecommender(normalizer)


def _employee_payload(employee: Employee) -> dict[str, Any]:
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


def _course_payload(course: Course) -> dict[str, Any]:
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
    }


def verification_map(db: Session, employee_id: int) -> dict[str, dict[str, Any]]:
    records = db.scalars(
        select(SkillVerification).where(SkillVerification.employee_id == employee_id)
    ).all()
    return {
        record.skill_id: {
            "self_rating": record.self_rating,
            "manager_rating": record.manager_rating,
            "assessment_score": record.assessment_score,
            "quiz_attempts": record.quiz_attempts,
            "note": record.note,
            "updated_at": record.updated_at,
        }
        for record in records
    }


def interaction_payloads(db: Session, employee_id: int) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(CourseInteraction).where(CourseInteraction.employee_id == employee_id).order_by(CourseInteraction.id)
    ).all()
    courses = {course.id: course for course in db.scalars(select(Course)).all()}
    return [
        {
            "id": row.id,
            "employee_id": row.employee_id,
            "course_id": row.course_id,
            "course_code": courses[row.course_id].code if row.course_id in courses else "",
            "course_title": courses[row.course_id].title if row.course_id in courses else "",
            "status": row.status,
            "rating": row.rating,
            "skill_boost": row.skill_boost_json or {},
            "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        }
        for row in rows
    ]


def all_interaction_records(db: Session) -> list[dict[str, Any]]:
    rows = db.scalars(select(CourseInteraction).order_by(CourseInteraction.id)).all()
    employees = {item.id: item for item in db.scalars(select(Employee)).all()}
    courses = {item.id: item for item in db.scalars(select(Course)).all()}
    records: list[dict[str, Any]] = []
    for row in rows:
        records.append(
            {
                "employee_code": employees[row.employee_id].code if row.employee_id in employees else "",
                "employee_id": row.employee_id,
                "course_code": courses[row.course_id].code if row.course_id in courses else "",
                "course_id": row.course_id,
                "status": row.status,
                "rating": row.rating,
            }
        )
    return records


@router.post("/skills/normalize", response_model=SkillNormalizationOut)
def normalize_skills(
    payload: SkillNormalizeRequest,
    _current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return normalizer.normalize_raw_skills(payload.raw_skills)


@router.get("/skills/taxonomy", response_model=TaxonomyOut)
def get_skill_taxonomy(
    _current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return {
        "categories": normalizer.categories,
        "domains": normalizer.domains,
        "skills": [
            {
                "id": skill["id"],
                "name": skill["name"],
                "category": skill["category"],
                "domain": skill.get("domain", ""),
                "prerequisite_skill_ids": skill.get("prerequisite_skill_ids", []),
                "aliases": skill.get("aliases", []),
                "is_custom": is_custom_skill(skill["id"]),
            }
            for skill in normalizer.skills.values()
        ],
    }


def _skill_slug(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug[:60] or "skill"


@router.post("/skills", response_model=TaxonomySkillOut, status_code=status.HTTP_201_CREATED)
def create_skill(
    payload: SkillCreate,
    current_user: User = Depends(require_hr),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Add a custom skill to the taxonomy so roles, courses, and profiles can use it."""
    name = " ".join(payload.name.split())
    category = " ".join(payload.category.split())
    aliases: list[str] = []
    seen = {clean_text(name)}
    for raw_alias in payload.aliases:
        alias = " ".join(str(raw_alias).split())
        cleaned = clean_text(alias)
        if not cleaned or cleaned in seen:
            continue
        seen.add(cleaned)
        aliases.append(alias)

    existing = normalizer.alias_lookup.get(clean_text(name))
    if existing:
        existing_name = normalizer.skills[existing]["name"]
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Skill '{existing_name}' already exists in the taxonomy",
        )
    for alias in aliases:
        existing = normalizer.alias_lookup.get(clean_text(alias))
        if existing:
            existing_name = normalizer.skills[existing]["name"]
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Alias '{alias}' is already used by skill '{existing_name}'",
            )

    domain = " ".join((payload.domain or "").split())
    if not domain:
        domain = DOMAIN_BY_CATEGORY.get(category) or category

    base_id = _skill_slug(name)
    skill_id = base_id
    suffix = 2
    while (
        skill_id in normalizer.skills
        or db.scalar(select(CustomSkill.id).where(CustomSkill.skill_id == skill_id)) is not None
    ):
        skill_id = f"{base_id}-{suffix}"
        suffix += 1

    row = CustomSkill(
        skill_id=skill_id,
        name=name,
        category=category,
        domain=domain,
        aliases_json=aliases,
        created_by=current_user.id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)

    register_custom_skill(
        {
            "id": skill_id,
            "name": name,
            "category": category,
            "domain": domain,
            "prerequisite_skill_ids": [],
            "aliases": aliases,
        }
    )
    log_audit(
        db,
        current_user,
        "skill.create",
        "skill",
        skill_id,
        {"name": name, "category": category, "domain": domain, "aliases": aliases},
        commit=True,
    )
    return {
        "id": skill_id,
        "name": name,
        "category": category,
        "domain": domain,
        "prerequisite_skill_ids": [],
        "aliases": aliases,
        "is_custom": True,
    }


@router.post("/gap-analysis/compute", response_model=GapAnalysisOut)
def compute_gap_analysis(
    payload: GapComputeRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    employee = db.get(Employee, payload.employee_id)
    if employee is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found")
    if current_user.role != "hr_manager" and current_user.employee_id != employee.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only compute gap analysis for your own profile",
        )

    target_role_id = payload.target_role_id or employee.target_role_id
    if target_role_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No target role selected. Choose a target role before running the analysis.",
        )
    role = db.get(JobRole, target_role_id)
    if role is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target role not found")

    parsed = normalizer.normalize_raw_skills(employee.raw_skills or "")
    employee_data = _employee_payload(employee)
    role_data = _role_payload(role)

    stored = db.scalar(
        select(QuestionnaireResponse).where(
            QuestionnaireResponse.employee_id == employee.id,
            QuestionnaireResponse.role_id == role.id,
        )
    )
    submitted = payload.answers is not None or payload.weekly_study_hours is not None
    if submitted:
        answers_in: dict[str, str] | None = (
            payload.answers
            if payload.answers is not None
            else (dict(stored.answers_json or {}) if stored else {})
        )
        weekly_in = (
            payload.weekly_study_hours
            if payload.weekly_study_hours is not None
            else (stored.weekly_study_hours if stored else None)
        )
        answers_source = "request" if payload.answers is not None else ("saved" if stored else "none")
        hours_source = (
            "request"
            if payload.weekly_study_hours is not None
            else ("saved" if stored and stored.weekly_study_hours is not None else "default")
        )
    else:
        answers_in = dict(stored.answers_json or {}) if stored else None
        weekly_in = stored.weekly_study_hours if stored else None
        answers_source = "saved" if stored else "none"
        hours_source = "saved" if stored and stored.weekly_study_hours is not None else "default"

    try:
        validated_answers = gap_engine.questionnaire_catalog.validate_answers(role_data, answers_in)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    verifications = verification_map(db, employee.id)
    gap_result = gap_engine.compute(
        employee_data,
        role_data,
        normalized_skills=parsed["skills"],
        unmatched_skills=parsed["unmatched_skills"],
        answers=validated_answers,
        weekly_study_hours=weekly_in,
        verifications=verifications,
    )
    gap_result["calibration"]["answers_source"] = answers_source
    gap_result["calibration"]["weekly_hours_source"] = hours_source

    courses = db.scalars(select(Course).order_by(Course.id)).all()
    course_payloads = [_course_payload(course) for course in courses]
    interaction_records = all_interaction_records(db)
    recommendations = recommender.recommend(
        employee_data,
        role_data,
        gap_result=gap_result,
        top_k=payload.top_k,
        courses=course_payloads,
        interactions=interaction_records,
    )
    paced_plan = recommender.build_course_plan(
        recommendations,
        gap_result.get("learning_path", []),
        gap_result.get("calibration", {}).get("weekly_study_hours"),
    )

    result: dict[str, Any] = {
        "analysis_id": None,
        **gap_result,
        "paced_course_plan": paced_plan,
        "interactions": interaction_payloads(db, employee.id),
        "recommendations": recommendations,
    }

    if payload.persist:
        if submitted:
            if stored is None:
                stored = QuestionnaireResponse(
                    employee_id=employee.id,
                    role_id=role.id,
                    answers_json=validated_answers,
                    weekly_study_hours=weekly_in,
                    updated_by=current_user.id,
                )
                db.add(stored)
            else:
                stored.answers_json = validated_answers
                stored.weekly_study_hours = weekly_in
                stored.updated_by = current_user.id

        run = AnalysisRun(
            employee_id=employee.id,
            target_role_id=role.id,
            created_by=current_user.id,
            readiness_pct=gap_result["readiness_pct"],
            gap_score=gap_result["gap_score"],
            cosine_similarity=gap_result["cosine_similarity"],
            matched_count=gap_result["stats"]["matched_count"],
            gap_count=gap_result["stats"]["gap_count"],
            result_json={},
        )
        db.add(run)
        db.flush()
        result["analysis_id"] = run.id
        run.result_json = result
        db.commit()

    return result
