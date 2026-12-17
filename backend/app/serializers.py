"""Model → JSON helpers for the API."""
from datetime import timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import (Approval, AuditLog, Category, ClassificationRecord, Conflict, EngineeringTask, Investigation, Message, Prd,
                     PrdVersion, PullRequest, Request, Requirement, ToolCall, User)


def _iso(dt):
    """SQLite drops tzinfo; every stored timestamp is UTC, so say so explicitly."""
    if not dt:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


def user(u: User | None) -> dict | None:
    if not u:
        return None
    return {"id": u.id, "email": u.email, "name": u.name, "title": u.title, "role": u.role, "active": u.active}


def request_summary(db: Session, r: Request) -> dict:
    owner = db.get(User, r.owner_id) if r.owner_id else None
    requester = db.get(User, r.requester_id)
    return {"id": r.id, "key": r.key, "title": r.title, "description": r.description, "status": r.status,
            "category": r.category, "category_label": Category.LABELS.get(r.category, r.category),
            "confidence": r.confidence, "priority": r.priority,
            "requester": user(requester), "owner": user(owner) if owner else {"name": "ResolveAI agent", "role": "agent"},
            "pending_actions": r.pending_actions or [], "blockers": r.blockers or [],
            "duplicate_of_id": r.duplicate_of_id, "created_at": _iso(r.created_at), "updated_at": _iso(r.updated_at),
            "resolved_at": _iso(r.resolved_at), "phase": (r.context or {}).get("phase")}


def message(m: Message) -> dict:
    return {"id": m.id, "role": m.role, "content": m.content, "meta": m.meta, "created_at": _iso(m.created_at),
            "author": user(m.author) if m.author else None}


def classification(c: ClassificationRecord) -> dict:
    return {"id": c.id, "category": c.category, "category_label": Category.LABELS.get(c.category, c.category),
            "confidence": c.confidence, "explanation": c.explanation, "evidence": c.evidence,
            "alternatives": [a | {"label": Category.LABELS.get(a["category"], a["category"])} for a in c.alternatives],
            "source": c.source, "stage": c.stage, "created_at": _iso(c.created_at)}


def tool_call(t: ToolCall) -> dict:
    return {"id": t.id, "tool": t.tool, "purpose": t.purpose, "args": t.args, "result": t.result, "ok": t.ok,
            "latency_ms": t.latency_ms, "created_at": _iso(t.created_at)}


def investigation(db: Session, inv: Investigation, with_calls: bool = True) -> dict:
    pr = db.scalars(select(PullRequest).where(PullRequest.investigation_id == inv.id)).first()
    st = inv.state or {}
    out = {"id": inv.id, "request_id": inv.request_id, "kind": inv.kind, "status": inv.status, "component": inv.component,
           "hypotheses": inv.hypotheses, "findings": inv.findings, "steps": inv.steps, "attempts": inv.attempts,
           "root_cause": inv.root_cause, "conclusion": inv.conclusion, "next_action": inv.next_action,
           "escalation_reason": inv.escalation_reason, "proposal": st.get("proposal"),
           "suggested_patch": st.get("suggested_patch"), "escalation_report": st.get("escalation_report"),
           "baseline": {k: st["baseline"][k] for k in ("passed", "failed")} if st.get("baseline") else None,
           "baseline_tests": st.get("baseline", {}).get("tests") if st.get("baseline") else None,
           "authorised_by": st.get("authorised_by"), "verdict": st.get("verdict"),
           "workspace": inv.workspace.rsplit("/", 1)[-1] if inv.workspace else None,
           "pull_request": pull_request(pr) if pr else None,
           "created_at": _iso(inv.created_at), "updated_at": _iso(inv.updated_at)}
    if with_calls:
        out["tool_calls"] = [tool_call(t) for t in db.scalars(select(ToolCall).where(ToolCall.investigation_id == inv.id)
                                                             .order_by(ToolCall.id))]
    return out


def pull_request(pr: PullRequest) -> dict:
    return {"id": pr.id, "investigation_id": pr.investigation_id, "request_id": pr.request_id, "title": pr.title,
            "branch": pr.branch, "diff": pr.diff, "body_md": pr.body_md, "test_summary": pr.test_summary,
            "status": pr.status, "review_comment": pr.review_comment, "created_at": _iso(pr.created_at)}


