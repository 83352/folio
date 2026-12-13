import io, json, time, zipfile
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import pytest
from neonize import events
from app import ai, analysis
from app.attachments import extract
from app.capture import Message, ingest, download, history, live
from app.db import config, db, put, init
from app.worker import schedule, housekeeping


def scalar(sql, args=()):
    with db() as c:
        return c.execute(sql, args).fetchone()[0]


def result(cfg, records, ctx):
    return [
        ai.Finding(
            source=r["source"],
            title="Optics homework",
            description="Submit optics work",
            category="assignment",
            subject="Physics",
            evidence=r["text"],
            deadline="2027-01-15",
            date_evidence="2027-01-15",
            action="Submit work",
            priority="normal",
            confidence="confirmed",
        )
        for r in records
    ]


def test_pinned_live_history_edit_revoke(add):
    e = events.MessageEv()
    e.Info.MessageSource.IsGroup = True
    e.Info.MessageSource.Chat.User = "12"
    e.Info.MessageSource.Chat.Server = "g.us"
    e.Info.ID = "m1"
    e.Info.Timestamp = int(time.time() * 1000)
    e.Message.conversation = "Hello"
    live(None, e)
    live(None, e)
    h = events.HistorySyncEv()
    conv = h.Data.conversations.add(ID="12@g.us")
    msg = conv.messages.add().message
    msg.key.ID = "m1"
    msg.messageTimestamp = int(time.time())
    msg.message.conversation = "Hello"
    history(None, h)
    add(grp="13@g.us")
    add(grp="1@s.whatsapp.net")
    assert scalar("SELECT count(*) FROM messages") == 1
    p = Message()
    p.protocolMessage.type = p.protocolMessage.MESSAGE_EDIT
    p.protocolMessage.key.ID = "m1"
    p.protocolMessage.editedMessage.conversation = "Updated"
    ingest("12@g.us", "m2", time.time(), "Prof", p)
    p.protocolMessage.type = p.protocolMessage.REVOKE
    ingest("12@g.us", "m3", time.time(), "Prof", p)
    assert scalar("SELECT count(DISTINCT kind) FROM messages WHERE mid='m1'") == 3
    init()


def test_pipeline_boundaries_and_late_retry(add, monkeypatch):
    add()
    add()
    monkeypatch.setattr(ai, "ask", result)
    assert analysis.analyze()
    assert scalar("SELECT count(*) FROM sources") == 1
    zone = ZoneInfo("Asia/Kolkata")
    before = datetime(2027, 1, 10, 19, 59, tzinfo=zone)
    schedule(before.timestamp())
    with db(True) as c:
        put(c, "config", json.dumps({"channels": ["telegram"]}))
    add("m2", "Check lab")
    schedule((before + timedelta(minutes=1)).timestamp())
    assert "INCOMPLETE" in scalar("SELECT body FROM digests")
    assert scalar("SELECT count(*) FROM deliveries") == 1
    schedule((before + timedelta(minutes=2)).timestamp())
    assert scalar("SELECT count(*) FROM deliveries") == 1
    analysis.analyze()
    schedule((before + timedelta(days=1, minutes=1)).timestamp())
    assert scalar("SELECT count(*) FROM messages WHERE digested=1") == 2
    assert scalar("SELECT count(*) FROM digests") == 2


def test_bad_evidence_retries_atomically(add, monkeypatch):
    add()

    def bad(*args):
        r = result(*args)
        return r + [r[0].model_copy(update={"evidence": "invented"})]

    monkeypatch.setattr(ai, "ask", bad)
    analysis.analyze()
    assert scalar("SELECT count(*) FROM items") == 0
    assert scalar("SELECT attempt FROM messages") == 1
    assert scalar("SELECT retry FROM messages") > time.time()


def test_unconfirmed_dates():
    f = result({}, [{"source": 1, "text": "January sometime"}], {})[0]
    assert analysis.evidence_date(f, "January sometime") is None
    assert analysis.evidence_date(f, "Actually 2027-01-15") == "2027-01-15"
    assert (
        analysis.evidence_date(
            f.model_copy(update={"confidence": "inferred"}), "2027-01-15"
        )
        is None
    )


