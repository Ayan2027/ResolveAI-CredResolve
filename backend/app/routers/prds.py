from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import serializers
from ..agent import conflicts, orchestrator, pm
from ..db import get_db
from ..models import Conflict, Prd, Request, User
from ..security import can, current_user, require_permission

router = APIRouter(prefix="/api", tags=["prd"])


class PrdEdit(BaseModel):
    sections: dict
    note: str = ""


class RequirementIn(BaseModel):
    statement: str = Field(min_length=5, max_length=1000)
    stakeholder_name: str = Field(min_length=2)
    stakeholder_role: str = ""


class ResolveIn(BaseModel):
    decision: str  # keep_existing | accept_new | merge
    note: str = Field(min_length=3)
    merged_statement: str | None = None


@router.get("/prds")
def list_prds(db: Session = Depends(get_db), user: User = Depends(current_user)):
    return [serializers.prd(db, p, full=False) for p in db.scalars(select(Prd).order_by(Prd.id.desc()))]


@router.get("/prds/{prd_id}")
def get_prd(prd_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    prd = db.get(Prd, prd_id)
    if not prd:
        raise HTTPException(404, "PRD not found")
    return serializers.prd(db, prd)


@router.put("/prds/{prd_id}")
def edit(prd_id: int, body: PrdEdit, db: Session = Depends(get_db), user: User = Depends(require_permission("prd.edit"))):
    prd = db.get(Prd, prd_id)
    if not prd:
        raise HTTPException(404, "PRD not found")
    unknown = [k for k in body.sections if k not in dict(pm.SECTION_ORDER) and k != "constraints"]
    if unknown:
        raise HTTPException(422, f"Unknown sections: {unknown}")
    res = pm.edit_prd(db, prd, body.sections, user, body.note)
    if res.get("reopened"):
        pm.request_approval(db, prd, by=user.name)
    db.commit()
    return serializers.prd(db, prd) | {"edit_result": res}


@router.post("/prds/{prd_id}/submit")
def submit(prd_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    prd = db.get(Prd, prd_id)
    if not prd:
        raise HTTPException(404, "PRD not found")
    pm.request_approval(db, prd, by=user.name)
    db.commit()
    return serializers.prd(db, prd)


@router.post("/prds/{prd_id}/requirements")
def add_requirement(prd_id: int, body: RequirementIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    prd = db.get(Prd, prd_id)
    if not prd:
        raise HTTPException(404, "PRD not found")
    req, found = conflicts.add_requirement(db, prd, body.statement, body.stakeholder_name, body.stakeholder_role, user)
    request = db.get(Request, prd.request_id) if prd.request_id else None
    if request:
        if found:
            request.blockers = list(request.blockers or []) + [f"Open requirement conflict on PRD #{prd.id}: {c.aspect}" for c in found]
            lines = []
            for c in found:
                cd = serializers.conflict(db, c)
                lines.append(f"**Conflict on {c.aspect}**\n- {cd['existing']['key']} ({cd['existing']['stakeholder_name']}, "
                             f"{cd['existing']['stakeholder_role']}, *{cd['existing']['status']}*): \"{cd['existing']['statement']}\"\n"
                             f"- {cd['new']['key']} ({cd['new']['stakeholder_name']}, {cd['new']['stakeholder_role']}): "
                             f"\"{cd['new']['statement']}\"\n- What conflicts: {c.description}")
            orchestrator._say(db, request, "I found a conflict with an already agreed requirement, so I have **not** changed the PRD.\n\n"
                              + "\n\n".join(lines) + "\n\nThe agreed requirement stays in force until an Admin (or the PRD owner) "
                              "decides: keep the existing one, accept the new one, or approve a merged wording. "
                              "Options: mask the number in exports but keep click-to-call inside the app, or restrict full numbers "
                              "to a role with an audit trail.", "conflict", prd_id=prd.id)
        else:
            orchestrator._say(db, request, f"Added {req.key} from {body.stakeholder_name}. No conflicts with existing requirements.",
                              "prd", prd_id=prd.id)
    db.commit()
    return {"requirement": serializers.requirement(req), "conflicts": [serializers.conflict(db, c) for c in found],
            "prd": serializers.prd(db, prd)}


@router.post("/conflicts/{conflict_id}/resolve")
def resolve(conflict_id: int, body: ResolveIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    c = db.get(Conflict, conflict_id)
    if not c:
        raise HTTPException(404, "Conflict not found")
    if c.status != "open":
        raise HTTPException(409, "Conflict already resolved")
    prd = db.get(Prd, c.prd_id)
    if not (can(user, "conflict.resolve") or prd.owner_id == user.id):
        raise HTTPException(403, "Only an Admin or the PRD owner can resolve requirement conflicts")
    try:
        conflicts.resolve(db, c, body.decision, body.note, user, body.merged_statement)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    request = db.get(Request, prd.request_id) if prd.request_id else None
    if request:
        request.blockers = [b for b in (request.blockers or []) if b != f"Open requirement conflict on PRD #{prd.id}: {c.aspect}"]
        orchestrator._say(db, request, f"Conflict '{c.aspect}' resolved by {user.name}: {body.decision.replace('_', ' ')}. "
                                       f"Rationale: {body.note}", "conflict", prd_id=prd.id)
    if prd.status == "changes_requested" and not any(x.status == "open" for x in db.scalars(select(Conflict).where(Conflict.prd_id == prd.id))):
        pm.edit_prd(db, prd, {"open_questions": list(prd.sections.get("open_questions", [])) +
                              [f"Resolved: {c.aspect} → {body.decision}"]}, user, f"Conflict #{c.id} resolved")
        pm.request_approval(db, prd, by=user.name)
    db.commit()
    return serializers.prd(db, prd)