def approval(db: Session, a: Approval) -> dict:
    req = db.get(Request, a.request_id) if a.request_id else None
    return {"id": a.id, "kind": a.kind, "target_type": a.target_type, "target_id": a.target_id, "title": a.title,
            "summary": a.summary, "required_roles": a.required_roles, "status": a.status, "requested_by": a.requested_by,
            "decided_by": user(db.get(User, a.decided_by_id)) if a.decided_by_id else None, "comment": a.comment,
            "payload": a.payload, "request": {"id": req.id, "key": req.key, "title": req.title} if req else None,
            "created_at": _iso(a.created_at), "decided_at": _iso(a.decided_at)}


def requirement(r: Requirement) -> dict:
    return {"id": r.id, "key": r.key, "statement": r.statement, "stakeholder_name": r.stakeholder_name,
            "stakeholder_role": r.stakeholder_role, "status": r.status, "created_at": _iso(r.created_at)}


def conflict(db: Session, c: Conflict) -> dict:
    return {"id": c.id, "aspect": c.aspect, "description": c.description, "status": c.status, "resolution": c.resolution,
            "resolution_note": c.resolution_note,
            "existing": requirement(db.get(Requirement, c.existing_requirement_id)),
            "new": requirement(db.get(Requirement, c.new_requirement_id)),
            "resolved_by": user(db.get(User, c.resolved_by_id)) if c.resolved_by_id else None,
            "resolved_at": _iso(c.resolved_at), "created_at": _iso(c.created_at)}


def prd(db: Session, p: Prd, full: bool = True) -> dict:
    req = db.get(Request, p.request_id) if p.request_id else None
    out = {"id": p.id, "title": p.title, "status": p.status, "current_version": p.current_version,
           "approved_version": p.approved_version, "request": {"id": req.id, "key": req.key} if req else None,
           "owner": user(db.get(User, p.owner_id)) if p.owner_id else None, "updated_at": _iso(p.updated_at),
           "open_conflicts": len([c for c in db.scalars(select(Conflict).where(Conflict.prd_id == p.id, Conflict.status == "open"))])}
    if full:
        out["sections"] = p.sections
        out["versions"] = [{"version": v.version, "author": v.author, "change_note": v.change_note, "created_at": _iso(v.created_at),
                            "sections": v.sections}
                           for v in db.scalars(select(PrdVersion).where(PrdVersion.prd_id == p.id).order_by(PrdVersion.version))]
        out["requirements"] = [requirement(r) for r in db.scalars(select(Requirement).where(Requirement.prd_id == p.id).order_by(Requirement.id))]
        out["conflicts"] = [conflict(db, c) for c in db.scalars(select(Conflict).where(Conflict.prd_id == p.id).order_by(Conflict.id))]
        out["tasks"] = [task(db, t) for t in db.scalars(select(EngineeringTask).where(EngineeringTask.prd_id == p.id).order_by(EngineeringTask.id))]
        out["approvals"] = [approval(db, a) for a in db.scalars(select(Approval).where(Approval.kind == "prd", Approval.target_id == p.id)
                                                                 .order_by(Approval.id))]
    return out


def task(db: Session, t: EngineeringTask) -> dict:
    req = db.get(Request, t.request_id) if t.request_id else None
    return {"id": t.id, "key": t.key, "title": t.title, "description": t.description, "priority": t.priority,
            "acceptance_criteria": t.acceptance_criteria, "status": t.status, "estimate_days": t.estimate_days,
            "depends_on": t.depends_on, "assignee": user(db.get(User, t.assignee_id)) if t.assignee_id else None,
            "prd_id": t.prd_id, "request": {"id": req.id, "key": req.key} if req else None, "updated_at": _iso(t.updated_at)}


def audit_entry(a: AuditLog) -> dict:
    return {"id": a.id, "request_id": a.request_id, "actor_type": a.actor_type, "actor": a.actor, "category": a.category,
            "action": a.action, "detail": a.detail, "data": a.data, "created_at": _iso(a.created_at)}
