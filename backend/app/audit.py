"""Audit logging helper for sensitive HR, manager, and skill-data views."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from .models import AuditLog, User


def log_audit(
    db: Session,
    actor: User | None,
    action: str,
    resource_type: str = "",
    resource_id: str | int = "",
    details: dict[str, Any] | None = None,
    commit: bool = False,
) -> AuditLog:
    entry = AuditLog(
        actor_id=actor.id if actor is not None else None,
        actor_role=actor.role if actor is not None else "",
        action=str(action)[:80],
        resource_type=str(resource_type)[:60],
        resource_id=str(resource_id)[:80],
        details_json=details or {},
    )
    db.add(entry)
    if commit:
        db.commit()
        db.refresh(entry)
    return entry
