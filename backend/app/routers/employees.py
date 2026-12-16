from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..auth import get_current_user, require_hr
from ..database import get_db
from ..domain import generate_unique_code, sanitize_code
from ..ml.normalizer import SkillNormalizer
from ..models import Employee, JobRole, User
from ..schemas import EmployeeCreate, EmployeeOut, EmployeeUpdate

router = APIRouter(prefix="/employees", tags=["employees"])
normalizer = SkillNormalizer()


def serialize_employee(employee: Employee) -> dict[str, Any]:
    parsed = normalizer.normalize_raw_skills(employee.raw_skills or "")
    return {
        "id": employee.id,
        "code": employee.code,
        "name": employee.name,
        "email": employee.email,
        "current_role": employee.current_role,
        "department": employee.department,
        "years_experience": employee.years_experience,
        "qualifications": employee.qualifications,
        "raw_skills": employee.raw_skills,
        "target_role_id": employee.target_role_id,
        "target_role_title": employee.target_role.title if employee.target_role else None,
        "target_role_code": employee.target_role.code if employee.target_role else None,
        "normalized_skills": parsed["skills"],
        "unmatched_skills": parsed["unmatched_skills"],
        "created_at": employee.created_at,
        "updated_at": employee.updated_at,
    }


def _get_employee(db: Session, employee_id: int) -> Employee:
    employee = db.get(Employee, employee_id)
    if employee is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found")
    return employee


def _check_access(user: User, employee: Employee) -> None:
    if user.role == "hr_manager":
        return
    if user.employee_id != employee.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only access your own employee profile",
        )


@router.get("", response_model=list[EmployeeOut])
def list_employees(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    if current_user.role == "hr_manager":
        employees = db.scalars(select(Employee).order_by(Employee.id)).all()
    elif current_user.employee_id is not None:
        employee = db.get(Employee, current_user.employee_id)
        employees = [employee] if employee is not None else []
    else:
        employees = []
    return [serialize_employee(employee) for employee in employees]


@router.get("/{employee_id}", response_model=EmployeeOut)
def get_employee(
    employee_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    employee = _get_employee(db, employee_id)
    _check_access(current_user, employee)
    return serialize_employee(employee)


@router.post("", response_model=EmployeeOut, status_code=status.HTTP_201_CREATED)
def create_employee(
    payload: EmployeeCreate,
    _current_user: User = Depends(require_hr),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    email = str(payload.email).strip().lower()
    if db.scalar(select(Employee).where(func.lower(Employee.email) == email)) is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An employee with this email already exists")
    if db.scalar(select(User).where(func.lower(User.email) == email)) is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A user account with this email already exists")

    target_role_id = payload.target_role_id
    if target_role_id is not None and db.get(JobRole, target_role_id) is None:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Target role not found")

    code = sanitize_code(payload.code) if payload.code else None
    if code is None:
        code = generate_unique_code(db, Employee, "EMP")
    elif db.scalar(select(Employee.id).where(Employee.code == code)) is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An employee with this code already exists")

    employee = Employee(
        code=code,
        name=payload.name.strip(),
        email=email,
        current_role=payload.current_role.strip(),
        department=payload.department.strip(),
        years_experience=payload.years_experience,
        qualifications=payload.qualifications.strip(),
        raw_skills=payload.raw_skills.strip(),
        target_role_id=target_role_id,
    )
    db.add(employee)
    db.commit()
    db.refresh(employee)
    return serialize_employee(employee)


@router.put("/{employee_id}", response_model=EmployeeOut)
def update_employee(
    employee_id: int,
    payload: EmployeeUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    employee = _get_employee(db, employee_id)
    _check_access(current_user, employee)
    data = payload.model_dump(exclude_unset=True)

    if "email" in data and data["email"] is not None:
        new_email = str(data["email"]).strip().lower()
        conflict = db.scalar(
            select(Employee).where(func.lower(Employee.email) == new_email, Employee.id != employee.id)
        )
        if conflict is not None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Another employee uses this email")
        linked_user = db.scalar(select(User).where(User.employee_id == employee.id))
        if linked_user is not None:
            user_conflict = db.scalar(
                select(User).where(func.lower(User.email) == new_email, User.id != linked_user.id)
            )
            if user_conflict is not None:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Another account uses this email")
        data["email"] = new_email

    if "target_role_id" in data and data["target_role_id"] is not None:
        if db.get(JobRole, data["target_role_id"]) is None:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Target role not found")

    for field, value in data.items():
        if field in {"name", "current_role", "department", "qualifications", "raw_skills"} and isinstance(value, str):
            value = value.strip()
        setattr(employee, field, value)

    linked_user = db.scalar(select(User).where(User.employee_id == employee.id))
    if linked_user is not None:
        if "email" in data and data["email"]:
            linked_user.email = data["email"]
        if "name" in data and data["name"]:
            linked_user.name = data["name"]

    db.commit()
    db.refresh(employee)
    return serialize_employee(employee)
