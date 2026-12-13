import json
import os
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(os.environ.get("DATA_DIR", "/data"))
DEFAULTS = {
    "schedule": "20:00",
    "schedules": [],
    "timezone": "Asia/Kolkata",
    "retention": 90,
    "provider": "gemini",
    "model": "",
    "daily_usd": 0.0,
    "monthly_usd": 0.0,
    "channels": [],
    "urgent": ["exam", "cancellation", "timetable"],
    "reminders": True,
    "push": False,
    "ntfy_url": "",
    "ntfy_digest": "short",
    "ntfy_alerts": False,
}


@contextmanager
def db(write=False):
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    c = sqlite3.connect(ROOT / "academic.sqlite", timeout=30)
    c.row_factory = sqlite3.Row
    try:
        c.execute("PRAGMA foreign_keys=ON")
        c.execute("PRAGMA synchronous=NORMAL")
        c.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield c
        c.commit()
    finally:
        c.close()


def init():
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    with sqlite3.connect(ROOT / "academic.sqlite", timeout=30) as c:
        c.execute("PRAGMA journal_mode=WAL")
    with db(True) as c:
        version = c.execute("PRAGMA user_version").fetchone()[0]
        for path in sorted(Path(__file__).with_name("migrations").glob("*.sql")):
            number = int(path.stem)
            if number > version:
                stmt = ""
                for line in path.read_text().splitlines(True):
                    stmt += line
                    if sqlite3.complete_statement(stmt):
                        c.execute(stmt)
                        stmt = ""
                if stmt.strip():
                    raise ValueError("Incomplete migration " + path.name)
                c.execute(f"PRAGMA user_version={number}")
    with sqlite3.connect(ROOT / "academic.sqlite", timeout=30, isolation_level=None) as c:
        if c.execute("PRAGMA auto_vacuum").fetchone()[0] == 0:
            # Lets housekeeping hand freed pages back to the disk (needs one VACUUM).
            c.execute("PRAGMA auto_vacuum=INCREMENTAL")
            c.execute("VACUUM")


def compact():
    with sqlite3.connect(ROOT / "academic.sqlite", timeout=30, isolation_level=None) as c:
        c.execute("PRAGMA incremental_vacuum")


def get(c, key, default=None):
    row = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row[0] if row else default


def put(c, key, value):
    c.execute(
        "INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, str(value)),
    )


def config(c):
    return DEFAULTS | json.loads(get(c, "config", "{}"))


def local_now(cfg):
    return datetime.now(ZoneInfo(cfg["timezone"]))


def selected_groups(c):
    return c.execute("SELECT count(*) FROM groups WHERE selected=1").fetchone()[0]


def parse_deadline(value, zone=None):
    """A stored deadline: YYYY-MM-DD, or an ISO timestamp with an offset. Raises ValueError."""
    dt = datetime.fromisoformat(value)
    if len(value) == 10:
        return dt.replace(tzinfo=zone) if zone else dt
    if dt.tzinfo is None:
        raise ValueError("Timestamp needs an offset")
    return dt


def deadline_end(value, zone):
    """When the deadline has passed: the end of the day for a date, else the moment itself."""
    dt = parse_deadline(value, zone)
    return dt + timedelta(days=1) if len(value) == 10 else dt


def incident(c, reason, start=None):
    c.execute(
        "INSERT INTO gaps(start,finish,reason) VALUES(?,?,?)",
        (start or time.time(), time.time(), reason),
    )


def log(event, **fields):
    print(json.dumps({"at": time.time(), "event": event, **fields}), flush=True)


def backoff(fails, quick, cap):
    """First 5 failures retry at the quick pace, then the wait doubles from 5 min up to cap."""
    if fails <= 5:
        return quick(fails) if callable(quick) else quick
    return min(cap, 300 * 2 ** (fails - 6))


def group_delay(fails):
    return backoff(fails, 30, 3600)


MAX_ATTEMPTS = 10


def retry(c, table, id, attempt, exc, state):
    assert table in ("messages", "deliveries")
    if type(exc).__name__ not in ("BudgetLimit", "RateLimited"):
        attempt += 1
    delay = max(backoff(attempt, lambda n: 2 ** n, 6 * 3600), getattr(exc, "delay", 0))
    c.execute(
        f"UPDATE {table} SET attempt=?,retry=?,error=?,state=? WHERE id=?",
        (
            attempt,
            time.time() + delay,
            type(exc).__name__,
            state if attempt < MAX_ATTEMPTS else "failed",
            id,
        ),
    )
    c.execute(
        "INSERT INTO service_log(at,event,details) VALUES(?,?,?)",
        (time.time(), "Retry", f"{table} #{id}: {type(exc).__name__} ({attempt}/{MAX_ATTEMPTS}, next in {int(delay)} s)"),
    )
    log("retry", table=table, id=id, attempt=attempt, error=type(exc).__name__, wait=delay)
