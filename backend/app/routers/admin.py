"""Knowledge base, audit, dashboard metrics, admin settings, sandbox views, evaluation."""
import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import audit, serializers
from ..agent.runtime import all_runtime_settings, set_runtime_setting
from ..config import BACKEND_DIR, settings
from ..db import get_db
from ..knowledge import store
from ..llm.factory import provider_status
from ..models import (Approval, AuditLog, Category, Investigation, KnowledgeItem, LlmUsage, Notification, Request,
                      RequestStatus, Role, ToolCall, User)
from ..sandbox.workspace import Workspace, reset_all_workspaces
from ..security import current_user, require_permission

router = APIRouter(prefix="/api", tags=["platform"])


# --------------------------------------------------------------------------- dashboard
@router.get("/dashboard/metrics")
def metrics(db: Session = Depends(get_db), user: User = Depends(current_user)):
    reqs = list(db.scalars(select(Request)))
    by_status = {s: 0 for s in RequestStatus.ALL}
    by_cat = {c: 0 for c in Category.ALL}
    for r in reqs:
        by_status[r.status] = by_status.get(r.status, 0) + 1
        if r.category:
            by_cat[r.category] += 1
    durations = [(r.resolved_at - r.created_at).total_seconds() / 3600 for r in reqs if r.resolved_at and r.created_at
                 and r.resolved_at.replace(tzinfo=timezone.utc) >= r.created_at.replace(tzinfo=timezone.utc)]
    pending = db.scalar(select(func.count()).select_from(Approval).where(Approval.status == "pending")) or 0
    calls = list(db.scalars(select(ToolCall)))
    usage = list(db.scalars(select(LlmUsage)))
    return {
        "total_requests": len(reqs),
        "bugs": by_cat[Category.BUG], "product_requirements": by_cat[Category.NEW_FEATURE] + by_cat[Category.ENHANCEMENT],
        "config_operational": by_cat[Category.CONFIG], "duplicates": by_cat[Category.DUPLICATE],
        "resolved": by_status[RequestStatus.RESOLVED] + by_status[RequestStatus.CLOSED],
        "escalated": by_status[RequestStatus.ESCALATED], "pending_approvals": pending,
        "avg_resolution_hours": round(sum(durations) / len(durations), 2) if durations else None,
        "resolved_count_for_avg": len(durations),
        "by_status": by_status, "by_category": by_cat,
        "tool_calls": len(calls), "tool_failures": sum(1 for c in calls if not c.ok),
        "avg_tool_latency_ms": round(sum(c.latency_ms for c in calls) / len(calls)) if calls else None,
        "llm_calls": len(usage), "llm_cost_usd": round(sum(u.cost_usd for u in usage), 4),
        "investigations": db.scalar(select(func.count()).select_from(Investigation)) or 0,
    }


@router.get("/notifications")
def notifications(db: Session = Depends(get_db), user: User = Depends(current_user)):
    rows = db.scalars(select(Notification).where(Notification.user_id == user.id).order_by(Notification.id.desc()).limit(30))
    return [{"id": n.id, "message": n.message, "request_id": n.request_id, "read": n.read,
             "created_at": serializers._iso(n.created_at)} for n in rows]


@router.post("/notifications/read")
def mark_read(db: Session = Depends(get_db), user: User = Depends(current_user)):
    for n in db.scalars(select(Notification).where(Notification.user_id == user.id, Notification.read.is_(False))):
        n.read = True
    db.commit()
    return {"ok": True}


# --------------------------------------------------------------------------- knowledge
class KnowledgeIn(BaseModel):
    kind: str
    title: str = Field(min_length=3)
    content: str = Field(min_length=3)
    tags: list[str] = []
    status: str = "current"
    rule_key: str | None = None
    valid_from: str | None = None
    data: dict = {}
    supersedes_id: int | None = None


class KnowledgeStatus(BaseModel):
    status: str


