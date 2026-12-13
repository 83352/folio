import time
import httpx
import pytest
from app import ai
from app.db import backoff, config, db, group_delay, retry
from app.worker import housekeeping


def scalar(sql, args=()):
    with db() as c:
        return c.execute(sql, args).fetchone()[0]


def test_backoff_quick_then_grows():
    assert [group_delay(n) for n in range(1, 6)] == [30] * 5
    assert [group_delay(n) for n in (6, 7, 8)] == [300, 600, 1200]
    assert group_delay(50) == 3600
    assert backoff(3, lambda n: 2**n, 21600) == 8
    assert backoff(9, lambda n: 2**n, 21600) == 2400


def test_job_retry_parks_after_ten(add):
    add()
    mid = scalar("SELECT id FROM messages")
    with db(True) as c:
        for attempt in range(10):
            retry(c, "messages", mid, attempt, ValueError("x"), "queued")
    assert scalar("SELECT state FROM messages") == "failed"
    wait = scalar("SELECT retry FROM messages") - time.time()
    assert 4000 < wait < 5000


def test_failed_ai_call_releases_budget(monkeypatch):
    monkeypatch.setenv("AI_KEY", "test")
    monkeypatch.setenv("INPUT_USD_PER_MILLION", "1")
    monkeypatch.setenv("OUTPUT_USD_PER_MILLION", "1")
    with db(True) as c:
        cfg = config(c) | {"daily_usd": 1.0, "monthly_usd": 1.0}

    def boom(*a, **k):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(ai.httpx, "post", boom)
    with pytest.raises(httpx.ConnectError):
        ai.ask(cfg, [{"source": 1, "text": "hi"}], [])
    assert scalar("SELECT count(*) FROM usage") == 0


def test_retention_keeps_open_tasks(add):
    add()
    with db(True) as c:
        mid = c.execute("SELECT id FROM messages").fetchone()[0]
        for status in ("pending", "completed", "info"):
            item = c.execute(
                "INSERT INTO items(title,status) VALUES(?,?)", (status, status)
            ).lastrowid
            c.execute("INSERT INTO sources(item,msg) VALUES(?,?)", (item, mid))
        c.execute("UPDATE messages SET received=0")
    housekeeping()
    with db() as c:
        left = {r[0] for r in c.execute("SELECT status FROM items")}
    assert left == {"pending", "info"}


def test_erase_scrubs():
    from app import web

    with db(True) as c:
        c.execute("INSERT INTO usage(at,model,input,output,cost) VALUES(1,'m',1,1,0)")
    result = web.erase(web.Erase(confirmation="DELETE COLLECTED DATA"))
    assert result["ok"] and result["scrubbed"] is True
    assert scalar("SELECT count(*) FROM usage") == 0
