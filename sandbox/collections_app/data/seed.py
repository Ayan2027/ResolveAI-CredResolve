"""Deterministic seed for the Collectly sandbox: database + application log.

Data covers 1–14 Dec 2026. Running it twice gives identical output.
"""
import os
import random
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from collectly import db  # noqa: E402

AGENTS = [
    ("AG01", "Priya Sharma", "North"),
    ("AG02", "Rahul Verma", "North"),
    ("AG03", "Sana Iqbal", "South"),
    ("AG04", "Vikram Rao", "West"),
    ("AG05", "Meera Das", "East"),
]
FIRST = ["Amit", "Neha", "Ravi", "Pooja", "Karan", "Divya", "Arjun", "Sneha", "Manoj", "Kavya",
         "Rohit", "Anjali", "Suresh", "Ritu", "Deepak", "Isha"]
LAST = ["Gupta", "Singh", "Patel", "Reddy", "Nair", "Joshi", "Mehta", "Kumar", "Bose", "Iyer"]
START = date(2026, 12, 1)
DAYS = 14
REASSIGN_DATE = date(2026, 12, 8)


def seed(db_file: str | None = None, log_file: str | None = None) -> dict:
    rng = random.Random(42)
    db_file = db_file or os.environ.get("COLLECTLY_DB") or str(ROOT / "data" / "sandbox.db")
    log_file = log_file or str(ROOT / "logs" / "app.log")
    Path(db_file).parent.mkdir(parents=True, exist_ok=True)
    Path(log_file).parent.mkdir(parents=True, exist_ok=True)
    if os.path.exists(db_file):
        os.remove(db_file)
    conn = db.connect(db_file)
    db.init_schema(conn)
    logs: list[tuple[datetime, str]] = []

    conn.executemany("INSERT INTO agents VALUES (?,?,?,1)", AGENTS)

    accounts = []
    # AG02 (Rahul) joined on 1 Dec with a small book of three accounts.
    veteran = [a for a in AGENTS if a[0] != "AG02"]
    for i in range(60):
        if i in (5, 25, 45):
            agent_id, _, region = AGENTS[1]
        else:
            agent_id, _, region = veteran[i % len(veteran)]
        acc_id = f"ACC{1001 + i}"
        name = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
        phone = f"9{rng.randint(100000000, 999999999)}"
        # amount_due is the outstanding balance today.
        due = rng.randrange(8000, 60000, 500) if agent_id != "AG02" else rng.randrange(15000, 25000, 500)
        accounts.append({"id": acc_id, "agent": agent_id, "region": region, "due": due})
        conn.execute("INSERT INTO accounts VALUES (?,?,?,?,?,?,?)",
                     (acc_id, name, phone, region, agent_id, due, rng.randint(30, 120)))
        conn.execute("INSERT INTO allocation_history (account_id, agent_id, assigned_from) VALUES (?,?,?)",
                     (acc_id, agent_id, "2026-11-01"))

    # Workload rebalance: six AG01 accounts move to AG02 on 8 Dec.
    moved = [a for a in accounts if a["agent"] == "AG01"][:6]
    for acc in moved:
        # Nearly settled by Priya before the move: small outstanding balance remains.
        acc["due"] = rng.randrange(2500, 4000, 250)
        conn.execute("UPDATE accounts SET amount_due = ? WHERE id = ?", (acc["due"], acc["id"]))
        conn.execute("UPDATE allocation_history SET assigned_to = ? WHERE account_id = ? AND assigned_to IS NULL",
                     ((REASSIGN_DATE - timedelta(days=1)).isoformat(), acc["id"]))
        conn.execute("INSERT INTO allocation_history (account_id, agent_id, assigned_from) VALUES (?,?,?)",
                     (acc["id"], "AG02", REASSIGN_DATE.isoformat()))
        conn.execute("UPDATE accounts SET assigned_agent_id = 'AG02' WHERE id = ?", (acc["id"],))
        logs.append((datetime(2026, 12, 8, 9, 2, rng.randint(0, 59)),
                     f"INFO allocation reassigned account={acc['id']} from=AG01 to=AG02 reason=WORKLOAD_REBALANCE"))
    moved_ids = {a["id"] for a in moved}

    pay_n = 0
    for k, acc in enumerate(moved):
        pay_n += 1
        pid = f"PAY{20000 + pay_n}"
        d = START + timedelta(days=1 + k % 5)
        amount = rng.randrange(12000, 18000, 500)
        conn.execute("INSERT INTO payments VALUES (?,?,?,?,?,?,?,?)",
                     (pid, acc["id"], amount, "SUCCESS", d.isoformat(), "AG01", "NETBANKING", "gateway"))
        logs.append((datetime(d.year, d.month, d.day, 12, 10, k),
                     f"INFO payments.webhook payment_id={pid} account={acc['id']} amount={amount} status=SUCCESS "
                     f"channel=NETBANKING note=part_settlement agent=AG01"))
    for day in range(DAYS):
        d = START + timedelta(days=day)
        for _ in range(rng.randint(8, 13)):
            acc = rng.choice(accounts)
            pay_n += 1
            pid = f"PAY{20000 + pay_n}"
            amount = rng.randrange(500, 9000, 50)
            roll = rng.random()
            status = "SUCCESS" if roll < 0.82 else ("FAILED" if roll < 0.91 else "REVERSED")
            collector = acc["agent"]
            if acc["id"] in moved_ids:
                collector = "AG01" if d < REASSIGN_DATE else "AG02"
            channel = rng.choice(["UPI", "UPI", "NETBANKING", "CARD", "CASH_DEPOSIT"])
            conn.execute("INSERT INTO payments VALUES (?,?,?,?,?,?,?,?)",
                         (pid, acc["id"], amount, status, d.isoformat(), collector, channel, "gateway"))
            ts = datetime(d.year, d.month, d.day, rng.randint(9, 18), rng.randint(0, 59), rng.randint(0, 59))
            if status == "FAILED":
                reason = rng.choice(["INSUFFICIENT_FUNDS", "BANK_TIMEOUT", "MANDATE_EXPIRED"])
                logs.append((ts, f"ERROR payments.gateway payment_id={pid} account={acc['id']} amount={amount} "
                                 f"status=FAILED reason={reason}"))
            else:
                logs.append((ts, f"INFO payments.webhook payment_id={pid} account={acc['id']} amount={amount} "
                                 f"status=SUCCESS channel={channel}"))
            if status == "REVERSED":
                later = ts + timedelta(hours=rng.randint(2, 30))
                logs.append((later, f"WARN payments.webhook reversal received payment_id={pid} account={acc['id']} "
                                    f"amount={amount} original_status=SUCCESS new_status=REVERSED reason=CHARGEBACK"))

    # Legacy payments imported from the old system without a collector.
    for k in range(5):
        acc = accounts[(k * 7) % len(accounts)]
        pay_n += 1
        pid = f"PAY{20000 + pay_n}"
        d = START + timedelta(days=k % 3)
        amount = 1500 + k * 250
        conn.execute("INSERT INTO payments VALUES (?,?,?,?,?,?,?,?)",
                     (pid, acc["id"], amount, "SUCCESS", d.isoformat(), None, "CASH_DEPOSIT", "legacy_import"))
        logs.append((datetime(d.year, d.month, d.day, 6, 30, k),
                     f"WARN import.legacy payment_id={pid} account={acc['id']} amount={amount} "
                     f"collected_by=NULL source=legacy_import note=collector_not_available_in_old_system"))

    # Call attempts, including evening attempts blocked by the calling window.
    for day in range(DAYS):
        d = START + timedelta(days=day)
        for _ in range(6):
            acc = rng.choice(accounts)
            hour = rng.choice([9, 11, 13, 15, 17, 18, 19, 19, 20])
            minute = rng.randint(0, 59)
            at = datetime(d.year, d.month, d.day, hour, minute)
            if hour >= 19:
                conn.execute("INSERT INTO call_attempts (account_id, agent_id, attempted_at, outcome, block_reason) "
                             "VALUES (?,?,?,?,?)", (acc["id"], acc["agent"], at.isoformat(), "BLOCKED",
                                                    "OUTSIDE_CALLING_WINDOW"))
                logs.append((at, f"WARN dialer.guard call_blocked account={acc['id']} agent={acc['agent']} "
                                 f"local_time={at:%H:%M} tz=Asia/Kolkata reason=OUTSIDE_CALLING_WINDOW "
                                 f"window=08:00-19:00 policy=BR-COMP-001"))
            else:
                outcome = rng.choice(["CONNECTED", "NO_ANSWER", "CONNECTED", "BUSY"])
                conn.execute("INSERT INTO call_attempts (account_id, agent_id, attempted_at, outcome) VALUES (?,?,?,?)",
                             (acc["id"], acc["agent"], at.isoformat(), outcome))
                logs.append((at, f"INFO dialer.call account={acc['id']} agent={acc['agent']} outcome={outcome}"))

    conn.commit()
    # A nightly dashboard job writes what the dashboard showed.
    from collectly.services.dashboard import collection_summary
    for end_day in (7, 14):
        s = collection_summary(conn, START.isoformat(), date(2026, 12, end_day).isoformat())
        logs.append((datetime(2026, 12, end_day, 23, 55), f"INFO dashboard.summary computed range={s['date_from']}..{s['date_to']} "
                                                          f"region=ALL payments={s['payment_count']} collected={s['collected_amount']}"))
    conn.close()

    logs.sort(key=lambda x: x[0])
    with open(log_file, "w", encoding="utf-8") as fh:
        for ts, line in logs:
            fh.write(f"{ts.isoformat()}+05:30 {line}\n")
    return {"db": db_file, "log": log_file, "payments": pay_n, "log_lines": len(logs)}


if __name__ == "__main__":
    print(seed())
