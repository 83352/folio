import hashlib
import hmac
import io
import mimetypes
import json
import re
import os
import secrets
import sqlite3
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal
from zoneinfo import ZoneInfo
import segno
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ConfigDict
from .db import db, config, get, put, init, parse_deadline, selected_groups
from .ai import CATEGORIES
from . import db as store
from . import webpush
from .notify import ntfy_post, ntfy_url

mimetypes.add_type("font/woff2", ".woff2")
mimetypes.add_type("application/manifest+json", ".webmanifest")

STATIC = Path(__file__).with_name("static")


@asynccontextmanager
async def lifespan(app):
    if len(os.environ.get("ADMIN_PASSWORD", "")) < 16:
        raise RuntimeError("Set ADMIN_PASSWORD to at least 16 characters")
    init()
    yield


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)


@app.middleware("http")
async def headers(request, call_next):
    if (
        request.method not in ("GET", "HEAD")
        and request.headers.get("x-academic-request") != "1"
    ):
        return JSONResponse({"detail": "Missing request header"}, 403)
    r = await call_next(request)
    r.headers.update(
        {
            "Cache-Control": "no-cache"
            if request.url.path.startswith("/static/") or request.url.path == "/sw.js"
            else "no-store",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
        }
    )
    return r


SESSION_TTL = 86400
LOCK_FAILS, LOCK_WINDOW, GLOBAL_FAILS = 8, 60, 50


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def admin(request: Request):
    token = request.cookies.get("academic", "")
    if not token:
        raise HTTPException(401, "Sign in required")
    with db() as c:
        ok = c.execute(
            "SELECT 1 FROM sessions WHERE hash=? AND expires>?", (digest(token), time.time())
        ).fetchone()
    if not ok:
        raise HTTPException(401, "Sign in required")


def client_ip(request):
    # Traefik sets X-Real-IP; the app is only reachable through it.
    return (request.headers.get("x-real-ip") or (request.client.host if request.client else "?"))[:64]


class Login(BaseModel):
    password: str = Field(max_length=1024)


@app.post("/api/login")
def login(req: Login, request: Request, response: Response):
    ip, now = client_ip(request), time.time()
    with db(True) as c:
        c.execute("DELETE FROM logins WHERE at<?", (now - LOCK_WINDOW,))
        mine = c.execute("SELECT fails FROM logins WHERE ip=?", (ip,)).fetchone()
        total = c.execute("SELECT coalesce(sum(fails),0) FROM logins").fetchone()[0]
        if (mine and mine[0] >= LOCK_FAILS) or total >= GLOBAL_FAILS:
            raise HTTPException(429, "Try again in a minute")
        ok = hmac.compare_digest(
            req.password.encode(), os.environ["ADMIN_PASSWORD"].encode()
        )
        if ok:
            token = secrets.token_urlsafe(40)
            c.execute("DELETE FROM logins WHERE ip=?", (ip,))
            c.execute("DELETE FROM sessions WHERE expires<?", (now,))
            c.execute(
                "INSERT INTO sessions(hash,created,expires,agent) VALUES(?,?,?,?)",
                (digest(token), now, now + SESSION_TTL, request.headers.get("user-agent", "")[:200]),
            )
            # Keep the 10 newest devices.
            c.execute(
                "DELETE FROM sessions WHERE hash NOT IN (SELECT hash FROM sessions ORDER BY created DESC LIMIT 10)"
            )
        else:
            c.execute(
                "INSERT INTO logins(ip,fails,at) VALUES(?,1,?) ON CONFLICT(ip) DO UPDATE SET fails=fails+1,at=excluded.at",
                (ip, now),
            )
    if not ok:
        raise HTTPException(401, "Incorrect password")
    response.set_cookie(
        "academic",
        token,
        max_age=SESSION_TTL,
        secure=os.getenv("COOKIE_SECURE", "true") == "true",
        httponly=True,
        samesite="strict",
    )
    return {"ok": True}


