"""Personal linked device. This module never sends messages or read receipts."""

import hashlib
import logging
import os
import threading
import time
from pathlib import Path

from neonize.client import NewClient
from neonize import events as ev
from neonize.proto.waE2E.WAWebProtobufsE2E_pb2 import Message
from neonize.utils.jid import Jid2String
from .db import db, get, group_delay, incident, init, log, put, retry

GROUPS_EVERY = 7 * 24 * 3600  # automatic group-list refresh: weekly

LIMIT = int(os.getenv("MAX_MEDIA_MB", "16")) * 1024**2
MEDIA = ("imageMessage", "documentMessage", "audioMessage")


def ingest(grp, mid, at, sender, msg, edited=False):
    if not grp.endswith("@g.us") or not mid:
        return
    with db(True) as c:
        group = c.execute(
            "SELECT since,name FROM groups WHERE jid=? AND selected=1", (grp,)
        ).fetchone()
        if at > 100000000000:
            at /= 1000
        if not group or at < int(group[0]):
            return
        kind = "edit" if edited else "message"
        for field in (
            "ephemeralMessage",
            "documentWithCaptionMessage",
            "editedMessage",
        ):
            if msg.HasField(field):
                msg = getattr(msg, field).message
        if msg.HasField("protocolMessage"):
            proto = msg.protocolMessage
            if proto.type == proto.REVOKE:
                kind, mid = "delete", proto.key.ID
            elif proto.type == proto.MESSAGE_EDIT:
                kind, mid, msg = "edit", proto.key.ID, proto.editedMessage
            else:
                return
        body = msg.conversation or msg.extendedTextMessage.text
        part = next((getattr(msg, k) for k in MEDIA if msg.HasField(k)), None)
        context = (part or msg.extendedTextMessage).contextInfo
        quote = context.stanzaID
        quoted_text = (
            context.quotedMessage.conversation
            or context.quotedMessage.extendedTextMessage.text
        )
        data = mime = name = None
        size = 0
        state, error = "queued", None
        if part is not None:
            body = getattr(part, "caption", "")
            mime, name, size = (
                part.mimetype,
                getattr(part, "fileName", ""),
                part.fileLength,
            )
            if not 0 < size <= LIMIT:
                state, error = "failed", "Missing or oversized attachment length"
            else:
                clean = Message()
                getattr(clean, next(k for k in MEDIA if msg.HasField(k))).CopyFrom(part)
                getattr(clean, next(k for k in MEDIA if msg.HasField(k))).ClearField(
                    "contextInfo"
                )
                data = clean.SerializeToString()
                state = "download"
        elif not body and kind != "delete":
            state, error = "failed", "Unsupported message content"
        rev = hashlib.sha256(kind.encode() + body.encode() + (data or b"")).hexdigest()
        c.execute(
            """INSERT OR IGNORE INTO messages(grp,mid,revision,kind,sender,at,received,body,quoted,media,mime,filename,bytes,state,error,group_name,quoted_text)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                grp,
                mid,
                rev,
                kind,
                sender,
                at,
                time.time(),
                body,
                quote,
                data,
                mime,
                name,
                size,
                state,
                error,
                group[1],
                quoted_text,
            ),
        )


def live(_, e):
    src = e.Info.MessageSource
    if src.IsGroup:
        ingest(
            Jid2String(src.Chat),
            e.Info.ID,
            e.Info.Timestamp,
            e.Info.Pushname or Jid2String(src.Sender),
            e.Message,
            e.IsEdit,
        )


def history(_, e):
    with db() as c:
        allowed = {r[0] for r in c.execute("SELECT jid FROM groups WHERE selected=1")}
    for conv in e.Data.conversations:
        if conv.ID in allowed:
            for entry in reversed(conv.messages):
                m = entry.message
                ingest(
                    conv.ID,
                    m.key.ID,
                    m.messageTimestamp,
                    m.pushName or m.key.participant,
                    m.message,
                )



def download(client):
    with db() as c:
        row = c.execute(
            """SELECT m.* FROM messages m JOIN groups g ON g.jid=m.grp
        WHERE selected=1 AND state='download' AND retry<=? ORDER BY id LIMIT 1""",
            (time.time(),),
        ).fetchone()
    if not row:
        return
    try:
        content = client.download_any(Message.FromString(row["media"]))
        if not content or len(content) > LIMIT or len(content) != row["bytes"]:
            raise ValueError("Attachment length mismatch")
        key = hashlib.sha256(content).hexdigest()
        with db(True) as c:
            if not c.execute(
                "SELECT 1 FROM groups WHERE jid=? AND selected=1", (row["grp"],)
            ).fetchone():
                return
            c.execute(
                "INSERT OR IGNORE INTO blobs(hash,mime,content) VALUES(?,?,?)",
                (key, row["mime"], content),
            )
            c.execute(
                "UPDATE messages SET blob=?,media=NULL,state='queued',attempt=0,retry=0,error=NULL WHERE id=?",
                (key, row["id"]),
            )
    except Exception as exc:
        with db(True) as c:
            retry(c, "messages", row["id"], row["attempt"], exc, "download")


def main():
    init()
    session = Path(os.getenv("SESSION_DIR", "/session"))
    session.mkdir(parents=True, exist_ok=True, mode=0o700)
    for name in ("neonize", "whatsmeow", "Whatsmeow", "httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.CRITICAL)
    client = NewClient(str(session / "device.sqlite"))
    online = threading.Event()

    def offline(reason):
        online.clear()
        with db(True) as c:
            if not c.execute("SELECT 1 FROM gaps WHERE finish IS NULL").fetchone():
                c.execute(
                    "INSERT INTO gaps(start,reason) VALUES(?,?)",
                    (float(get(c, "capture_beat", time.time())), reason),
                )
            put(c, "connection", reason)
            put(c, "qr", "")

    offline("Awaiting connection")

    @client.event.qr
    def qr(_, value):
        with db(True) as c:
            put(c, "qr", value.decode())
            put(c, "qr_at", time.time())
            put(c, "connection", "Pairing required")

    @client.event(ev.ConnectedEv)
    def connected(*_):
        with db(True) as c:
            c.execute("UPDATE gaps SET finish=? WHERE finish IS NULL", (time.time(),))
            put(c, "qr", "")
            put(c, "connection", "connected")
        online.set()

    for typ in (
        ev.DisconnectedEv,
        ev.LoggedOutEv,
        ev.ConnectFailureEv,
        ev.TemporaryBanEv,
        ev.KeepAliveTimeoutEv,
    ):
        client.event(typ)(lambda _, e: offline(type(e).__name__))
    client.event(ev.KeepAliveRestoredEv)(connected)

    def guarded(handler):
        def callback(client, event):
            try:
                handler(client, event)
            except Exception as exc:
                with db(True) as c:
                    incident(c, "Capture error: " + type(exc).__name__)
                log("capture_error", error=type(exc).__name__)

        return callback

    def undecryptable(_, e):
        grp = Jid2String(e.Info.MessageSource.Chat)
        with db(True) as c:
            if c.execute(
                "SELECT 1 FROM groups WHERE jid=? AND selected=1", (grp,)
            ).fetchone():
                incident(c, "Undecryptable selected-group message")

    client.event(ev.UndecryptableMessageEv)(guarded(undecryptable))
    client.event(ev.MessageEv)(guarded(live))
    client.event(ev.HistorySyncEv)(guarded(history))

    def service():
        # The group list changes rarely: refresh it once a week (or on the Settings button).
        with db() as c:
            last = float(get(c, "groups_refreshed", 0) or 0)
        refresh = time.monotonic() + max(0, last + GROUPS_EVERY - time.time())
        group_fails = 0
        beat = 0
        failed = False
        while True:
            try:
                if time.monotonic() >= beat:
                    with db(True) as c:
                        put(c, "capture_beat", time.time())
                    beat = time.monotonic() + 10
                if online.is_set():
                    with db() as c:
                        asked = get(c, "groups_refresh_now")
                    if asked:
                        refresh = 0
                        with db(True) as c:
                            c.execute("DELETE FROM settings WHERE key='groups_refresh_now'")
                    if time.monotonic() > refresh:
                        try:
                            groups = client.get_joined_groups()
                        except Exception as exc:
                            group_fails += 1
                            delay = group_delay(group_fails)
                            refresh = time.monotonic() + delay
                            log("groups_refresh_error", error=type(exc).__name__, fails=group_fails, wait=delay)
                            with db(True) as c:
                                put(c, "groups_fails", group_fails)
                                put(c, "groups_next", time.time() + delay)
                                put(c, "groups_error", type(exc).__name__)
                        else:
                            with db(True) as c:
                                for group in groups:
                                    c.execute(
                                        "INSERT INTO groups(jid,name) VALUES(?,?) ON CONFLICT(jid) DO UPDATE SET name=excluded.name",
                                        (Jid2String(group.JID), group.GroupName.Name),
                                    )
                                c.execute("DELETE FROM settings WHERE key IN ('groups_fails','groups_next','groups_error')")
                                put(c, "groups_refreshed", time.time())
                            group_fails = 0
                            log("groups_refreshed", count=len(groups))
                            refresh = time.monotonic() + GROUPS_EVERY
                    download(client)
                    if os.getenv("ALLOW_SELF_MESSAGE", "false").lower() == "true":
                        with db() as c:
                            job = c.execute(
                                "SELECT * FROM deliveries WHERE channel='whatsapp' AND state='queued' AND retry<=? ORDER BY id LIMIT 1",
                                (time.time(),),
                            ).fetchone()
                        if job:
                            try:
                                me = client.get_me().JID
                                if (
                                    me.Server != "s.whatsapp.net"
                                    or not me.User.isdigit()
                                ):
                                    raise ValueError("Missing own JID")
                                client.send_message(
                                    me.User + "@s.whatsapp.net", job["body"]
                                )
                                with db(True) as c:
                                    c.execute(
                                        "UPDATE deliveries SET state='sent',error=NULL WHERE id=?",
                                        (job["id"],),
                                    )
                            except Exception as exc:
                                with db(True) as c:
                                    retry(
                                        c,
                                        "deliveries",
                                        job["id"],
                                        job["attempt"],
                                        exc,
                                        "queued",
                                    )
                if failed:
                    with db(True) as c:
                        c.execute("DELETE FROM settings WHERE key='capture_error'")
                    failed = False
            except Exception as exc:
                failed = True
                log("capture_maintenance_error", error=type(exc).__name__)
                with db(True) as c:
                    put(c, "capture_error", type(exc).__name__)
            time.sleep(2)

    threading.Thread(target=service, daemon=True).start()
    client.connect()
    offline("Connection ended")


if __name__ == "__main__":
    main()
