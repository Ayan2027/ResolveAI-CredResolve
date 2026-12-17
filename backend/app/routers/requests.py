from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit, serializers
from ..agent import classifier, investigator, orchestrator
from ..db import get_db
from ..llm.factory import get_provider
from ..models import (Approval, AuditLog, EngineeringTask, Investigation, Prd, Request, RequestStatus, Role, User)
from ..security import can, current_user, require_permission

router = APIRouter(prefix="/api/requests", tags=["requests"])


class NewRequest(BaseModel):
    description: str = Field(min_length=8, max_length=4000)
    title: str | None = Field(default=None, max_length=200)


class MessageIn(BaseModel):
    content: str = Field(min_length=1, max_length=4000)


class StatusIn(BaseModel):
    status: str
    note: str = ""


class AssignIn(BaseModel):
    owner_id: int | None


class ReclassifyIn(BaseModel):
    category: str
    reason: str = Field(min_length=3)


class ConfirmIn(BaseModel):
    fixed: bool
    comment: str = ""


class BlockerIn(BaseModel):
    blocker: str = Field(min_length=3)
    remove: bool = False


def _get(db: Session, request_id: int, user: User) -> Request:
    """All signed-in users can read requests (an internal, transparent workspace); writes are role-checked."""
    req = db.get(Request, request_id)
    if not req:
        raise HTTPException(404, "Request not found")
    return req


def detail(db: Session, req: Request) -> dict:
    out = serializers.request_summary(db, req)
    out["context"] = {k: v for k, v in (req.context or {}).items() if k in
                      ("profile", "slots", "unknown", "contradictions", "assumptions", "phase", "question_turns")}
    out["messages"] = [serializers.message(m) for m in req.messages]
    out["classifications"] = [serializers.classification(c) for c in classifier.history(db, req.id)]
    out["investigations"] = [serializers.investigation(db, i, with_calls=False) for i in
                             db.scalars(select(Investigation).where(Investigation.request_id == req.id).order_by(Investigation.id))]
    out["approvals"] = [serializers.approval(db, a) for a in
                        db.scalars(select(Approval).where(Approval.request_id == req.id).order_by(Approval.id))]
    out["prds"] = [serializers.prd(db, p, full=False) for p in db.scalars(select(Prd).where(Prd.request_id == req.id))]
    out["tasks"] = [serializers.task(db, t) for t in db.scalars(select(EngineeringTask).where(EngineeringTask.request_id == req.id))]
    out["history"] = [serializers.audit_entry(a) for a in db.scalars(
        select(AuditLog).where(AuditLog.request_id == req.id, AuditLog.category != "tool").order_by(AuditLog.id))]
    return out


@router.get("")
def list_requests(status: str | None = None, category: str | None = None, mine: bool = False, q: str | None = None,
                  db: Session = Depends(get_db), user: User = Depends(current_user)):
    stmt = select(Request).order_by(Request.updated_at.desc())
    if status:
        stmt = stmt.where(Request.status == status)
    if category:
        stmt = stmt.where(Request.category == category)
    if mine:
        stmt = stmt.where((Request.requester_id == user.id) | (Request.owner_id == user.id))
    rows = list(db.scalars(stmt))
    if q:
        ql = q.lower()
        rows = [r for r in rows if ql in r.title.lower() or ql in r.description.lower() or ql in r.key.lower()]
    return [serializers.request_summary(db, r) for r in rows]


@router.post("", status_code=201)
def create(body: NewRequest, db: Session = Depends(get_db), user: User = Depends(require_permission("request.create"))):
    try:
        req = orchestrator.create_request(db, user, body.description, body.title)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    db.commit()
    return detail(db, req)


