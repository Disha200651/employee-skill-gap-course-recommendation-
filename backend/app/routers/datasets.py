"""Validated CSV/JSON dataset import for employees, job roles, and courses."""

from __future__ import annotations

import csv
import io
import json
import re
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..auth import require_hr
from ..database import get_db
from ..domain import (
    build_course_targets,
    build_preferred_skills,
    build_required_skills,
    generate_unique_code,
    normalize_required_text,
    sanitize_code,
    split_field,
)
from ..ml.normalizer import SkillNormalizer
from ..models import Course, Employee, ImportLog, JobRole, User
from ..schemas import DatasetImportResult

router = APIRouter(prefix="/datasets", tags=["datasets"])
normalizer = SkillNormalizer()

MAX_UPLOAD_BYTES = 2 * 1024 * 1024
MAX_REPORTED_ERRORS = 100
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
ROLE_LEVELS = ("Junior", "Mid-Level", "Senior", "Lead")
COURSE_LEVELS = ("Beginner", "Intermediate", "Advanced")
DATASET_ALIASES = {
    "employee": "employees",
    "employees": "employees",
    "role": "job_roles",
    "roles": "job_roles",
    "job_roles": "job_roles",
    "job-roles": "job_roles",
    "course": "courses",
    "courses": "courses",
}
REQUIRED_COLUMNS: dict[str, set[str]] = {
    "employees": {"name", "email", "current_role", "years_experience", "qualifications", "raw_skills"},
    "job_roles": {"title", "department", "seniority_level", "required_skills"},
    "courses": {"title", "provider", "level", "duration_hours", "target_skills"},
}


def _error(row: int, field: str | None, message: str) -> dict[str, Any]:
    return {"row": row, "field": field, "message": message}


def _text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _list_field(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return [str(item).strip() for item in value if str(item).strip()]
    return split_field(value)


async def _read_upload(file: UploadFile) -> tuple[str, list[str] | None, list[dict[str, Any]], int]:
    filename = Path(file.filename or "upload").name
    suffix = Path(filename).suffix.lower()
    if suffix not in {".csv", ".json"}:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Unsupported file type. Upload a .csv or .json file.",
        )
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="File is larger than the 2 MB import limit.",
        )
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="File must be UTF-8 encoded text.",
        ) from exc
    if not text.strip():
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="File is empty.")

    if suffix == ".csv":
        reader = csv.DictReader(io.StringIO(text, newline=""))
        if not reader.fieldnames:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="CSV file has no header row.")
        headers = [str(header).strip() for header in reader.fieldnames if header is not None]
        records: list[dict[str, Any]] = []
        for raw_row in reader:
            row: dict[str, Any] = {}
            for key, value in raw_row.items():
                if key is None:
                    continue
                row[str(key).strip()] = "" if value is None else str(value).strip()
            if any(str(value).strip() for value in row.values()):
                records.append(row)
        return filename, headers, records, 2

    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Invalid JSON: {exc.msg} (line {exc.lineno})",
        ) from exc

    if isinstance(payload, list):
        items = payload
    elif isinstance(payload, dict) and isinstance(payload.get("items"), list):
        items = payload["items"]
    else:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail='JSON must be a list of objects or an object with an "items" list.',
        )

    records = []
    for index, item in enumerate(items, start=1):
        if not isinstance(item, dict):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"JSON item {index} must be an object.",
            )
        records.append({str(key).strip(): value for key, value in item.items() if key is not None})
    return filename, None, records, 1


def _check_headers(headers: list[str] | None, required: set[str]) -> None:
    if headers is None:
        return
    missing = sorted(required - set(headers))
    if missing:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "message": f"Missing required column(s): {', '.join(missing)}",
                "missing_columns": missing,
            },
        )


def _append_errors(bucket: list[dict[str, Any]], row_errors: list[dict[str, Any]]) -> None:
    remaining = MAX_REPORTED_ERRORS - len(bucket)
    if remaining > 0:
        bucket.extend(row_errors[:remaining])


