"""HTTP API of the Collectly sandbox."""
from datetime import datetime

from fastapi import FastAPI, HTTPException, Query

from . import db
from .services.dashboard import collection_summary
from .services.dialer import is_call_allowed, load_policy
from .services.leaderboard import agent_recovery

app = FastAPI(title="Collectly sandbox API", version="1.4.0")


@app.get("/health")
def health():
    return {"status": "ok", "service": "collectly", "version": "1.4.0"}


@app.get("/api/dashboard/summary")
def dashboard_summary(date_from: str = Query(alias="from"), date_to: str = Query(alias="to"),
                      region: str | None = None):
    with db.connect(read_only=True) as conn:
        return collection_summary(conn, date_from, date_to, region)


@app.get("/api/leaderboard")
def leaderboard(date_from: str = Query(alias="from"), date_to: str = Query(alias="to")):
    with db.connect(read_only=True) as conn:
        return {"rows": agent_recovery(conn, date_from, date_to)}


@app.get("/api/dialer/can-call")
def can_call(at: str, account_id: str | None = None):
    try:
        moment = datetime.fromisoformat(at)
    except ValueError as exc:
        raise HTTPException(400, f"invalid datetime: {at}") from exc
    policy = load_policy()
    allowed, reason = is_call_allowed(moment, policy)
    return {"at": at, "account_id": account_id, "allowed": allowed, "reason": reason,
            "policy": {k: policy[k] for k in ("timezone", "window_start", "window_end", "source_rule")}}


@app.get("/api/accounts/{account_id}")
def account(account_id: str):
    with db.connect(read_only=True) as conn:
        row = conn.execute("SELECT * FROM accounts WHERE id = ?", [account_id]).fetchone()
        if not row:
            raise HTTPException(404, "account not found")
        payments = conn.execute(
            "SELECT * FROM payments WHERE account_id = ? ORDER BY payment_date", [account_id]
        ).fetchall()
        return {"account": dict(row), "payments": [dict(p) for p in payments]}
