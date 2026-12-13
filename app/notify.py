import json
import os
import smtplib
import ssl
import time
from email.message import EmailMessage

import httpx
from .ai import checked
from .db import config, db, get, put, retry

NTFY_LIMIT = 3900  # ntfy turns longer messages into attachments


def ntfy_url(cfg):
    return cfg.get("ntfy_url") or os.getenv("NTFY_URL", "")


def ntfy_post(url, message, title, priority=3):
    if not url.startswith("https://"):
        raise ValueError("HTTPS ntfy URL required")
    params = {"title": title, "priority": str(priority)}
    if os.getenv("FOLIO_DASHBOARD_URL"):
        params["click"] = os.environ["FOLIO_DASHBOARD_URL"]
    response = httpx.post(url, content=message.encode(), params=params, timeout=30)
    response.raise_for_status()


def clip(text, limit=NTFY_LIMIT):
    data = text.encode()
    if len(data) <= limit:
        return text
    return data[: limit - 40].decode(errors="ignore").rstrip() + "\n… Open Folio for the rest."


def enqueue(c, key, body, cfg):
    channels = list(cfg["channels"])
    digest = key.startswith("digest-")
    if ntfy_url(cfg):
        if digest and cfg.get("ntfy_digest", "short") != "off":
            channels.append("ntfy")
        if not digest and cfg.get("ntfy_alerts"):
            channels.append("ntfy")
    if key.startswith("remind-") and cfg.get("push"):
        channels.append("push")
    for channel in channels:
        chunks = [body]
        if channel == "ntfy" and digest:
            chunks = [clip(body) if cfg.get("ntfy_digest") == "full" else "Your Folio digest is ready."]
        if channel == "telegram":
            chunks = []
            section = ""
            for line in body.splitlines(True):
                while len(line.encode("utf-16-le")) > 7000:
                    chunks.append(line[:1600])
                    line = line[1600:]
                if len((section + line).encode("utf-16-le")) > 7000:
                    chunks.append(section)
                    section = ""
                section += line
            if section:
                chunks.append(section)
        c.executemany(
            "INSERT OR IGNORE INTO deliveries(key,channel,body) VALUES(?,?,?)",
            [(f"{key}/{channel}/{n}", channel, part) for n, part in enumerate(chunks)],
        )


def send(row):
    channel = row["channel"]
    if channel == "telegram":
        chat = os.environ["TELEGRAM_CHAT_ID"]
        if not chat.isdecimal():
            raise ValueError("Personal Telegram chat ID required")
        checked(
            httpx.post(
                "https://api.telegram.org/bot"
                + os.environ["TELEGRAM_TOKEN"]
                + "/sendMessage",
                json={
                    "chat_id": chat,
                    "text": row["body"],
                    "link_preview_options": {"is_disabled": True},
                },
                timeout=30,
            )
        )
    elif channel == "email":
        msg = EmailMessage()
        msg["Subject"] = row["body"].splitlines()[0][:120]
        msg["From"] = os.environ["SMTP_FROM"]
        msg["To"] = os.environ["EMAIL_TO"]
        msg.set_content(row["body"])
        with smtplib.SMTP_SSL(
            os.environ["SMTP_HOST"],
            int(os.getenv("SMTP_PORT", "465")),
            context=ssl.create_default_context(),
            timeout=30,
        ) as smtp:
            smtp.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
            smtp.send_message(msg)
    elif channel == "ntfy":
        with db() as c:
            url = ntfy_url(config(c))
        kind = row["key"].split("-")[0]
        if kind == "digest":
            ntfy_post(url, row["body"], "Folio digest")
        else:
            title, _, rest = row["body"].partition("\n")
            title = title.replace("Deadline reminder · ", "Due soon: ", 1)
            ntfy_post(url, clip(rest or title), title[:120], 4 if kind == "alert" else 3)
    elif channel == "push":
        from . import webpush

        title, _, rest = row["body"].partition("\n")
        message = {
            "title": title.replace("Deadline reminder · ", "Due soon: ", 1)[:120],
            "body": rest[:200],
            "url": "/#tasks",
            "tag": row["key"].split("/")[0],
        }
        with db() as c:
            subs = json.loads(get(c, "push_subs", "[]"))
        if not subs:
            return
        alive = [s for s in subs if webpush.send(s, message)]
        if len(alive) != len(subs):
            with db(True) as c:
                current = json.loads(get(c, "push_subs", "[]"))
                gone = {s["endpoint"] for s in subs} - {s["endpoint"] for s in alive}
                put(c, "push_subs", json.dumps([s for s in current if s["endpoint"] not in gone]))
    elif channel == "webhook":
        url = os.environ["WEBHOOK_URL"]
        if not url.startswith("https://"):
            raise ValueError("HTTPS webhook required")
        resp = httpx.post(
            url,
            json={"id": row["key"], "text": row["body"]},
            headers={
                "Idempotency-Key": row["key"],
                "Authorization": "Bearer " + os.getenv("WEBHOOK_TOKEN", ""),
            },
            timeout=30,
        )
        resp.raise_for_status()
    else:
        raise ValueError("Unknown channel")


def deliver():
    with db() as c:
        row = c.execute(
            "SELECT * FROM deliveries WHERE state='queued' AND retry<=? AND channel!='whatsapp' ORDER BY id LIMIT 1",
            (time.time(),),
        ).fetchone()
    if row:
        try:
            send(row)
            with db(True) as c:
                c.execute(
                    "UPDATE deliveries SET state='sent',error=NULL WHERE id=?",
                    (row["id"],),
                )
        except Exception as exc:
            with db(True) as c:
                retry(c, "deliveries", row["id"], row["attempt"], exc, "queued")