api = APIRouter(prefix="/api", dependencies=[Depends(admin)])


@api.post("/logout")
def logout(request: Request, response: Response):
    with db(True) as c:
        c.execute("DELETE FROM sessions WHERE hash=?", (digest(request.cookies.get("academic", "")),))
    response.delete_cookie("academic")
    return {"ok": True}


@app.get("/live")
def health():
    return {"status": "ok"}


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/sw.js", include_in_schema=False)
def service_worker():
    return FileResponse(STATIC / "sw.js", media_type="text/javascript")


def rows(c, sql, args=()):
    return [dict(r) for r in c.execute(sql, args)]


def like(q):
    return "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


@api.get("/groups")
def groups():
    with db() as c:
        return rows(c, "SELECT * FROM groups ORDER BY name")


class Selection(BaseModel):
    selected: bool


@api.put("/groups/{jid}")
def select_group(jid: str, v: Selection):
    with db(True) as c:
        if not c.execute("SELECT 1 FROM groups WHERE jid=?", (jid,)).fetchone():
            raise HTTPException(404)
        c.execute(
            "UPDATE groups SET selected=?,since=? WHERE jid=? AND selected!=?",
            (v.selected, time.time(), jid, v.selected),
        )
        if not v.selected:
            c.execute(
                "UPDATE messages SET state='failed',error='Group deselected' WHERE grp=? AND state='download'",
                (jid,),
            )
    return {"ok": True}


@api.get("/qr")
def qr():
    with db() as c:
        value = get(c, "qr")
        if not value or time.time() - float(get(c, "qr_at", "0")) > 60:
            raise HTTPException(404, "No current QR")
    buf = io.BytesIO()
    segno.make_qr(value).save(buf, kind="png", scale=5)
    return Response(buf.getvalue(), media_type="image/png")


@api.get("/messages")
def messages(q: str = "", offset: int = 0, id: int | None = None):
    with db() as c:
        return rows(
            c,
            """SELECT m.id,grp,coalesce(m.group_name,g.name) AS name,mid,kind,sender,at,body,quoted,quoted_text,filename,state,error FROM messages m JOIN groups g ON g.jid=m.grp
      WHERE (body LIKE ? ESCAPE '\\' OR sender LIKE ? ESCAPE '\\' OR mid LIKE ? ESCAPE '\\' OR cast(m.id as text)=?) AND (? IS NULL OR m.id=?) ORDER BY m.id DESC LIMIT 100 OFFSET ?""",
            (*((like(q),) * 3), q.lstrip("#"), id, id, offset),
        )


@api.get("/attachments")
def attachments(q: str = "", offset: int = 0):
    base = """SELECT m.id,m.filename,m.mime,m.bytes,m.state,m.error,m.blob,g.name,substr(b.extracted,1,400) AS excerpt
       FROM messages m JOIN groups g ON g.jid=m.grp LEFT JOIN blobs b ON b.hash=m.blob WHERE m.mime IS NOT NULL"""
    with db() as c:
        if len(q.strip()) >= 3:
            # Trigram FTS for the text, an escaped LIKE for the short filename.
            return rows(
                c,
                base + """ AND (coalesce(m.filename,'') LIKE ? ESCAPE '\\'
                OR m.blob IN (SELECT hash FROM blobs_fts WHERE blobs_fts MATCH ?)) ORDER BY m.id DESC LIMIT 100 OFFSET ?""",
                (like(q), '"' + q.replace('"', '""') + '"', offset),
            )
        return rows(
            c,
            base + """ AND (coalesce(m.filename,'') LIKE ? ESCAPE '\\' OR coalesce(b.extracted,'') LIKE ? ESCAPE '\\')
            ORDER BY m.id DESC LIMIT 100 OFFSET ?""",
            (like(q), like(q), offset),
        )


