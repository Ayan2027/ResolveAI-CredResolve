from collectly.services.leaderboard import agent_recovery
from conftest import add_account, add_agent, add_payment


def _by_agent(rows):
    return {r["agent_id"]: r for r in rows}


def test_recovery_rate_for_reassigned_accounts(conn):
    """ACC2 moved from AG01 to AG02 mid-window; each agent keeps credit for what they collected."""
    add_agent(conn, "AG01")
    add_agent(conn, "AG02")
    add_account(conn, "ACC1", "AG01", 8000)
    add_account(conn, "ACC2", "AG02", 4000)  # currently held by AG02
    add_payment(conn, "P1", "ACC1", 2500, day="2026-12-02", collected_by="AG01")
    add_payment(conn, "P2", "ACC2", 2500, day="2026-12-03", collected_by="AG01")  # before reassignment
    add_payment(conn, "P3", "ACC2", 3000, day="2026-12-10", collected_by="AG02")
    rows = _by_agent(agent_recovery(conn, "2026-12-01", "2026-12-14"))
    assert rows["AG01"]["recovery_rate_pct"] == 62.5
    assert rows["AG02"]["recovery_rate_pct"] == 75.0


def test_recovery_rate_for_clean_data(conn):
    add_agent(conn, "AG01")
    add_account(conn, "ACC1", "AG01", 10000)
    add_payment(conn, "P1", "ACC1", 2000, collected_by="AG01")
    add_payment(conn, "P2", "ACC1", 1000, "FAILED", collected_by="AG01")
    rows = _by_agent(agent_recovery(conn, "2026-12-01", "2026-12-14"))
    assert rows["AG01"]["recovery_rate_pct"] == 20.0


def test_leaderboard_reconciles_with_payments(conn):
    """Every successful payment in the window must appear on the leaderboard exactly once."""
    add_agent(conn, "AG01")
    add_agent(conn, "AG02")
    add_account(conn, "ACC1", "AG01", 10000)
    add_account(conn, "ACC2", "AG02", 10000)
    add_payment(conn, "P1", "ACC1", 2000, collected_by="AG01")
    add_payment(conn, "P2", "ACC2", 3000, collected_by="AG02")
    add_payment(conn, "P3", "ACC1", 1500, collected_by=None, source="legacy_import")
    rows = agent_recovery(conn, "2026-12-01", "2026-12-14")
    expected = conn.execute(
        "SELECT SUM(amount) FROM payments WHERE status='SUCCESS' AND payment_date BETWEEN ? AND ?",
        ["2026-12-01", "2026-12-14"]).fetchone()[0]
    assert sum(r["collected"] for r in rows) == expected
