"""Approvals, investigations, pull requests and engineering tasks."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit, serializers
from ..agent import investigator, orchestrator, pm
from ..db import get_db
from ..models import (Approval, EngineeringTask, Investigation, Prd, PullRequest, Request, RequestStatus, User)
from ..security import current_user, require_permission

router = APIRouter(prefix="/api", tags=["workflow"])


class DecisionIn(BaseModel):
    decision: str  # approve | reject
    comment: str = ""


class TaskPatch(BaseModel):
    status: str | None = None
    assignee_id: int | None = None
    priority: str | None = None


@router.get("/approvals")
def list_approvals(status: str | None = "pending", db: Session = Depends(get_db), user: User = Depends(current_user)):
    stmt = select(Approval).order_by(Approval.id.desc())
    if status and status != "all":
        stmt = stmt.where(Approval.status == status)
    rows = [serializers.approval(db, a) for a in db.scalars(stmt)]
    for r in rows:
        r["can_decide"] = user.role in r["required_roles"] and r["status"] == "pending"
    return rows


@router.post("/approvals/{approval_id}/decide")
def decide(approval_id: int, body: DecisionIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    appr = db.get(Approval, approval_id)
    if not appr:
        raise HTTPException(404, "Approval not found")
    if appr.status != "pending":
        raise HTTPException(409, f"Approval already {appr.status}")
    if user.role not in appr.required_roles:
        audit.log(db, category="security", action="approval_denied", request_id=appr.request_id, actor=user,
                  detail=f"{user.role} tried to decide approval #{appr.id} ({appr.kind}); requires {appr.required_roles}")
        db.commit()
        raise HTTPException(403, f"This approval requires one of: {', '.join(appr.required_roles)}")
    if body.decision not in ("approve", "reject"):
        raise HTTPException(422, "decision must be approve or reject")
    if appr.kind == "conflict_resolution":
        raise HTTPException(409, "Resolve conflicts with POST /api/conflicts/{id}/resolve (keep, accept or merge)")
    approve = body.decision == "approve"
    if appr.kind == "prd" and approve:
        prd_check = db.get(Prd, appr.target_id)
        if any(c["status"] == "open" for c in serializers.prd(db, prd_check)["conflicts"]):
            raise HTTPException(409, "Resolve open requirement conflicts before approving the PRD")
    appr.status = "approved" if approve else "rejected"
    appr.decided_by_id = user.id
    appr.decided_at = datetime.now(timezone.utc)
    appr.comment = body.comment
    req = db.get(Request, appr.request_id) if appr.request_id else None
    audit.log(db, category="approval", action=f"{appr.kind}_{appr.status}", request_id=appr.request_id, actor=user,
              detail=f"{appr.title}: {appr.status}. {body.comment}".strip())
    if appr.kind == "sandbox_patch":
        inv = db.get(Investigation, appr.target_id)
        if approve:
            investigator.authorise_and_run(db, req, inv, user)
            orchestrator.report_after_fix_loop(db, req, inv)
        else:
            inv.status = "rejected"
            req.status = RequestStatus.ESCALATED
            req.blockers = list(req.blockers or []) + [f"Sandbox patch rejected by {user.name}: {body.comment or 'no reason'}"]
            req.owner_id = user.id
            req.pending_actions = ["Engineer to investigate manually"]
            orchestrator._say(db, req, f"{user.name} rejected the proposed sandbox patch ({body.comment or 'no reason given'}). "
                                       "Nothing was applied. The request is now with engineering.", "summary")
    elif appr.kind == "pull_request":
        pr = db.get(PullRequest, appr.target_id)
        pr.status = "approved" if approve else "changes_requested"
        pr.reviewer_id = user.id
        pr.review_comment = body.comment
        if approve:
            orchestrator.mark_resolved(req)
            req.pending_actions = ["Requester to confirm the numbers are now correct",
                                   "Engineer to merge the reviewed patch in the real repository (outside ResolveAI)"]
            orchestrator._say(db, req, f"PR #{pr.id} was approved by {user.name}. Approval means the change is ready to merge; "
                                       "ResolveAI has not deployed anything. Please confirm whether this solves your problem.", "summary")
            audit.notify(db, req.requester_id, f"{req.key}: fix approved – please confirm it solves the problem", req.id)
        else:
            req.status = RequestStatus.IN_PROGRESS
            req.owner_id = user.id
            orchestrator._say(db, req, f"PR #{pr.id} needs changes ({body.comment}). Owner: {user.name}.", "summary")
    elif appr.kind == "prd":
        prd = db.get(Prd, appr.target_id)
        if approve:
            tasks = pm.approve(db, prd, user)
            if req:
                req.status = RequestStatus.IN_PROGRESS
                req.pending_actions = [f"Engineering to deliver {len(tasks)} tasks"] if tasks else []
                orchestrator._say(db, req, f"PRD #{prd.id} v{prd.current_version} approved by {user.name}. "
                                           f"Created {len(tasks)} engineering tasks.", "prd", prd_id=prd.id)
        else:
            prd.status = "changes_requested"
            if req:
                req.status = RequestStatus.WAITING_INFO
                req.pending_actions = [f"Update PRD #{prd.id}: {body.comment}"]
                orchestrator._say(db, req, f"{user.name} asked for changes to PRD #{prd.id}: {body.comment}", "prd", prd_id=prd.id)
    db.commit()
    return serializers.approval(db, appr)


@router.get("/investigations/{inv_id}")
def get_investigation(inv_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    inv = db.get(Investigation, inv_id)
    if not inv:
        raise HTTPException(404, "Investigation not found")
    out = serializers.investigation(db, inv)
    req = db.get(Request, inv.request_id)
    out["request"] = serializers.request_summary(db, req)
    out["approvals"] = [serializers.approval(db, a) for a in db.scalars(
        select(Approval).where(Approval.request_id == req.id, Approval.kind.in_(["sandbox_patch", "pull_request"])))]
    return out


@router.get("/investigations")
def list_investigations(db: Session = Depends(get_db), user: User = Depends(current_user)):
    return [serializers.investigation(db, i, with_calls=False) | {"request": serializers.request_summary(db, db.get(Request, i.request_id))}
            for i in db.scalars(select(Investigation).order_by(Investigation.id.desc()))]


@router.get("/pull-requests")
def list_prs(db: Session = Depends(get_db), user: User = Depends(current_user)):
    return [serializers.pull_request(p) for p in db.scalars(select(PullRequest).order_by(PullRequest.id.desc()))]


@router.get("/tasks")
def list_tasks(status: str | None = None, db: Session = Depends(get_db), user: User = Depends(current_user)):
    stmt = select(EngineeringTask).order_by(EngineeringTask.id)
    if status:
        stmt = stmt.where(EngineeringTask.status == status)
    return [serializers.task(db, t) for t in db.scalars(stmt)]


@router.patch("/tasks/{task_id}")
def patch_task(task_id: int, body: TaskPatch, db: Session = Depends(get_db),
               user: User = Depends(require_permission("task.update"))):
    t = db.get(EngineeringTask, task_id)
    if not t:
        raise HTTPException(404, "Task not found")
    changes = []
    if body.status:
        if body.status not in ("todo", "in_progress", "blocked", "done"):
            raise HTTPException(422, "invalid task status")
        changes.append(f"status {t.status} → {body.status}")
        t.status = body.status
    if body.assignee_id is not None:
        t.assignee_id = body.assignee_id or None
        changes.append(f"assignee → {body.assignee_id}")
    if body.priority:
        t.priority = body.priority
        changes.append(f"priority → {body.priority}")
    audit.log(db, category="status", action="task_updated", request_id=t.request_id, actor=user,
              detail=f"{t.key}: {', '.join(changes)}")
    # Follow-up: when every task of a request is done, ask the requester to validate.
    if t.request_id:
        siblings = list(db.scalars(select(EngineeringTask).where(EngineeringTask.request_id == t.request_id)))
        req = db.get(Request, t.request_id)
        if siblings and all(s.status == "done" for s in siblings) and req.status not in (RequestStatus.RESOLVED, RequestStatus.CLOSED):
            orchestrator.mark_resolved(req)
            req.pending_actions = ["Requester to validate the delivered solution against the original problem"]
            audit.notify(db, req.requester_id, f"{req.key}: all tasks are done – please validate the solution", req.id)
            orchestrator._say(db, req, "All engineering tasks are done. Please check that this solves the original problem; "
                                       "if not, reopen it and say what is still wrong.", "summary")
        elif any(s.status == "blocked" for s in siblings):
            blockers = list(req.blockers or [])
            for s in siblings:
                msg = f"Task {s.key} is blocked"
                if s.status == "blocked" and msg not in blockers:
                    blockers.append(msg)
            req.blockers = blockers
    db.commit()
    return serializers.task(db, t)