@router.get("/knowledge")
def list_knowledge(q: str | None = None, kind: str | None = None, db: Session = Depends(get_db),
                   user: User = Depends(current_user)):
    if q:
        return store.search(db, q, kinds=[kind] if kind else None, top_k=20, min_score=0.05)
    stmt = select(KnowledgeItem).order_by(KnowledgeItem.id.desc())
    if kind:
        stmt = stmt.where(KnowledgeItem.kind == kind)
    return [store.serialize(db, k) for k in db.scalars(stmt)]


@router.post("/knowledge", status_code=201)
def add_knowledge(body: KnowledgeIn, db: Session = Depends(get_db), user: User = Depends(require_permission("knowledge.edit"))):
    item = store.add_item(db, kind=body.kind, title=body.title, content=body.content, tags=body.tags, status=body.status,
                          rule_key=body.rule_key, valid_from=body.valid_from, data=body.data, source_ref=f"added by {user.name}")
    if body.supersedes_id:
        old = db.get(KnowledgeItem, body.supersedes_id)
        if not old:
            raise HTTPException(404, "Superseded item not found")
        item.version = old.version + 1
        store.supersede(db, old, item, valid_to=body.valid_from or datetime.now().date().isoformat())
    audit.log(db, category="knowledge", action="knowledge_added", actor=user, detail=f"#{item.id} {item.kind}: {item.title}")
    db.commit()
    return store.serialize(db, item)


@router.patch("/knowledge/{item_id}")
def set_status(item_id: int, body: KnowledgeStatus, db: Session = Depends(get_db),
               user: User = Depends(require_permission("knowledge.edit"))):
    item = db.get(KnowledgeItem, item_id)
    if not item:
        raise HTTPException(404, "Not found")
    if body.status not in ("current", "outdated", "draft", "disputed"):
        raise HTTPException(422, "invalid status")
    if item.kind == "business_rule" and body.status == "current" and user.role != Role.ADMIN:
        raise HTTPException(403, "Only Admins can make a business rule current")
    old = item.status
    item.status = body.status
    audit.log(db, category="knowledge", action="knowledge_status", actor=user, detail=f"#{item.id} {item.title}: {old} → {body.status}")
    db.commit()
    return store.serialize(db, item)


# --------------------------------------------------------------------------- audit
@router.get("/audit")
def audit_logs(request_id: int | None = None, category: str | None = None, limit: int = 300,
               db: Session = Depends(get_db), user: User = Depends(require_permission("audit.view"))):
    stmt = select(AuditLog).order_by(AuditLog.id.desc()).limit(min(limit, 2000))
    if request_id:
        stmt = stmt.where(AuditLog.request_id == request_id)
    if category:
        stmt = stmt.where(AuditLog.category == category)
    return [serializers.audit_entry(a) for a in db.scalars(stmt)]


