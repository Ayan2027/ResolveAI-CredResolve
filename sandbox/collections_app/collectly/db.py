"""Database helpers for the Collectly sandbox (SQLite)."""
import os
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SCHEMA = """
CREATE TABLE IF NOT EXISTS agents (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    region TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS accounts (
    id TEXT PRIMARY KEY,
    customer_name TEXT NOT NULL,
    phone TEXT NOT NULL,
    region TEXT NOT NULL,
    assigned_agent_id TEXT REFERENCES agents(id),
    amount_due INTEGER NOT NULL,
    dpd INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS allocation_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id TEXT NOT NULL REFERENCES accounts(id),
    agent_id TEXT NOT NULL REFERENCES agents(id),
    assigned_from TEXT NOT NULL,
    assigned_to TEXT
);
CREATE TABLE IF NOT EXISTS payments (
    id TEXT PRIMARY KEY,
    account_id TEXT NOT NULL REFERENCES accounts(id),
    amount INTEGER NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('SUCCESS','FAILED','REVERSED','PENDING')),
    payment_date TEXT NOT NULL,
    collected_by TEXT REFERENCES agents(id),
    channel TEXT NOT NULL DEFAULT 'UPI',
    source TEXT NOT NULL DEFAULT 'gateway'
);
CREATE TABLE IF NOT EXISTS call_attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id TEXT NOT NULL,
    agent_id TEXT NOT NULL,
    attempted_at TEXT NOT NULL,
    outcome TEXT NOT NULL,
    block_reason TEXT
);
"""


def db_path() -> str:
    return os.environ.get("COLLECTLY_DB", str(ROOT / "data" / "sandbox.db"))


def connect(path: str | None = None, read_only: bool = False) -> sqlite3.Connection:
    target = path or db_path()
    if read_only:
        conn = sqlite3.connect(f"file:{target}?mode=ro", uri=True)
    else:
        conn = sqlite3.connect(target)
    conn.row_factory = sqlite3.Row
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.commit()