def _import_employees(
    db: Session, records: list[dict[str, Any]], first_row: int, upsert: bool
) -> dict[str, Any]:
    created = updated = skipped = 0
    errors: list[dict[str, Any]] = []
    role_by_code = {role.code.upper(): role for role in db.scalars(select(JobRole)).all()}

    for row_number, row in enumerate(records, start=first_row):
        row_errors: list[dict[str, Any]] = []
        name = _text(row.get("name"))
        email = _text(row.get("email")).lower()
        current_role = _text(row.get("current_role"))
        department = _text(row.get("department"))
        qualifications = _text(row.get("qualifications"))
        raw_skills = _text(row.get("raw_skills"))

        if not name:
            row_errors.append(_error(row_number, "name", "Name is required"))
        if not email or not EMAIL_RE.match(email):
            row_errors.append(_error(row_number, "email", "A valid email is required"))
        if not current_role:
            row_errors.append(_error(row_number, "current_role", "Current role is required"))

        years_value = row.get("years_experience")
        years_experience: float | None = None
        if _text(years_value) == "":
            row_errors.append(_error(row_number, "years_experience", "Years of experience is required"))
        else:
            try:
                years_experience = float(years_value)
                if not 0 <= years_experience <= 60:
                    row_errors.append(_error(row_number, "years_experience", "Years of experience must be 0-60"))
            except (TypeError, ValueError):
                row_errors.append(_error(row_number, "years_experience", "Years of experience must be numeric"))

        target_code = _text(row.get("target_role") or row.get("target_role_code")).upper()
        target_role_id: int | None = None
        if target_code:
            role = role_by_code.get(target_code)
            if role is None:
                row_errors.append(_error(row_number, "target_role", f"Unknown target role code '{target_code}'"))
            else:
                target_role_id = role.id

        code = sanitize_code(row.get("employee_id") or row.get("code")) if (row.get("employee_id") or row.get("code")) else None

        if row_errors:
            _append_errors(errors, row_errors)
            skipped += 1
            continue

        assert years_experience is not None
        existing = db.scalar(select(Employee).where(func.lower(Employee.email) == email))
        if existing is not None:
            if not upsert:
                skipped += 1
                continue
            existing.name = name
            existing.current_role = current_role
            existing.department = department
            existing.years_experience = years_experience
            existing.qualifications = qualifications
            existing.raw_skills = raw_skills
            existing.target_role_id = target_role_id
            linked_user = db.scalar(select(User).where(User.employee_id == existing.id))
            if linked_user is not None:
                linked_user.name = name
            updated += 1
            db.flush()
            continue

        if code and db.scalar(select(Employee.id).where(Employee.code == code)) is not None:
            _append_errors(
                errors,
                [_error(row_number, "employee_id", f"Employee code '{code}' already belongs to another email")],
            )
            skipped += 1
            continue
        new_code = code or generate_unique_code(db, Employee, "EMP")
        db.add(
            Employee(
                code=new_code,
                name=name,
                email=email,
                current_role=current_role,
                department=department,
                years_experience=years_experience,
                qualifications=qualifications,
                raw_skills=raw_skills,
                target_role_id=target_role_id,
            )
        )
        db.flush()
        created += 1

    return {"created": created, "updated": updated, "skipped": skipped, "errors": errors}


