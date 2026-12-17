"""Knowledge base: persistence + vector retrieval with explicit staleness flags."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import KnowledgeItem
from .embeddings import cosine, get_embedder


def add_item(db: Session, *, kind: str, title: str, content: str, tags: list[str] | None = None,
             status: str = "current", rule_key: str | None = None, version: int = 1,
             valid_from: str | None = None, valid_to: str | None = None, source_ref: str | None = None,
             data: dict | None = None) -> KnowledgeItem:
    item = KnowledgeItem(kind=kind, title=title, content=content, tags=tags or [], status=status,
                         rule_key=rule_key, version=version, valid_from=valid_from, valid_to=valid_to,
                         source_ref=source_ref, data=data or {},
                         embedding=get_embedder().embed(f"{title}. {content} {' '.join(tags or [])}"))
    db.add(item)
    db.flush()
    return item


def supersede(db: Session, old: KnowledgeItem, new: KnowledgeItem, valid_to: str | None = None) -> None:
    old.status = "outdated"
    old.superseded_by_id = new.id
    old.valid_to = valid_to or new.valid_from


def describe_freshness(db: Session, item: KnowledgeItem) -> dict:
    """Explain whether an item can be treated as current truth."""
    flags: list[str] = []
    trust = "current"
    if item.status == "outdated":
        trust = "outdated"
        msg = "OUTDATED – must not be used as current truth"
        if item.superseded_by_id:
            newer = db.get(KnowledgeItem, item.superseded_by_id)
            if newer:
                msg += f"; superseded by #{newer.id} '{newer.title}' (v{newer.version}, from {newer.valid_from})"
        flags.append(msg)
    elif item.status == "draft":
        trust = "unapproved"
        flags.append("DRAFT – not approved, cannot override current rules")
    elif item.status == "disputed":
        trust = "disputed"
        flags.append("DISPUTED – conflicting sources, needs owner confirmation")
    if item.rule_key and item.status == "current":
        others = db.scalars(select(KnowledgeItem).where(
            KnowledgeItem.rule_key == item.rule_key, KnowledgeItem.status == "current",
            KnowledgeItem.id != item.id)).all()
        if others:
            trust = "conflicting"
            flags.append("CONFLICT – other current items share rule " + item.rule_key + ": "
                         + ", ".join(f"#{o.id}" for o in others))
    return {"trust": trust, "flags": flags}


def search(db: Session, query: str, *, kinds: list[str] | None = None, top_k: int = 5,
           min_score: float = 0.05, include_outdated: bool = True) -> list[dict]:
    qvec = get_embedder().embed(query)
    stmt = select(KnowledgeItem)
    if kinds:
        stmt = stmt.where(KnowledgeItem.kind.in_(kinds))
    scored = []
    for item in db.scalars(stmt):
        if not include_outdated and item.status == "outdated":
            continue
        # Long documents dilute lexical vectors; the title is the distilled statement of the issue.
        score = max(cosine(qvec, item.embedding), 0.95 * cosine(qvec, get_embedder().embed(item.title.split(":", 1)[-1])))
        if item.status in ("outdated", "draft"):
            score *= 0.85  # freshness-aware ranking: stale/unapproved knowledge ranks below current knowledge
        if score >= min_score:
            scored.append((score, item))
    scored.sort(key=lambda x: x[0], reverse=True)
    results = []
    for score, item in scored[:top_k]:
        fresh = describe_freshness(db, item)
        results.append({
            "id": item.id, "kind": item.kind, "title": item.title, "content": item.content,
            "status": item.status, "rule_key": item.rule_key, "version": item.version,
            "valid_from": item.valid_from, "valid_to": item.valid_to, "score": round(score, 3),
            "trust": fresh["trust"], "flags": fresh["flags"], "data": item.data, "tags": item.tags,
        })
    return results


def serialize(db: Session, item: KnowledgeItem) -> dict:
    fresh = describe_freshness(db, item)
    return {"id": item.id, "kind": item.kind, "title": item.title, "content": item.content, "tags": item.tags,
            "status": item.status, "rule_key": item.rule_key, "version": item.version,
            "valid_from": item.valid_from, "valid_to": item.valid_to, "superseded_by_id": item.superseded_by_id,
            "source_ref": item.source_ref, "data": item.data, "trust": fresh["trust"], "flags": fresh["flags"],
            "created_at": item.created_at.isoformat() if item.created_at else None}