def test_file_contents_and_cache():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", "<doc><t>Lab instructions</t></doc>")
    data = buf.getvalue()
    m = Message()
    d = m.documentMessage
    d.fileName = "random.docx"
    d.fileLength = len(data)
    d.mimetype = (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    for group, mid in [("12@g.us", "a"), ("12@g.us", "b"), ("13@g.us", "c")]:
        ingest(group, mid, time.time(), "Prof", m)

    class Client:
        def download_any(self, m):
            return data

    download(Client())
    download(Client())
    assert scalar("SELECT count(*) FROM blobs") == 1
    with db() as c:
        r = c.execute("SELECT * FROM messages LIMIT 1").fetchone()
    assert analysis.document(r, {}) == "Lab instructions"
    assert scalar("SELECT extracted FROM blobs") == "Lab instructions"


def test_budget_before_request(monkeypatch):
    monkeypatch.setenv("INPUT_USD_PER_MILLION", "1")
    with db() as c:
        cfg = config(c)
    with pytest.raises(ValueError):
        ai.reserve(cfg, "mock", "data", 0)
    assert scalar("SELECT count(*) FROM usage") == 0


def test_retention_exposes_loss(add):
    add()
    with db(True) as c:
        c.execute("UPDATE messages SET received=0")
    housekeeping()
    assert scalar("SELECT count(*) FROM messages") == 0
    assert "unreported" in scalar("SELECT reason FROM gaps")


def test_spreadsheet_and_slides():
    def package(entries):
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            for path, data in entries.items():
                z.writestr(path, data)
        return b.getvalue()

    assert "Lab 3" in extract(
        package({"ppt/slides/slide1.xml": "<p><t>Lab 3</t></p>"}), "application/zip"
    )
    assert "B2 Quiz" in extract(
        package(
            {
                "xl/workbook.xml": "<w/>",
                "xl/sharedStrings.xml": "<x><i><t>Quiz</t></i></x>",
                "xl/worksheets/sheet1.xml": '<s><row><c r="B2" t="s"><v>0</v></c></row></s>',
            }
        ),
        "application/zip",
    )
    with pytest.raises(ValueError):
        extract(package({"word/document.xml": "<!DOCTYPE x><x/>"}), "")


def test_backup_restore(tmp_path, add):
    from app.archive import pack, restore
    from app.db import ROOT

    add()
    session = tmp_path / "other"
    session.mkdir()
    session.joinpath("key").write_bytes(b"fixture key")
    archive = io.BytesIO()
    # Separate the application database and session fixture.
    data = tmp_path / "original"
    data.mkdir()
    import sqlite3

    with (
        sqlite3.connect(ROOT / "academic.sqlite") as src,
        sqlite3.connect(data / "academic.sqlite") as dst,
    ):
        src.backup(dst)
    pack(data, session, archive)
    d = tmp_path / "restored"
    s = tmp_path / "device"
    d.mkdir()
    s.mkdir()
    archive.seek(0)
    restore(d, s, archive)
    with sqlite3.connect(d / "academic.sqlite") as c:
        assert c.execute("SELECT body FROM messages").fetchone()[0].startswith("Submit")
    assert (s / "key").read_bytes() == b"fixture key"
    with pytest.raises(ValueError):
        restore(d, s, archive)


def test_real_image_and_scanned_pdf(monkeypatch):
    from PIL import Image, ImageDraw, ImageFont
    import shutil

    if not all(
        shutil.which(tool) for tool in ["tesseract", "pdfinfo", "pdftoppm", "pdftotext"]
    ):
        pytest.skip("Native OCR tools unavailable")
    monkeypatch.setenv("OCR_LANG", "eng")
    img = Image.new("RGB", (1200, 200), "white")
    ImageDraw.Draw(img).text(
        (24, 40),
        "Physics exam on Monday",
        font=ImageFont.load_default(size=58),
        fill="black",
    )
    for fmt, mime in [("PNG", "image/png"), ("PDF", "application/pdf")]:
        b = io.BytesIO()
        img.save(b, fmt)
        assert "Physics exam" in extract(b.getvalue(), mime)


def test_provider_contracts(monkeypatch):
    import httpx

    monkeypatch.setenv("AI_KEY", "fixture")
    monkeypatch.setenv("AI_BASE_URL", "https://example.invalid/v1")

    def post(url, **kw):
        if "generateContent" in url:
            assert "systemInstruction" in kw["json"]
            payload = {
                "candidates": [
                    {
                        "finishReason": "STOP",
                        "content": {"parts": [{"text": '{"findings":[]}'}]},
                    }
                ],
                "usageMetadata": {"promptTokenCount": 20, "totalTokenCount": 30},
            }
        else:
            assert url.endswith("/v1/chat/completions")
            payload = {
                "choices": [{"message": {"content": '{"findings":[]}'}}],
                "usage": {"prompt_tokens": 20, "completion_tokens": 10},
            }
        return httpx.Response(200, json=payload, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", post)
    with db() as c:
        cfg = config(c)
    for name in ["gemini", "compatible"]:
        assert ai.ask(cfg | {"provider": name}, [{"source": 1, "text": "hi"}], {}) == []
    assert scalar("SELECT sum(input+output) FROM usage") == 60
    with pytest.raises(ai.RateLimited) as err:
        ai.checked(httpx.Response(429, headers={"retry-after": "120"}))
    assert err.value.delay == 120
