from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..auth import (
    create_token_pair,
    get_current_user,
    get_user_from_token,
    hash_password,
    user_to_dict,
    verify_password,
)
from ..database import get_db
from ..domain import generate_unique_code
from ..models import Employee, User
from ..schemas import (
    LoginRequest,
    MessageOut,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
    UserOut,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, db: Session = Depends(get_db)) -> dict:
    # Public sign-up is employee-only. HR accounts are provisioned internally.
    if payload.role != "employee":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Public sign-up is for employee accounts only. Contact an administrator for HR access.",
        )

    email = str(payload.email).strip().lower()
    if db.scalar(select(User).where(func.lower(User.email) == email)) is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An account with this email already exists")

    employee = db.scalar(select(Employee).where(func.lower(Employee.email) == email))
    if employee is not None:
        linked = db.scalar(select(User).where(User.employee_id == employee.id))
        if linked is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this email already exists",
            )
        # Link a new account to an HR-provisioned employee profile with the same company email.
        if not employee.name:
            employee.name = payload.name
    else:
        employee = Employee(
            code=generate_unique_code(db, Employee, "EMP"),
            name=payload.name,
            email=email,
            current_role="Employee",
            department="",
            years_experience=0,
            qualifications="",
            raw_skills="",
            target_role_id=None,
        )
        db.add(employee)
        db.flush()
    user = User(
        email=email,
        name=payload.name,
        password_hash=hash_password(payload.password),
        role="employee",
        employee_id=employee.id,
    )

    db.add(user)
    db.commit()
    db.refresh(user)
    tokens = create_token_pair(user)
    return {**tokens, "user": user_to_dict(user)}


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> dict:
    email = str(payload.email).strip().lower()
    user = db.scalar(select(User).where(func.lower(User.email) == email))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is inactive")
    tokens = create_token_pair(user)
    return {**tokens, "user": user_to_dict(user)}


@router.post("/refresh", response_model=TokenResponse)
def refresh(payload: RefreshRequest, db: Session = Depends(get_db)) -> dict:
    user = get_user_from_token(payload.refresh_token, "refresh", db)
    tokens = create_token_pair(user)
    return {**tokens, "user": user_to_dict(user)}


@router.get("/me", response_model=UserOut)
def me(current_user: User = Depends(get_current_user)) -> dict:
    return user_to_dict(current_user)


@router.post("/logout", response_model=MessageOut)
def logout(_current_user: User = Depends(get_current_user)) -> MessageOut:
    return MessageOut(message="Logged out. Discard the token on the client.")
