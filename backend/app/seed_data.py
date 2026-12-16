"""Seed the database from the bundled CSV datasets and create demo accounts."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .auth import hash_password
from .config import DATA_DIR
from .domain import build_course_targets, build_preferred_skills, normalize_required_text, split_field
from .ml.normalizer import SkillNormalizer
from .models import (
    Course,
    CourseInteraction,
    Employee,
    JobRole,
    ManagerProfile,
    User,
)

DEMO_HR_EMAIL = "hr.manager@example.com"
DEMO_HR_PASSWORD = "HRManager@123"
DEMO_EMPLOYEE_PASSWORD = "Employee@123"
DEMO_MANAGER_EMAIL = "engineering.manager@example.com"
DEMO_MANAGER_PASSWORD = "Manager@123"
DEMO_MANAGER_DEPARTMENT = "Engineering"


def _read_csv(name: str) -> list[dict[str, str]]:
    path = DATA_DIR / name
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        return [
            {(key or "").strip(): (value or "").strip() for key, value in row.items()}
            for row in reader
        ]


def _count(db: Session, model: Any) -> int:
    return int(db.scalar(select(func.count()).select_from(model)) or 0)


def seed_database(db: Session, normalizer: SkillNormalizer | None = None) -> None:
    """Populate roles, courses, employees, and demo users when tables are empty."""
    normalizer = normalizer or SkillNormalizer()

    if _count(db, JobRole) == 0:
        for row in _read_csv("job_roles.csv"):
            role = JobRole(
                code=row["role_id"],
                title=row["title"],
                department=row.get("department", ""),
                seniority_level=row.get("seniority_level") or "Mid-Level",
                summary=row.get("summary", ""),
                required_skills=normalize_required_text(row.get("required_skills", ""), normalizer),
                preferred_skills=build_preferred_skills(
                    split_field(row.get("preferred_skills", "")), normalizer
                ),
            )
            db.add(role)
        db.flush()

    role_by_code = {role.code: role for role in db.scalars(select(JobRole)).all()}

    # Add Kaggle-mapped roles once; existing roles are never overwritten.
    kaggle_roles_path = DATA_DIR / "kaggle_roles.csv"
    if kaggle_roles_path.exists():
        existing_codes = set(db.scalars(select(JobRole.code)).all())
        added_roles = 0
        for row in _read_csv("kaggle_roles.csv"):
            code = row.get("role_id") or row.get("code") or ""
            if not code or code in existing_codes:
                continue
            role = JobRole(
                code=code,
                title=row["title"],
                department=row.get("department", ""),
                seniority_level=row.get("seniority_level") or "Mid-Level",
                summary=row.get("summary", ""),
                required_skills=normalize_required_text(row.get("required_skills", ""), normalizer),
                preferred_skills=build_preferred_skills(
                    split_field(row.get("preferred_skills", "")), normalizer
                ),
            )
            db.add(role)
            existing_codes.add(code)
            added_roles += 1
        if added_roles:
            db.flush()
            role_by_code = {role.code: role for role in db.scalars(select(JobRole)).all()}

    if _count(db, Course) == 0:
        for row in _read_csv("courses.csv"):
            targets = build_course_targets(split_field(row.get("target_skills", "")), normalizer)
            tags: list[str] = []
            for tag in split_field(row.get("skill_tags", "")):
                if tag not in tags:
                    tags.append(tag)
            course = Course(
                code=row["course_id"],
                title=row["title"],
                provider=row.get("provider", ""),
                level=row.get("level") or "Intermediate",
                duration_hours=float(row.get("duration_hours") or 0),
                target_skills=targets,
                skill_tags=tags,
                syllabus_keywords=split_field(row.get("syllabus_keywords", "")),
                description=row.get("description", ""),
                rating=float(row.get("rating") or 4.0),
                url=row.get("url") or None,
            )
            db.add(course)
        db.flush()

    # Add Kaggle-mapped courses once; existing courses are never overwritten.
    kaggle_courses_path = DATA_DIR / "kaggle_courses.csv"
    if kaggle_courses_path.exists():
        existing_course_codes = set(db.scalars(select(Course.code)).all())
        added_courses = 0
        for row in _read_csv("kaggle_courses.csv"):
            code = row.get("course_id") or row.get("code") or ""
            if not code or code in existing_course_codes:
                continue
            targets = build_course_targets(split_field(row.get("target_skills", "")), normalizer)
            tags: list[str] = []
            for tag in split_field(row.get("skill_tags", "")):
                if tag not in tags:
                    tags.append(tag)
            course = Course(
                code=code,
                title=row["title"],
                provider=row.get("provider", ""),
                level=row.get("level") or "Intermediate",
                duration_hours=float(row.get("duration_hours") or 0),
                target_skills=targets,
                skill_tags=tags,
                syllabus_keywords=split_field(row.get("syllabus_keywords", "")),
                description=row.get("description", ""),
                rating=float(row.get("rating") or 4.0),
                url=row.get("url") or None,
            )
            db.add(course)
            existing_course_codes.add(code)
            added_courses += 1
        if added_courses:
            db.flush()

    if _count(db, Employee) == 0:
        for row in _read_csv("employees.csv"):
            target_code = row.get("target_role") or ""
            target_role = role_by_code.get(target_code)
            employee = Employee(
                code=row["employee_id"],
                name=row["name"],
                email=row["email"].strip().lower(),
                current_role=row.get("current_role", ""),
                department=row.get("department", ""),
                years_experience=float(row.get("years_experience") or 0),
                qualifications=row.get("qualifications", ""),
                raw_skills=row.get("raw_skills", ""),
                target_role_id=target_role.id if target_role else None,
            )
            db.add(employee)
        db.flush()

    # Demo HR account.
    hr_email = DEMO_HR_EMAIL.lower()
    hr_user = db.scalar(select(User).where(func.lower(User.email) == hr_email))
    if hr_user is None:
        db.add(
            User(
                email=hr_email,
                name="Riya Malhotra",
                password_hash=hash_password(DEMO_HR_PASSWORD),
                role="hr_manager",
                employee_id=None,
            )
        )

    # Demo manager account linked to the Engineering department via ManagerProfile.
    manager_email = DEMO_MANAGER_EMAIL.lower()
    manager_user = db.scalar(select(User).where(func.lower(User.email) == manager_email))
    if manager_user is None:
        manager_user = User(
            email=manager_email,
            name="Kavya Menon",
            password_hash=hash_password(DEMO_MANAGER_PASSWORD),
            role="manager",
            employee_id=None,
        )
        db.add(manager_user)
        db.flush()
    if db.scalar(select(ManagerProfile).where(ManagerProfile.user_id == manager_user.id)) is None:
        db.add(
            ManagerProfile(
                user_id=manager_user.id,
                department=DEMO_MANAGER_DEPARTMENT,
                title="Engineering Manager",
            )
        )

    # One demo employee account per seeded employee profile.
    employees = db.scalars(select(Employee).order_by(Employee.id)).all()
    for employee in employees:
        linked = db.scalar(select(User).where(User.employee_id == employee.id))
        if linked is not None:
            continue
        existing_email_user = db.scalar(select(User).where(func.lower(User.email) == employee.email.lower()))
        if existing_email_user is not None:
            continue
        db.add(
            User(
                email=employee.email.lower(),
                name=employee.name,
                password_hash=hash_password(DEMO_EMPLOYEE_PASSWORD),
                role="employee",
                employee_id=employee.id,
            )
        )
    db.flush()

    # Seed peer course enrollments, completions, and ratings for collaborative filtering.
    interactions_path = DATA_DIR / "course_interactions.csv"
    if interactions_path.exists() and _count(db, CourseInteraction) == 0:
        employee_by_code = {item.code: item for item in db.scalars(select(Employee)).all()}
        course_by_code = {item.code: item for item in db.scalars(select(Course)).all()}
        for row in _read_csv("course_interactions.csv"):
            employee = employee_by_code.get(row.get("employee_code", ""))
            course = course_by_code.get(row.get("course_code", ""))
            if employee is None or course is None:
                continue
            rating_text = (row.get("rating") or "").strip()
            db.add(
                CourseInteraction(
                    employee_id=employee.id,
                    course_id=course.id,
                    status=(row.get("status") or "enrolled").strip().lower(),
                    rating=float(rating_text) if rating_text else None,
                    skill_boost_json={},
                )
            )

    db.commit()
