import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from collectly import db  # noqa: E402


@pytest.fixture
def conn():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    db.init_schema(c)
    yield c
    c.close()


def add_agent(conn, agent_id, region="North"):
    conn.execute("INSERT INTO agents VALUES (?,?,?,1)", (agent_id, f"Agent {agent_id}", region))


def add_account(conn, acc_id, agent_id, due, region="North"):
    conn.execute("INSERT INTO accounts VALUES (?,?,?,?,?,?,?)",
                 (acc_id, "Test Customer", "9000000000", region, agent_id, due, 45))


def add_payment(conn, pid, acc_id, amount, status="SUCCESS", day="2026-12-03", collected_by=None,
                source="gateway"):
    conn.execute("INSERT INTO payments VALUES (?,?,?,?,?,?,?,?)",
                 (pid, acc_id, amount, status, day, collected_by, "UPI", source))