@api.get("/attachments/{id}")
def file(id: int):
    with db() as c:
        r = c.execute(
            "SELECT content FROM blobs JOIN messages ON blob=hash WHERE messages.id=?",
            (id,),
        ).fetchone()
    if not r:
        raise HTTPException(404)
    return Response(
        r[0],
        media_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="attachment-{id}"'},
    )


ITEMS = """SELECT i.*,group_concat(s.msg) refs FROM items i LEFT JOIN sources s ON s.item=i.id GROUP BY i.id ORDER BY i.deadline IS NULL,i.deadline,i.id DESC"""


@api.get("/items")
def items():
    with db() as c:
        return rows(c, ITEMS)


class Edit(BaseModel):
    title: str = Field(min_length=1, max_length=180)
    deadline: str | None = None
    status: Literal["pending", "completed", "cancelled", "overdue", "info"]
    confirm_calendar: bool = False


@api.put("/items/{id}")
def edit(id: int, v: Edit):
    if v.deadline is not None and not v.deadline.strip():
        v.deadline = None
    if v.deadline:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}(:\d{2})?([+-]\d{2}:\d{2}|Z))?", v.deadline):
            raise HTTPException(422, "Enter YYYY-MM-DD or a timestamp with offset")
        try:
            parse_deadline(v.deadline)
        except ValueError:
            raise HTTPException(422, "Enter an ISO date or timestamp with offset")
    with db(True) as c:
        if not c.execute(
            "UPDATE items SET title=?,deadline=?,status=?,manual=1,confidence='ambiguous',version=version+1,calendar_confirmed=CASE WHEN ? THEN version+1 ELSE 0 END WHERE id=?",
            (v.title, v.deadline, v.status, v.confirm_calendar, id),
        ).rowcount:
            raise HTTPException(404)
    return {"ok": True}


@api.get("/digests")
def digests(limit: int = 30):
    with db() as c:
        return rows(
            c, "SELECT * FROM digests ORDER BY day DESC LIMIT ?", (max(1, min(limit, 400)),)
        )


@api.get("/today")
def today():
    """Small payload for the Today screen (replaces items + health on first load)."""
    with db() as c:
        return {
            "items": rows(
                c,
                """SELECT i.*,group_concat(s.msg) refs FROM items i LEFT JOIN sources s ON s.item=i.id
                WHERE i.status IN ('pending','overdue') GROUP BY i.id
                ORDER BY i.deadline IS NULL,i.deadline,i.id DESC LIMIT 60""",
            ),
            "digest": (rows(c, "SELECT * FROM digests ORDER BY day DESC LIMIT 1") or [None])[0],
            "connection": get(c, "connection"),
            "groups": selected_groups(c),
            "failures": c.execute(
                "SELECT count(*) FROM messages WHERE state='failed'"
            ).fetchone()[0]
            + c.execute("SELECT count(*) FROM deliveries WHERE state='failed'").fetchone()[0],
            "errors": [e for e in (get(c, "capture_error"), get(c, "worker_error")) if e],
        }