def _import_roles(
    db: Session, records: list[dict[str, Any]], first_row: int, upsert: bool
) -> dict[str, Any]:
    created = updated = skipped = 0
    errors: list[dict[str, Any]] = []

    for row_number, row in enumerate(records, start=first_row):
        row_errors: list[dict[str, Any]] = []
        title = _text(row.get("title"))
        department = _text(row.get("department"))
        seniority = _text(row.get("seniority_level"))
        summary = _text(row.get("summary"))

        if not title:
            row_errors.append(_error(row_number, "title", "Title is required"))
        if not department:
            row_errors.append(_error(row_number, "department", "Department is required"))
        if seniority not in ROLE_LEVELS:
            row_errors.append(
                _error(row_number, "seniority_level", f"Seniority level must be one of: {', '.join(ROLE_LEVELS)}")
            )

        raw_required = row.get("required_skills")
        required: list[dict[str, Any]] | None = None
        try:
            if isinstance(raw_required, str):
                required = normalize_required_text(raw_required, normalizer)
            elif isinstance(raw_required, list):
                if all(isinstance(item, dict) for item in raw_required):
                    required = build_required_skills(raw_required, normalizer)
                else:
                    required = normalize_required_text(";".join(str(item) for item in raw_required), normalizer)
            else:
                raise ValueError("required_skills is required")
        except ValueError as exc:
            row_errors.append(_error(row_number, "required_skills", str(exc)))

        raw_preferred = row.get("preferred_skills")
        preferred: list[dict[str, Any]] = []
        try:
            if isinstance(raw_preferred, str):
                preferred_names = split_field(raw_preferred)
            elif isinstance(raw_preferred, list):
                preferred_names = raw_preferred
            else:
                preferred_names = []
            preferred = build_preferred_skills(preferred_names, normalizer)
        except ValueError as exc:
            row_errors.append(_error(row_number, "preferred_skills", str(exc)))

        if row_errors:
            _append_errors(errors, row_errors)
            skipped += 1
            continue

        assert required is not None
        raw_code = row.get("role_id") or row.get("code")
        code = sanitize_code(raw_code) if raw_code else None
        existing = db.scalar(select(JobRole).where(JobRole.code == code)) if code else None

        if existing is not None:
            if not upsert:
                skipped += 1
                continue
            existing.title = title
            existing.department = department
            existing.seniority_level = seniority
            existing.summary = summary
            existing.required_skills = required
            existing.preferred_skills = preferred
            updated += 1
            db.flush()
            continue

        new_code = code or generate_unique_code(db, JobRole, "ROLE")
        db.add(
            JobRole(
                code=new_code,
                title=title,
                department=department,
                seniority_level=seniority,
                summary=summary,
                required_skills=required,
                preferred_skills=preferred,
            )
        )
        db.flush()
        created += 1

    return {"created": created, "updated": updated, "skipped": skipped, "errors": errors}


