"""Audit trail and decision history helpers."""
from sqlalchemy.orm import Session

from .models import AuditLog, Notification, User


def log(db: Session, *, category: str, action: str, detail: str = "", actor: User | str = "agent",
        request_id: int | None = None, data: dict | None = None) -> AuditLog:
    if isinstance(actor, User):
        actor_type, actor_name = "user", f"{actor.name} ({actor.role})"
    elif actor in ("agent", "system"):
        actor_type, actor_name = actor, "ResolveAI agent" if actor == "agent" else "system"
    else:
        actor_type, actor_name = "user", str(actor)
    entry = AuditLog(request_id=request_id, actor_type=actor_type, actor=actor_name, category=category,
                     action=action, detail=detail, data=data or {})
    db.add(entry)
    db.flush()
    return entry


def notify(db: Session, user_id: int | None, message: str, request_id: int | None = None) -> None:
    if user_id:
        db.add(Notification(user_id=user_id, request_id=request_id, message=message))
