"""Demo seed: users, knowledge base (incl. outdated and draft rules), a resolved
historical issue for duplicate detection, and an approved historical PRD used
for the conflicting-stakeholder scenario. Idempotent."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from .agent import pm
from .knowledge import store
from .models import Message, Prd, PrdVersion, Request, RequestStatus, Requirement, Role, User
from .security import hash_password

DEMO_PASSWORD = "demo1234"
USERS = [
    ("admin@resolveai.dev", "Aarav Mehta", "Platform Admin", Role.ADMIN),
    ("engineer@resolveai.dev", "Neha Kapoor", "Backend Engineer (on-call)", Role.ENGINEER),
    ("ops@resolveai.dev", "Rohan Sharma", "Collections Operations Manager", Role.BUSINESS),
    ("opshead@resolveai.dev", "Anita Rao", "Head of Operations", Role.BUSINESS),
    ("compliance@resolveai.dev", "Farah Khan", "Compliance Officer", Role.BUSINESS),
]


def seed(db: Session) -> None:
    if db.scalars(select(User)).first():
        return
    users = {}
    for email, name, title, role in USERS:
        u = User(email=email, name=name, title=title, role=role, password_hash=hash_password(DEMO_PASSWORD))
        db.add(u)
        users[email] = u
    db.flush()

    # ---- business rules (with an outdated and a draft version)
    old = store.add_item(db, kind="business_rule", title="BR-COMP-001 v1: Customer contact window 08:00–20:00",
                         content="Agents may call borrowers between 08:00 and 20:00 local time.",
                         tags=["compliance", "calling hours", "dialer"], rule_key="BR-COMP-001", version=1,
                         valid_from="2023-01-01", source_ref="Compliance policy 2023",
                         data={"window_start": "08:00", "window_end": "20:00", "timezone": "Asia/Kolkata"})
    new = store.add_item(db, kind="business_rule", title="BR-COMP-001 v2: Customer contact window 08:00–19:00",
                         content="Agents may contact borrowers only between 08:00 and 19:00 local time, in line with RBI "
                                 "conduct guidance for recovery agents (sample rule for this demo; verify before real use). "
                                 "The dialer enforces it via config/calling_policy.json. Changes need Compliance approval.",
                         tags=["compliance", "calling hours", "dialer", "evening calls"], rule_key="BR-COMP-001", version=2,
                         valid_from="2026-04-01", source_ref="Compliance policy 2026-04",
                         data={"window_start": "08:00", "window_end": "19:00", "timezone": "Asia/Kolkata", "owner": "compliance"})
    store.supersede(db, old, new)
    store.add_item(db, kind="business_rule", title="BR-METRIC-004: What counts as collected money",
                   content="Dashboard 'collected amount' counts only payments with status SUCCESS. FAILED, PENDING and "
                           "REVERSED (chargeback) payments are excluded. Finance reconciliation uses the same definition.",
                   tags=["dashboard", "collection", "finance"], rule_key="BR-METRIC-004", valid_from="2025-06-01")
    r7a = store.add_item(db, kind="business_rule", title="BR-METRIC-007 v1: Recovery credited to current account owner",
                         content="Recovery rate credits payments to the agent who currently owns the account.",
                         tags=["leaderboard", "recovery rate"], rule_key="BR-METRIC-007", version=1, valid_from="2024-01-01")
    r7b = store.add_item(db, kind="business_rule", title="BR-METRIC-007 v2: Recovery credited to the collecting agent",
                         content="Recovery rate = amount collected by the agent (payments.collected_by) / dues of accounts the "
                                 "agent holds. Credit stays with the collecting agent after reallocation. Rates above 100% "
                                 "indicate a data or attribution error.",
                         tags=["leaderboard", "recovery rate", "attribution"], rule_key="BR-METRIC-007", version=2,
                         valid_from="2026-10-01")
    store.supersede(db, r7a, r7b)
    store.add_item(db, kind="business_rule", status="draft",
                   title="BR-DATA-002 (draft): Crediting legacy payments without a collector",
                   content="Proposal under discussion: payments imported without a collector (legacy_import) are credited "
                           "to the account's current owner. Not approved by Collections leadership.",
                   tags=["legacy", "attribution", "leaderboard", "collector"], rule_key="BR-DATA-002", valid_from=None,
                   data={"policy": "credit_current_owner_when_collector_missing"})

    # ---- product documentation (existing capabilities)
    for title, content, tags in [
        ("Dialer capabilities", "Progressive auto-dial, disposition codes, call recording with a per-customer consent flag, "
                                "calling-window guard (BR-COMP-001). No predictive pacing yet.", ["dialer", "call", "agent"]),
        ("CRM account timeline", "Shows payments, promises-to-pay and past dispositions. After-call notes are typed as free text "
                                 "by agents; there is no template or summarisation.", ["crm", "notes", "agent", "after-call"]),
        ("Speech-to-text", "Not available today. Call recordings are stored for 180 days; no transcription integration.",
         ["call recording", "transcription", "ai", "notes"]),
        ("Reports module", "Daily collection report export (CSV) for ops managers. Introduced by PRD 'Downloadable collection reports'.",
         ["reports", "export", "csv"]),
    ]:
        store.add_item(db, kind="product_doc", title=title, content=content, tags=tags)

    # ---- historical resolved issue (duplicate detection)
    now = datetime.now(timezone.utc)
    ops = users["ops@resolveai.dev"]
    wa = Request(key="RQ-0001", title="Customers are not receiving WhatsApp payment reminders",
                 description="Customers are not receiving WhatsApp payment reminder messages since yesterday.",
                 requester_id=ops.id, owner_id=users["engineer@resolveai.dev"].id, status=RequestStatus.CLOSED,
                 category="config_operational", confidence=0.9, context={"seeded": True},
                 created_at=now - timedelta(days=27), resolved_at=now - timedelta(days=26))
    db.add(wa)
    db.flush()
    db.add(Message(request_id=wa.id, role="user", author_id=ops.id, content=wa.description))
    store.add_item(db, kind="resolved_issue", title="RQ-0001: WhatsApp payment reminders not delivered",
                   content="Customers were not receiving WhatsApp payment reminder messages. Root cause: the Meta template "
                           "'payment_reminder_v3' was rejected after a content edit, so sends failed. Resolution: template "
                           "re-submitted and approved; configuration issue, no code change.",
                   tags=["whatsapp", "message", "reminder", "template"], data={"request_id": wa.id, "category": "config_operational"})
    store.add_item(db, kind="resolved_issue", title="Dialer slow during peak hours (Nov 2026)",
                   content="Dialer screen took 8–12 s to load between 10:00 and 12:00. Root cause: database connection pool "
                           "exhausted; pool size raised from 10 to 40.", tags=["dialer", "latency", "slow"])
    store.add_item(db, kind="misclassification", title="Report download button missing for team leads: Bug → Configuration",
                   content="Team leads cannot see the download report button on the reports page.",
                   data={"original": "bug", "corrected_to": "config_operational", "reason": "Role permission not granted"})

    # ---- historical approved PRD with agreed requirements (scenario 4)
    head = users["opshead@resolveai.dev"]
    rq = Request(key="RQ-0002", title="We need an option to download collection reports",
                 description="We need an option to download collection reports for team leads.",
                 requester_id=head.id, status=RequestStatus.IN_PROGRESS, category="new_feature", confidence=0.88,
                 context={"seeded": True, "phase": "prd"}, created_at=now - timedelta(days=12))
    db.add(rq)
    db.flush()
    store.add_item(db, kind="open_request", title=f"{rq.key}: {rq.title}", content=rq.description, tags=["open"],
                   data={"request_id": rq.id, "key": rq.key})
    sections = {
        "problem_statement": "Team leads rebuild the daily collection report by hand from the dashboard, taking ~45 minutes a day.",
        "target_users": "Collection team leads and operations managers",
        "current_workflow": "Copy numbers from the dashboard into a spreadsheet; call customers who promised to pay.",
        "pain_points": ["Manual copying", "Errors in hand-built reports"],
        "business_impact": ["~45 min per team lead per day saved (stakeholder estimate)"],
        "goals": {"goals": ["Downloadable daily report"], "non_goals": ["Custom report builder"]},
        "assumptions_challenged": [], "proposed_solution": "Daily collection report download (CSV) from the reports page.",
        "alternatives": [{"option": "Scheduled email of the report", "pros": "No clicks", "cons": "Email of customer data",
                          "decision": "considered"}],
        "existing_capabilities": [], "edge_cases": ["Report with more than 50,000 rows"],
        "acceptance_criteria": ["Given a team lead on the reports page, when they click Download, then a CSV for the selected day downloads within 10 s."],
        "success_metrics": [{"metric": "Time spent on daily reporting", "baseline": "45 min", "target": "< 5 min",
                             "measurement": "Survey + usage", "type": "primary"}],
        "open_questions": [], "rollout": ["Release to all team leads"],
    }
    prd = Prd(request_id=rq.id, title="PRD: Downloadable collection reports", status="approved", current_version=1,
              approved_version=1, owner_id=head.id, sections=sections, created_at=now - timedelta(days=11))
    db.add(prd)
    db.flush()
    db.add(PrdVersion(prd_id=prd.id, version=1, sections=sections, author="Anita Rao", change_note="Approved by Head of Operations"))
    for key, text in [("REQ-01", "Team leads can download the daily collection report as a CSV file."),
                      ("REQ-02", "The exported report must include the customer's full phone number so team leads can call back.")]:
        db.add(Requirement(prd_id=prd.id, key=key, statement=text, stakeholder_name="Anita Rao",
                           stakeholder_role="Head of Operations", status="agreed", created_by_id=head.id))
    db.flush()
    pm.generate_tasks(db, prd)
    store.add_item(db, kind="prd", title=prd.title, content=sections["problem_statement"] + " " + sections["proposed_solution"],
                   tags=["reports", "export", "approved"], data={"prd_id": prd.id})
    db.commit()