def _import_courses(
    db: Session, records: list[dict[str, Any]], first_row: int, upsert: bool
) -> dict[str, Any]:
    created = updated = skipped = 0
    errors: list[dict[str, Any]] = []
    level_lookup = {level.lower(): level for level in COURSE_LEVELS}

    for row_number, row in enumerate(records, start=first_row):
        row_errors: list[dict[str, Any]] = []
        title = _text(row.get("title"))
        provider = _text(row.get("provider"))
        level_raw = _text(row.get("level"))
        description = _text(row.get("description"))
        url = _text(row.get("url")) or None

        if not title:
            row_errors.append(_error(row_number, "title", "Title is required"))
        if not provider:
            row_errors.append(_error(row_number, "provider", "Provider is required"))
        level = level_lookup.get(level_raw.lower())
        if level is None:
            row_errors.append(
                _error(row_number, "level", f"Level must be one of: {', '.join(COURSE_LEVELS)}")
            )

        duration_value = row.get("duration_hours")
        duration: float | None = None
        if _text(duration_value) == "":
            row_errors.append(_error(row_number, "duration_hours", "Duration hours is required"))
        else:
            try:
                duration = float(duration_value)
                if duration <= 0 or duration > 500:
                    row_errors.append(_error(row_number, "duration_hours", "Duration hours must be above 0 and at most 500"))
            except (TypeError, ValueError):
                row_errors.append(_error(row_number, "duration_hours", "Duration hours must be numeric"))

        raw_targets = row.get("target_skills")
        targets: list[str] | None = None
        try:
            if isinstance(raw_targets, list):
                target_items = raw_targets
            elif isinstance(raw_targets, str):
                target_items = split_field(raw_targets)
            else:
                target_items = []
            targets = build_course_targets(target_items, normalizer)
        except ValueError as exc:
            row_errors.append(_error(row_number, "target_skills", str(exc)))

        rating_value = row.get("rating")
        rating = 4.0
        if rating_value not in (None, ""):
            try:
                rating = float(rating_value)
                if not 0 <= rating <= 5:
                    row_errors.append(_error(row_number, "rating", "Rating must be from 0 to 5"))
            except (TypeError, ValueError):
                row_errors.append(_error(row_number, "rating", "Rating must be numeric"))

        if row_errors:
            _append_errors(errors, row_errors)
            skipped += 1
            continue

        assert duration is not None and targets is not None and level is not None
        tags: list[str] = []
        for tag in _list_field(row.get("skill_tags")):
            if tag not in tags:
                tags.append(tag)
        keywords = _list_field(row.get("syllabus_keywords"))

        raw_code = row.get("course_id") or row.get("code")
        code = sanitize_code(raw_code) if raw_code else None
        existing = db.scalar(select(Course).where(Course.code == code)) if code else None

        if existing is not None:
            if not upsert:
                skipped += 1
                continue
            existing.title = title
            existing.provider = provider
            existing.level = level
            existing.duration_hours = duration
            existing.target_skills = targets
            existing.skill_tags = tags
            existing.syllabus_keywords = keywords
            existing.description = description
            existing.rating = rating
            existing.url = url
            updated += 1
            db.flush()
            continue

        new_code = code or generate_unique_code(db, Course, "CRS")
        db.add(
            Course(
                code=new_code,
                title=title,
                provider=provider,
                level=level,
                duration_hours=duration,
                target_skills=targets,
                skill_tags=tags,
                syllabus_keywords=keywords,
                description=description,
                rating=rating,
                url=url,
            )
        )
        db.flush()
        created += 1

    return {"created": created, "updated": updated, "skipped": skipped, "errors": errors}


@router.post("/import", response_model=DatasetImportResult)
async def import_dataset(
    dataset_type: str = Form(...),
    file: UploadFile = File(...),
    upsert: bool = Form(True),
    current_user: User = Depends(require_hr),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    key = DATASET_ALIASES.get(dataset_type.strip().lower())
    if key is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="dataset_type must be one of: employees, job_roles, courses",
        )

    filename, headers, records, first_row = await _read_upload(file)
    if not records:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="File has no data rows.",
        )
    _check_headers(headers, REQUIRED_COLUMNS[key])

    try:
        if key == "employees":
            outcome = _import_employees(db, records, first_row, upsert)
        elif key == "job_roles":
            outcome = _import_roles(db, records, first_row, upsert)
        else:
            outcome = _import_courses(db, records, first_row, upsert)
    except Exception:
        db.rollback()
        raise

    created = outcome["created"]
    updated = outcome["updated"]
    skipped = outcome["skipped"]
    errors = outcome["errors"]

    if created + updated == 0 and errors:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "message": f"No rows imported. {len(errors)} validation error(s) need a fix.",
                "errors": errors,
            },
        )

    if created + updated == 0:
        message = f"No new rows imported. {skipped} duplicate row(s) skipped."
    else:
        message = f"Imported {created + updated} row(s): {created} created, {updated} updated, {skipped} skipped."

    log = ImportLog(
        dataset_type=key,
        filename=filename,
        rows_total=len(records),
        rows_created=created,
        rows_updated=updated,
        rows_skipped=skipped,
        errors_json=errors,
        imported_by=current_user.id,
    )
    db.add(log)
    db.commit()

    return {
        "dataset_type": key,
        "filename": filename,
        "rows_total": len(records),
        "created": created,
        "updated": updated,
        "skipped": skipped,
        "errors": errors,
        "message": message,
    }