@api.get("/health")
def status():
    with db() as c:
        return {
            "connection": get(c, "connection"),
            "capture_beat": get(c, "capture_beat"),
            "worker_beat": get(c, "worker_beat"),
            "capture_error": get(c, "capture_error"),
            "worker_error": get(c, "worker_error"),
            "groups_fails": int(get(c, "groups_fails", 0)),
            "groups_next": get(c, "groups_next"),
            "groups_error": get(c, "groups_error"),
            "groups_refreshed": get(c, "groups_refreshed"),
            "ntfy_server": bool(os.getenv("NTFY_URL")),
            "waiting": c.execute("SELECT count(*) FROM messages WHERE error IS NOT NULL AND state!='failed'").fetchone()[0]
            + c.execute("SELECT count(*) FROM deliveries WHERE error IS NOT NULL AND state!='failed'").fetchone()[0],
            "logs": rows(c, "SELECT * FROM service_log ORDER BY id DESC LIMIT 100"),
            "gaps": rows(c, "SELECT * FROM gaps ORDER BY id DESC LIMIT 50"),
            "processing": rows(
                c, "SELECT state,count(*) count FROM messages GROUP BY state"
            ),
            "failures": rows(
                c,
                "SELECT id,state,error,attempt FROM messages WHERE error IS NOT NULL ORDER BY id DESC LIMIT 100",
            ),
            "delivery": rows(
                c,
                "SELECT id,channel,state,attempt,error FROM deliveries ORDER BY id DESC LIMIT 100",
            ),
            "calendar_errors": rows(
                c,
                "SELECT id,calendar_error FROM items WHERE calendar_error IS NOT NULL",
            ),
            "usage": rows(
                c,
                "SELECT model,sum(input) input,sum(output) output,sum(cost) estimated_usd FROM usage GROUP BY model",
            ),
        }


@api.post("/groups/refresh")
def refresh_groups():
    with db(True) as c:
        put(c, "groups_refresh_now", 1)
    return {"ok": True}


@api.post("/retry")
def retry_failed():
    with db(True) as c:
        c.execute(
            "UPDATE messages SET attempt=0,retry=0,state=CASE WHEN media IS NULL THEN 'queued' ELSE 'download' END WHERE error IS NOT NULL AND (mime IS NULL OR media IS NOT NULL OR blob IS NOT NULL)"
        )
        c.execute(
            "UPDATE deliveries SET state='queued',attempt=0,retry=0 WHERE error IS NOT NULL"
        )
    return {"ok": True}


CHANNELS = ("telegram", "email", "webhook", "whatsapp")
CHANNEL_LABELS = ("Telegram", "Email", "Webhook", "WhatsApp (to yourself)")


