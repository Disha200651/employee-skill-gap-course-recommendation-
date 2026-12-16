"""Shared access-control helpers for employee-scoped resources."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Employee, ManagerProfile, User


def manager_department(db: Session, user: User) -> str:
    profile = db.scalar(select(ManagerProfile).where(ManagerProfile.user_id == user.id))
    return profile.department if profile else ""


def can_access_employee(db: Session, user: User, employee: Employee) -> bool:
    if user.role == "hr_manager":
        return True
    if user.role == "employee":
        return user.employee_id is not None and user.employee_id == employee.id
    if user.role == "manager":
        department = manager_department(db, user)
        return bool(department) and employee.department == department
    return False


def base_proficiency(employee: Employee, skill_id: str, normalizer) -> float:
    parsed = normalizer.normalize_raw_skills(employee.raw_skills or "")
    for skill in parsed["skills"]:
        if skill["skill_id"] == skill_id:
            return float(skill.get("proficiency") or 0.0)
    return 0.0