@router.get("/tool-calls/{call_id}")
def tool_call(call_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    c = db.get(ToolCall, call_id)
    if not c:
        raise HTTPException(404, "Not found")
    return serializers.tool_call(c)


# --------------------------------------------------------------------------- admin
class SettingsIn(BaseModel):
    values: dict


class UserPatch(BaseModel):
    role: str | None = None
    active: bool | None = None


@router.get("/admin/settings")
def get_settings(db: Session = Depends(get_db), user: User = Depends(current_user)):
    return {"runtime": all_runtime_settings(db), "llm": provider_status(),
            "environment": {"database": settings.database_url.split("://")[0], "sandbox_source": str(settings.sandbox_source),
                            "workspace_root": str(settings.workspace_root)}}


@router.put("/admin/settings")
def put_settings(body: SettingsIn, db: Session = Depends(get_db), user: User = Depends(require_permission("admin.settings"))):
    for k, v in body.values.items():
        try:
            set_runtime_setting(db, k, v)
        except KeyError as exc:
            raise HTTPException(422, f"Unknown setting {k}") from exc
        audit.log(db, category="admin", action="setting_changed", actor=user, detail=f"{k} = {v}")
    db.commit()
    return {"runtime": all_runtime_settings(db)}


@router.get("/admin/users")
def users(db: Session = Depends(get_db), user: User = Depends(current_user)):
    return [serializers.user(u) for u in db.scalars(select(User).order_by(User.id))]


@router.patch("/admin/users/{user_id}")
def patch_user(user_id: int, body: UserPatch, db: Session = Depends(get_db), user: User = Depends(require_permission("admin.users"))):
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(404, "User not found")
    if body.role:
        if body.role not in Role.ALL:
            raise HTTPException(422, "invalid role")
        if u.id == user.id and body.role != Role.ADMIN:
            raise HTTPException(409, "You cannot remove your own admin role")
        audit.log(db, category="security", action="role_changed", actor=user, detail=f"{u.email}: {u.role} → {body.role}")
        u.role = body.role
    if body.active is not None:
        u.active = body.active
        audit.log(db, category="security", action="user_active", actor=user, detail=f"{u.email}: active={body.active}")
    db.commit()
    return serializers.user(u)


@router.post("/admin/reset-workspaces")
def reset_workspaces(db: Session = Depends(get_db), user: User = Depends(require_permission("admin.settings"))):
    n = reset_all_workspaces()
    audit.log(db, category="admin", action="workspaces_reset", actor=user, detail=f"{n} sandbox workspaces deleted")
    db.commit()
    return {"deleted": n}


@router.get("/admin/usage")
def usage(db: Session = Depends(get_db), user: User = Depends(current_user)):
    rows = list(db.scalars(select(LlmUsage).order_by(LlmUsage.id.desc()).limit(200)))
    return {"calls": len(rows), "cost_usd": round(sum(r.cost_usd for r in rows), 4),
            "rows": [{"purpose": r.purpose, "model": r.model, "input_tokens": r.input_tokens, "output_tokens": r.output_tokens,
                      "cost_usd": r.cost_usd, "latency_ms": r.latency_ms, "created_at": serializers._iso(r.created_at)} for r in rows]}


EVAL_RESULTS = BACKEND_DIR / "evals" / "results" / "latest.json"


@router.get("/admin/evaluations/latest")
def latest_eval(user: User = Depends(current_user)):
    if not EVAL_RESULTS.exists():
        return {"available": False}
    return {"available": True, **json.loads(EVAL_RESULTS.read_text())}


@router.post("/admin/evaluations/run")
def run_eval(db: Session = Depends(get_db), user: User = Depends(require_permission("admin.settings"))):
    import subprocess
    import sys
    proc = subprocess.run([sys.executable, "-m", "evals.run_evals"], cwd=BACKEND_DIR, capture_output=True, text=True, timeout=900)
    audit.log(db, category="admin", action="evaluation_run", actor=user, detail=f"exit {proc.returncode}")
    db.commit()
    if proc.returncode not in (0, 1):
        raise HTTPException(500, f"Evaluation failed to run: {proc.stderr[-800:]}")
    return latest_eval(user)


# --------------------------------------------------------------------------- sandbox views (read-only)
@router.get("/sandbox/overview")
def sandbox_overview(date_from: str = "2026-12-01", date_to: str = "2026-12-07", region: str | None = None,
                     user: User = Depends(current_user)):
    """What the sample collection dashboard shows, from a read-only reference copy of the sandbox (seeded data)."""
    root = settings.workspace_root / "reference"
    ws = Workspace(root) if (root / "data" / "sandbox.db").exists() else Workspace.create("reference")
    q = f"/api/dashboard/summary?from={date_from}&to={date_to}" + (f"&region={region}" if region else "")
    summary = ws.call_api(q)["body"]
    board = ws.call_api(f"/api/leaderboard?from={date_from}&to={date_to}")["body"]
    policy = ws.call_api(f"/api/dialer/can-call?at={date_from}T18:30:00")["body"]["policy"]
    return {"summary": summary, "leaderboard": board["rows"], "calling_policy": policy,
            "note": "Baseline sandbox (unpatched). Numbers come from the seeded sandbox database."}
