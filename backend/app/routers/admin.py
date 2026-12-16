"""Governance and audit log endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import log_audit
from ..auth import require_hr
from ..database import get_db
from ..models import AuditLog, User
from ..schemas import AuditLogOut

router = APIRouter(prefix="/admin", tags=["governance"])


@router.get("/audit-logs", response_model=list[AuditLogOut])
def audit_logs(
    limit: int = Query(default=50, ge=1, le=200),
    action: str | None = Query(default=None),
    current_user: User = Depends(require_hr),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    query = select(AuditLog).order_by(AuditLog.id.desc())
    if action:
        query = query.where(AuditLog.action == action)
    rows = db.scalars(query.limit(limit)).all()
    user_names = {user.id: user.name for user in db.scalars(select(User)).all()}
    output = [
        {
            "id": row.id,
            "actor_id": row.actor_id,
            "actor_name": user_names.get(row.actor_id, "System"),
            "actor_role": row.actor_role,
            "action": row.action,
            "resource_type": row.resource_type,
            "resource_id": row.resource_id,
            "details": row.details_json or {},
            "created_at": row.created_at,
        }
        for row in rows
    ]
    # Viewing the governance log is itself audited for L&D data-access transparency.
    log_audit(
        db,
        current_user,
        "admin.audit_log_view",
        "audit_logs",
        str(limit),
        {"action_filter": action or ""},
        commit=True,
    )
    return output