@router.get("/{request_id}")
def get_request(request_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    return detail(db, _get(db, request_id, user))


@router.post("/{request_id}/messages")
def post_message(request_id: int, body: MessageIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    req = _get(db, request_id, user)
    if req.status == RequestStatus.CLOSED:
        raise HTTPException(409, "Request is closed; reopen it first")
    try:
        orchestrator.handle_message(db, req, user, body.content)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    db.commit()
    db.refresh(req)
    return detail(db, req)


@router.post("/{request_id}/status")
def update_status(request_id: int, body: StatusIn, db: Session = Depends(get_db),
                  user: User = Depends(require_permission("request.update_status"))):
    req = _get(db, request_id, user)
    if body.status not in RequestStatus.ALL:
        raise HTTPException(422, f"Unknown status {body.status}")
    if user.role == Role.BUSINESS and body.status not in (RequestStatus.CLOSED, RequestStatus.OPEN, RequestStatus.WAITING_INFO):
        raise HTTPException(403, "Business users can only close, reopen or put a request on hold for information")
    old = req.status
    req.status = body.status
    if body.status == RequestStatus.RESOLVED:
        orchestrator.mark_resolved(req)
    audit.log(db, category="status", action="status_changed", request_id=req.id, actor=user,
              detail=f"{old} → {body.status}. {body.note}".strip())
    db.commit()
    return detail(db, req)


@router.post("/{request_id}/assign")
def assign(request_id: int, body: AssignIn, db: Session = Depends(get_db),
           user: User = Depends(require_permission("request.assign_owner"))):
    req = _get(db, request_id, user)
    owner = db.get(User, body.owner_id) if body.owner_id else None
    if body.owner_id and not owner:
        raise HTTPException(404, "User not found")
    req.owner_id = owner.id if owner else None
    audit.log(db, category="status", action="owner_changed", request_id=req.id, actor=user,
              detail=f"Owner set to {owner.name if owner else 'ResolveAI agent'}")
    from ..audit import notify
    notify(db, owner.id if owner else None, f"You now own {req.key}", req.id)
    db.commit()
    return detail(db, req)


@router.post("/{request_id}/blockers")
def blockers(request_id: int, body: BlockerIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    req = _get(db, request_id, user)
    items = list(req.blockers or [])
    if body.remove:
        items = [b for b in items if b != body.blocker]
    elif body.blocker not in items:
        items.append(body.blocker)
    req.blockers = items
    audit.log(db, category="status", action="blocker_removed" if body.remove else "blocker_added", request_id=req.id,
              actor=user, detail=body.blocker)
    db.commit()
    return detail(db, req)


@router.post("/{request_id}/reclassify")
def reclassify(request_id: int, body: ReclassifyIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    req = _get(db, request_id, user)
    if user.role == Role.BUSINESS and req.requester_id != user.id:
        raise HTTPException(403, "Only the requester, Engineers or Admins can correct the classification")
    try:
        orchestrator.human_reclassify(db, req, user, body.category, body.reason)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    db.commit()
    return detail(db, req)


@router.post("/{request_id}/confirm-resolution")
def confirm(request_id: int, body: ConfirmIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    req = _get(db, request_id, user)
    if req.requester_id != user.id and not can(user, "request.assign_owner"):
        raise HTTPException(403, "Only the requester (or an Engineer/Admin on their behalf) can validate the resolution")
    orchestrator.confirm_resolution(db, req, user, body.fixed, body.comment)
    db.commit()
    return detail(db, req)


@router.post("/{request_id}/investigate")
def reinvestigate(request_id: int, db: Session = Depends(get_db),
                  user: User = Depends(require_permission("investigation.authorise_sandbox_patch"))):
    req = _get(db, request_id, user)
    if (req.context or {}).get("profile") == "product_requirement":
        raise HTTPException(409, "Product requirements are handled through the PRD workflow")
    audit.log(db, category="decision", action="reinvestigation_requested", request_id=req.id, actor=user, detail="Manual re-run")
    inv = investigator.start(db, req, get_provider())
    ctx = dict(req.context)
    ctx["phase"] = "investigated"
    ctx["investigation_id"] = inv.id
    req.context = ctx
    orchestrator._report_investigation(db, req, inv)
    db.commit()
    return detail(db, req)
