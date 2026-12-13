import time
import pytest
from app import db as store
from app.capture import Message, ingest


@pytest.fixture(autouse=True)
def storage(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "ROOT", tmp_path)
    monkeypatch.setenv("ADMIN_PASSWORD", "a private test password")
    monkeypatch.setenv("COOKIE_SECURE", "false")
    store.init()
    with store.db(True) as c:
        c.execute("INSERT INTO groups(jid,name,selected) VALUES('12@g.us','Physics',1)")
        c.execute("INSERT INTO groups(jid,name) VALUES('13@g.us','Chemistry')")


@pytest.fixture
def add():
    def insert(mid="m1", text="Submit optics by 2027-01-15", grp="12@g.us"):
        ingest(grp, mid, time.time(), "Lecturer", Message(conversation=text))

    return insert
