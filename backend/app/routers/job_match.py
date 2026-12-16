"""Job-fit recommendation endpoint based on profile, resume, and details."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..access import can_access_employee
from ..auth import get_current_user
from ..database import get_db
from ..ml.gap_engine import GapEngine
from ..ml.normalizer import SkillNormalizer
from ..ml.resume_parser import (
    MAX_RESUME_BYTES,
    ResumeParseError,
    extract_text_from_file,
    parse_resume_text,
)
from ..ml.role_matcher import recommend_roles
from ..models import Employee, JobRole, SkillVerification, User
from ..schemas import JobMatchOut

router = APIRouter(prefix="/job-match", tags=["job-match"])
normalizer = SkillNormalizer()
gap_engine = GapEngine(normalizer)


@router.post("/recommend", response_model=JobMatchOut)
async def recommend_jobs(
    employee_id: int | None = Form(default=None, gt=0),
    top_k: int = Form(default=5, ge=1, le=20),
    file: UploadFile | None = File(default=None),
    text: str | None = Form(default=None),
    current_role: str | None = Form(default=None, max_length=120),
    department: str | None = Form(default=None, max_length=120),
    years_experience: float | None = Form(default=None, ge=0, le=60),
    qualifications: str | None = Form(default=None, max_length=400),
    raw_skills: str | None = Form(default=None, max_length=5000),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    target_id = employee_id if employee_id is not None else current_user.employee_id
    if target_id is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="No employee profile is linked to this account.",
        )
    employee = db.get(Employee, target_id)
    if employee is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found")
    if not can_access_employee(db, current_user, employee):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot get job recommendations for this employee",
        )

    profile: dict[str, Any] = {
        "id": employee.id,
        "code": employee.code,
        "name": employee.name,
        "current_role": current_role if current_role is not None else employee.current_role,
        "department": department if department is not None else employee.department,
        "years_experience": (
            years_experience if years_experience is not None else employee.years_experience
        ),
        "qualifications": (
            qualifications if qualifications is not None else employee.qualifications
        ),
        "raw_skills": raw_skills if raw_skills is not None else employee.raw_skills,
    }

    resume_used = False
    resume_source: str | None = None
    resume_text = ""
    resume_skills: list[dict[str, Any]] = []
    resume_warnings: list[str] = []
    try:
        if file is not None and file.filename:
            content = await file.read(MAX_RESUME_BYTES + 1)
            resume_text = extract_text_from_file(file.filename, content)
            parsed = parse_resume_text(resume_text, normalizer, source_name=file.filename)
            resume_used = True
            resume_source = file.filename
            resume_skills = list(parsed.get("skills", []))
            resume_warnings = list(parsed.get("warnings", []))
        elif text is not None and text.strip():
            resume_text = text
            parsed = parse_resume_text(text, normalizer, source_name="pasted text")
            resume_used = True
            resume_source = "pasted text"
            resume_skills = list(parsed.get("skills", []))
            resume_warnings = list(parsed.get("warnings", []))
    except ResumeParseError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    profile_parsed = normalizer.normalize_raw_skills(profile.get("raw_skills") or "")
    if not profile_parsed["skills"] and not resume_skills and not resume_text.strip():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Add at least one skill or upload your resume so SkillLens can recommend job roles.",
        )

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
    if not roles:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No job roles available")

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

    result = recommend_roles(
        profile,
        roles,
        normalizer=normalizer,
        gap_engine=gap_engine,
        resume_skills=resume_skills,
        resume_text=resume_text,
        resume_source=resume_source,
        resume_used=resume_used,
        resume_warnings=resume_warnings,
        verifications=verifications,
        top_k=top_k,
    )
    result.pop("skill_sources", None)
    return {
        "employee_id": employee.id,
        "employee_name": employee.name,
        "current_role": str(profile["current_role"] or ""),
        "years_experience": float(profile["years_experience"] or 0.0),
        **result,
    }
