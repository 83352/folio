import json
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from app import ai, analysis
from app.db import db, deadline_end, parse_deadline
from app.web import app
from app.worker import housekeeping

PASSWORD = "a private test password"


def client(ip="1.1.1.1"):
    c = TestClient(app)
    c.headers.update({"X-Academic-Request": "1", "X-Real-IP": ip})
    return c


def scalar(sql, args=()):
    with db() as c:
        return c.execute(sql, args).fetchone()[0]


def test_two_devices_stay_signed_in():
    with client() as phone, client() as laptop:
        assert phone.post("/api/login", json={"password": PASSWORD}).status_code == 200
        assert laptop.post("/api/login", json={"password": PASSWORD}).status_code == 200
        assert phone.get("/api/groups").status_code == 200
        assert laptop.get("/api/groups").status_code == 200
        assert phone.post("/api/logout").status_code == 200
        assert phone.get("/api/groups").status_code == 401
        assert laptop.get("/api/groups").status_code == 200
        meta = laptop.get("/api/meta").json()
        assert "exam" in meta["categories"] and meta["urgent"][-1] == "high"
        assert ["email", "Email"] in meta["channels"]


def test_lockout_is_per_ip():
    with client("6.6.6.6") as attacker, client("2.2.2.2") as owner:
        for _ in range(8):
            assert attacker.post("/api/login", json={"password": "wrong"}).status_code == 401
        assert attacker.post("/api/login", json={"password": PASSWORD}).status_code == 429
        assert owner.post("/api/login", json={"password": PASSWORD}).status_code == 200


def test_search_escapes_wildcards_and_uses_fts(add):
    add("m1", "Lab marks 100% posted")
    add("m2", "Lab marks posted")
    with db(True) as c:
        c.execute("INSERT INTO blobs(hash,mime,content,extracted) VALUES('h1','application/pdf',x'00','Thermodynamics unit three notes')")
        c.execute("UPDATE messages SET mime='application/pdf',filename='notes.pdf',blob='h1' WHERE mid='m2'")
    with client() as c:
        c.post("/api/login", json={"password": PASSWORD})
        hits = c.get("/api/messages", params={"q": "100%"}).json()
        assert [h["mid"] for h in hits] == ["m1"]
        assert c.get("/api/messages", params={"q": "_"}).json() == []
        found = c.get("/api/attachments", params={"q": "modynam"}).json()
        assert [f["filename"] for f in found] == ["notes.pdf"]
        assert c.get("/api/attachments", params={"q": 'x" OR "'}).status_code == 200
        exported = json.loads(c.get("/api/export").content)
        assert {r["mid"] for r in exported["messages"]} == {"m1", "m2"}
        assert exported["attachments"][0]["hash"] == "h1"
    with db(True) as c:
        c.execute("UPDATE messages SET blob=NULL")
        c.execute("DELETE FROM blobs")
    assert scalar("SELECT count(*) FROM blobs_fts") == 0


def test_trivial_messages_skip_the_ai(add, monkeypatch):
    called = []
    monkeypatch.setattr(ai, "ask", lambda *a: called.append(a) or [])
    add("m1", "ok sir")
    add("m2", "👍👍")
    while analysis.analyze():
        pass
    assert called == []
    assert scalar("SELECT count(*) FROM messages WHERE state='done'") == 2
    add("m3", "ok, quiz on 12th")
    analysis.analyze()
    assert len(called) == 1


def test_old_usage_and_gaps_are_pruned():
    old = time.time() - 200 * 86400
    with db(True) as c:
        c.execute("INSERT INTO usage(at,model,input,output,cost) VALUES(?,?,1,1,0)", (old, "m"))
        c.execute("INSERT INTO usage(at,model,input,output,cost) VALUES(?,?,1,1,0)", (time.time(), "m"))
        c.execute("INSERT INTO gaps(start,finish,reason) VALUES(?,?,'old')", (old, old))
        c.execute("INSERT INTO gaps(start,finish,reason) VALUES(?,NULL,'open')", (old,))
    housekeeping(prune=False)
    assert scalar("SELECT count(*) FROM usage") == 2
    housekeeping()
    assert scalar("SELECT count(*) FROM usage") == 1
    assert scalar("SELECT group_concat(reason) FROM gaps") == "open"
    assert scalar("PRAGMA auto_vacuum") == 2


def test_parse_deadline():
    zone = ZoneInfo("Asia/Kolkata")
    assert parse_deadline("2027-01-15", zone).tzinfo == zone
    assert parse_deadline("2027-01-15T10:00+05:30").utcoffset() == timedelta(hours=5, minutes=30)
    with pytest.raises(ValueError):
        parse_deadline("2027-01-15T10:00")
    assert deadline_end("2027-01-15", zone) == datetime(2027, 1, 16, tzinfo=zone)
    assert deadline_end("2027-01-15T10:00Z", zone) == datetime(2027, 1, 15, 10, tzinfo=timezone.utc)


def test_source_context_puts_the_quoted_message_first(add):
    for n in range(8):
        add(f"m{n}", f"note {n}")
    with db() as c:
        newest = c.execute("SELECT * FROM messages ORDER BY id DESC LIMIT 1").fetchone()
        row = dict(newest) | {"quoted": "m0"}
        ctx = analysis.source_context(c, row)
    assert ctx["conversation"][0] == "note 0"
    assert ctx["conversation"][1:] == ["note 6", "note 5", "note 4", "note 3"]