@api.get("/meta")
def meta():
    """The fixed lists the Settings page offers, so the frontend doesn't keep its own copies."""
    return {
        "categories": list(CATEGORIES),
        "urgent": [*CATEGORIES, "high"],
        "channels": [list(p) for p in zip(CHANNELS, CHANNEL_LABELS)],
    }


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schedule: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    schedules: list[Annotated[str, Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")]] = Field(
        default=[], max_length=6
    )
    timezone: str
    provider: Literal["gemini", "compatible"]
    model: str = Field(max_length=150, pattern=r"^[\w./:-]*$")
    channels: list[Literal[*CHANNELS]]
    urgent: list[Literal[*CATEGORIES, "high"]]
    retention: int = Field(ge=1, le=3650)
    daily_usd: float = Field(ge=0, le=10000)
    monthly_usd: float = Field(ge=0, le=100000)
    reminders: bool
    push: bool = False
    ntfy_url: str = Field(default="", max_length=300, pattern=r"^(https://\S+)?$")
    ntfy_digest: Literal["off", "short", "full"] = "short"
    ntfy_alerts: bool = False


@api.get("/settings")
def settings():
    with db() as c:
        return config(c)


@api.put("/settings")
def save(v: Settings):
    try:
        ZoneInfo(v.timezone)
    except Exception:
        raise HTTPException(422, "Unknown timezone")
    if v.provider == "compatible" and not os.getenv("AI_BASE_URL"):
        raise HTTPException(422, "Set AI_BASE_URL before choosing a compatible provider")
    if v.push and not webpush.public_key():
        raise HTTPException(422, "Phone alerts need VAPID_PRIVATE_KEY on the server")
    if "whatsapp" in v.channels and os.getenv("ALLOW_SELF_MESSAGE", "false") != "true":
        raise HTTPException(422, "Enable ALLOW_SELF_MESSAGE first")
    if v.schedules:
        v.schedules = sorted(set(v.schedules))
        v.schedule = v.schedules[0]
    with db(True) as c:
        put(c, "config", v.model_dump_json())
    return {"ok": True}


EXPORT = (
    ("groups", "SELECT * FROM groups ORDER BY name"),
    ("messages", "SELECT id,grp,mid,revision,kind,sender,at,received,body,quoted,blob,filename,mime,state,error FROM messages"),
    ("items", ITEMS),
    ("sources", "SELECT * FROM sources"),
    ("attachments", "SELECT hash,mime,extracted FROM blobs"),
    ("digests", "SELECT * FROM digests ORDER BY day DESC"),
)


def export_stream():
    with db() as c:
        yield "{"
        for n, (key, sql) in enumerate(EXPORT):
            yield ("," if n else "") + json.dumps(key) + ":["
            for i, r in enumerate(c.execute(sql)):
                yield ("," if i else "") + json.dumps(dict(r))
            yield "]"
        yield "}"


@api.get("/export")
def export():
    return StreamingResponse(
        export_stream(),
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="folio-export.json"'},
    )


class PushKeys(BaseModel):
    p256dh: str = Field(max_length=200)
    auth: str = Field(max_length=100)


class PushSub(BaseModel):
    endpoint: str = Field(max_length=1000)
    keys: PushKeys


@api.get("/push/key")
def push_key():
    return {"key": webpush.public_key()}


@api.post("/push/subscribe")
def push_subscribe(v: PushSub):
    sub = v.model_dump()
    if not webpush.valid(sub):
        raise HTTPException(422, "Invalid push subscription")
    with db(True) as c:
        subs = [s for s in json.loads(get(c, "push_subs", "[]")) if s["endpoint"] != v.endpoint]
        put(c, "push_subs", json.dumps([*subs, sub][-10:]))
    return {"ok": True}


class PushEnd(BaseModel):
    endpoint: str = Field(max_length=1000)


@api.post("/push/unsubscribe")
def push_unsubscribe(v: PushEnd):
    with db(True) as c:
        subs = json.loads(get(c, "push_subs", "[]"))
        put(c, "push_subs", json.dumps([s for s in subs if s["endpoint"] != v.endpoint]))
    return {"ok": True}


@api.post("/push/test")
def push_test():
    with db() as c:
        subs = json.loads(get(c, "push_subs", "[]"))
    if not subs:
        raise HTTPException(404, "No device is subscribed")
    sent = 0
    for s in subs:
        try:
            sent += webpush.send(
                s,
                {"title": "Folio", "body": "Phone alerts are on.", "url": "/#settings", "tag": "test"},
            )
        except Exception:
            pass
    return {"sent": sent}


@api.post("/ntfy/test")
def ntfy_test():
    with db() as c:
        url = ntfy_url(config(c))
    if not url:
        raise HTTPException(404, "Add an ntfy topic URL first")
    try:
        ntfy_post(url, "ntfy notifications from Folio are working.", "Folio test")
    except Exception as exc:
        raise HTTPException(502, "ntfy did not accept it: " + type(exc).__name__)
    return {"sent": True}


class Erase(BaseModel):
    confirmation: Literal["DELETE COLLECTED DATA"]


@api.post("/erase")
def erase(v: Erase):
    with db(True) as c:
        c.execute("UPDATE groups SET selected=0")
        for table in (
            "sources",
            "items",
            "messages",
            "blobs",
            "cache",
            "digests",
            "deliveries",
            "usage",
            "gaps",
            "service_log",
        ):
            c.execute("DELETE FROM " + table)
    return {"ok": True, "scrubbed": scrub()}


def scrub():
    """Overwrite freed pages and empty the WAL so erased text can't be recovered from the file."""
    c = sqlite3.connect(store.ROOT / "academic.sqlite", timeout=60)
    try:
        c.execute("PRAGMA secure_delete=ON")
        c.execute("VACUUM")
        busy = c.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]
        return not busy
    finally:
        c.close()


app.include_router(api)
