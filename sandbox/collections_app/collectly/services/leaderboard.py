"""Agent leaderboard: recovery rate per collection agent."""
import sqlite3


def agent_recovery(conn: sqlite3.Connection, date_from: str, date_to: str) -> list[dict]:
    """Recovery rate per agent for the window.

    recovery_rate_pct = amount the agent collected / dues of the accounts the
    agent currently holds * 100.
    """
    agents = conn.execute(
        "SELECT id, name, region FROM agents WHERE active = 1 ORDER BY id"
    ).fetchall()
    rows = []
    for agent in agents:
        due = conn.execute(
            "SELECT COALESCE(SUM(amount_due), 0) FROM accounts WHERE assigned_agent_id = ?",
            [agent["id"]],
        ).fetchone()[0]
        collected = conn.execute(
            """
            SELECT COALESCE(SUM(p.amount), 0)
            FROM payments p
            JOIN accounts a ON a.id = p.account_id
            WHERE a.assigned_agent_id = ?
              AND p.status = 'SUCCESS'
              AND p.payment_date BETWEEN ? AND ?
            """,
            [agent["id"], date_from, date_to],
        ).fetchone()[0]
        rate = round(collected / due * 100, 2) if due else 0.0
        rows.append({
            "agent_id": agent["id"],
            "agent_name": agent["name"],
            "region": agent["region"],
            "assigned_due": due,
            "collected": collected,
            "recovery_rate_pct": rate,
        })
    return rows
