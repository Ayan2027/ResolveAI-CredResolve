"""Collection dashboard service.

Feeds the headline tiles of the collection dashboard: amount collected in a
window, number of payments and collection efficiency against total dues.
"""
import sqlite3


def collection_summary(conn: sqlite3.Connection, date_from: str, date_to: str,
                       region: str | None = None) -> dict:
    """Headline numbers for the collection dashboard.

    collected_amount is the money collected from customers between date_from
    and date_to (inclusive, ISO dates).
    """
    sql = """
        SELECT COUNT(p.id) AS payment_count,
               COALESCE(SUM(p.amount), 0) AS collected_amount
        FROM payments p
        JOIN accounts a ON a.id = p.account_id
        WHERE p.payment_date BETWEEN ? AND ?
    """
    params: list = [date_from, date_to]
    if region:
        sql += " AND a.region = ?"
        params.append(region)
    row = conn.execute(sql, params).fetchone()

    due_sql = "SELECT COALESCE(SUM(amount_due), 0) FROM accounts"
    due_params: list = []
    if region:
        due_sql += " WHERE region = ?"
        due_params.append(region)
    total_due = conn.execute(due_sql, due_params).fetchone()[0]

    collected = row["collected_amount"]
    efficiency = round(collected / total_due * 100, 2) if total_due else 0.0
    return {
        "date_from": date_from,
        "date_to": date_to,
        "region": region or "ALL",
        "payment_count": row["payment_count"],
        "collected_amount": collected,
        "total_due": total_due,
        "collection_efficiency_pct": efficiency,
    }
