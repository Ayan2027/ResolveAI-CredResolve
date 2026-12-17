from collectly.services.dashboard import collection_summary
from conftest import add_account, add_agent, add_payment


def _base(conn):
    add_agent(conn, "AG01", "North")
    add_agent(conn, "AG03", "South")
    add_account(conn, "ACC1", "AG01", 10000, "North")
    add_account(conn, "ACC2", "AG03", 10000, "South")


def test_summary_counts_only_successful_payments(conn):
    _base(conn)
    add_payment(conn, "P1", "ACC1", 1000, "SUCCESS", collected_by="AG01")
    add_payment(conn, "P2", "ACC1", 2000, "SUCCESS", collected_by="AG01")
    add_payment(conn, "P3", "ACC1", 500, "FAILED", collected_by="AG01")
    add_payment(conn, "P4", "ACC2", 700, "REVERSED", collected_by="AG03")
    result = collection_summary(conn, "2026-12-01", "2026-12-07")
    assert result["collected_amount"] == 3000
    assert result["payment_count"] == 2


def test_summary_respects_date_range(conn):
    _base(conn)
    add_payment(conn, "P1", "ACC1", 1000, day="2026-12-01", collected_by="AG01")
    add_payment(conn, "P2", "ACC1", 2000, day="2026-12-09", collected_by="AG01")
    result = collection_summary(conn, "2026-12-01", "2026-12-07")
    assert result["collected_amount"] == 1000


def test_summary_region_filter(conn):
    _base(conn)
    add_payment(conn, "P1", "ACC1", 1000, collected_by="AG01")
    add_payment(conn, "P2", "ACC2", 4000, collected_by="AG03")
    result = collection_summary(conn, "2026-12-01", "2026-12-07", region="South")
    assert result["collected_amount"] == 4000
    assert result["total_due"] == 10000
    assert result["collection_efficiency_pct"] == 40.0
