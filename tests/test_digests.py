import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
from app import notify
from app.db import config, db, put
from app.worker import schedule

ZONE = ZoneInfo("Asia/Kolkata")


def at(h, m, day=10):
    return datetime(2027, 1, day, h, m, tzinfo=ZONE).timestamp()


def setup(**cfg):
    with db(True) as c:
        put(c, "config", json.dumps(cfg))


def col(sql):
    with db() as c:
        return [r[0] for r in c.execute(sql)]


def test_several_digests_a_day():
    setup(schedules=["08:00", "20:00"])
    schedule(at(7, 59))
    assert col("SELECT day FROM digests") == []
    schedule(at(8, 0))
    schedule(at(8, 5))
    schedule(at(20, 1))
    assert col("SELECT day FROM digests ORDER BY id") == ["2027-01-10 08:00", "2027-01-10 20:00"]
    body = col("SELECT body FROM digests ORDER BY id")[0]
    assert body.startswith("Academic digest · 2027-01-10 08:00")
    assert "Catch-up" not in body
    schedule(at(8, 1, day=12))
    assert "Catch-up report covering activity since 2027-01-10 20:00." in col(
        "SELECT body FROM digests ORDER BY id DESC LIMIT 1"
    )[0]


def test_old_daily_marker_does_not_repeat():
    with db(True) as c:
        put(c, "schedule_day", "2027-01-09")
    schedule(at(19, 0))
    assert col("SELECT day FROM digests") == []
    schedule(at(20, 0))
    assert col("SELECT day FROM digests") == ["2027-01-10 20:00"]
    assert col("SELECT body FROM digests")[0].startswith("Academic digest · 2027-01-10\n")


def ntfy_rows(**cfg):
    with db(True) as c:
        full = config(c) | {"ntfy_url": "https://ntfy.example/topic"} | cfg
        notify.enqueue(c, "digest-2027-01-10 20:00", "Academic digest · x\nline", full)
        notify.enqueue(c, "alert-1-1", "Exam · Midterm\nRoom 4", full)
    rows = col("SELECT key || '=' || body FROM deliveries WHERE channel='ntfy' ORDER BY id")
    with db(True) as c:
        c.execute("DELETE FROM deliveries")
    return rows


def test_ntfy_modes(monkeypatch):
    monkeypatch.delenv("NTFY_URL", raising=False)
    assert ntfy_rows() == ["digest-2027-01-10 20:00/ntfy/0=Your Folio digest is ready."]
    assert ntfy_rows(ntfy_digest="full")[0].endswith("=Academic digest · x\nline")
    assert ntfy_rows(ntfy_digest="off") == []
    assert len(ntfy_rows(ntfy_digest="off", ntfy_alerts=True)) == 1
    assert ntfy_rows(ntfy_url="") == []
    monkeypatch.setenv("NTFY_URL", "https://server.example/t")
    assert len(ntfy_rows(ntfy_url="")) == 1


def test_ntfy_send_uses_title(monkeypatch):
    sent = []

    class Ok:
        def raise_for_status(self):
            pass

    monkeypatch.setattr(notify.httpx, "post", lambda url, **k: sent.append((url, k)) or Ok())
    setup(ntfy_url="https://ntfy.example/topic")
    notify.send({"key": "remind-3-2027-01-11/ntfy/0", "channel": "ntfy", "body": "Deadline reminder · Lab\n2027-01-11"})
    url, k = sent[0]
    assert url == "https://ntfy.example/topic"
    assert k["params"]["title"] == "Due soon: Lab"
    assert k["content"] == "2027-01-11".encode()
    assert notify.clip("é" * 5000).endswith("Open Folio for the rest.")
    assert len(notify.clip("é" * 5000).encode()) <= notify.NTFY_LIMIT


def test_settings_validation():
    from app.web import app

    with TestClient(app) as client:
        client.headers["X-Academic-Request"] = "1"
        client.post("/api/login", json={"password": "a private test password"})
        cfg = client.get("/api/settings").json()
        bad = client.put("/api/settings", json=cfg | {"ntfy_url": "http://insecure/t"})
        assert bad.status_code == 422
        many = client.put("/api/settings", json=cfg | {"schedules": ["0%d:00" % n for n in range(7)]})
        assert many.status_code == 422
        ok = client.put("/api/settings", json=cfg | {"schedules": ["21:00", "07:30", "21:00"], "ntfy_digest": "full"})
        assert ok.status_code == 200
        saved = client.get("/api/settings").json()
        assert saved["schedules"] == ["07:30", "21:00"] and saved["schedule"] == "07:30"
        assert client.post("/api/ntfy/test").status_code in (404, 502)
