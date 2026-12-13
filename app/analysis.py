import hashlib
import json
import re
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from . import ai
from .attachments import bounded, extract
from .db import config, db, parse_deadline, retry
from .notify import enqueue


def document(row, cfg):
    if not row["blob"]:
        return ""
    with db() as c:
        b = c.execute("SELECT * FROM blobs WHERE hash=?", (row["blob"],)).fetchone()
    if b["extracted"] is not None:
        return b["extracted"]
    try:
        text = extract(b["content"], b["mime"])
    except ValueError:
        data = b["content"]
        mime = next(
            (
                m
                for sig, m in [
                    (b"OggS", "audio/ogg"),
                    (b"\xff\xfb", "audio/mpeg"),
                    (b"ID3", "audio/mpeg"),
                    (b"\xff\xd8\xff", "image/jpeg"),
                    (b"\x89PNG\r\n\x1a\n", "image/png"),
                ]
                if data.startswith(sig)
            ),
            None,
        )
        if not mime:
            raise
        text = bounded(ai.transcribe(cfg, mime, data))
    with db(True) as c:
        c.execute("UPDATE blobs SET extracted=? WHERE hash=?", (text, row["blob"]))
    return text


TRIVIAL = {
    "ok", "okay", "okk", "k", "kk", "ok sir", "ok mam", "ok maam", "okay sir", "okay mam",
    "thanks", "thank you", "thanku", "thank u", "thanks sir", "thank you sir", "thank you mam",
    "tq", "ty", "thx", "yes", "yes sir", "yes mam", "no", "noted", "sure", "done", "fine",
    "hi", "hello", "hii", "good morning", "good night", "good evening", "gm", "gn", "welcome",
}


def trivial(row):
    """A plain acknowledgement that can't hold a task, so it skips the AI call."""
    if row["kind"] != "message" or row["mime"] or row["blob"]:
        return False
    text = re.sub(r"[\s.!,]+", " ", row["body"].lower()).strip()
    return not re.search(r"\w", text) or (len(text) <= 25 and text in TRIVIAL)


def source_context(c, row):
    # Two small index lookups instead of sorting the whole group.
    quoted = c.execute(
        "SELECT id,body FROM messages WHERE grp=? AND mid=? AND id<? ORDER BY id DESC LIMIT 5",
        (row["grp"], row["quoted"], row["id"]),
    ).fetchall() if row["quoted"] else []
    recent = c.execute(
        "SELECT id,body FROM messages WHERE grp=? AND id<? AND body!='' ORDER BY id DESC LIMIT 5",
        (row["grp"], row["id"]),
    ).fetchall()
    seen, prior = set(), []
    for r in [*quoted, *recent]:
        if r["id"] not in seen and len(prior) < 5:
            seen.add(r["id"])
            prior.append(r)
    items = c.execute(
        """SELECT DISTINCT i.id,i.title,i.deadline FROM items i JOIN sources s ON i.id=s.item
      JOIN messages m ON s.msg=m.id WHERE m.grp=? ORDER BY i.id DESC LIMIT 25""",
        (row["grp"],),
    ).fetchall()
    return {
        "conversation": [ai.redact(r["body"][:700]) for r in prior],
        "items": [dict(i) for i in items],
    }


def evidence_date(f, text):
    if (
        not f.deadline
        or not f.date_evidence
        or f.date_evidence not in text
        or f.confidence != "confirmed"
    ):
        return None
    try:
        dt = parse_deadline(f.deadline)
        # Publish only dates independently matched to literal source evidence.
        formats = ["%Y-%m-%d", "%d %B %Y", "%d %b %Y", "%B %d, %Y", "%b %d, %Y"]
        if not any(
            dt.strftime(fmt).lower() in f.date_evidence.lower()
            or dt.strftime(fmt).lstrip("0").lower() in f.date_evidence.lower()
            for fmt in formats
        ):
            return None
        if len(f.deadline) > 10 and f.deadline not in f.date_evidence:
            return dt.date().isoformat()
        return f.deadline
    except ValueError:
        return None


def persist(c, row, f, text, allowed, cfg):
    deadline = evidence_date(f, text)
    confidence = "ambiguous" if f.deadline and not deadline else f.confidence
    prior = None
    if f.corrects in allowed:
        prior = c.execute("SELECT * FROM items WHERE id=?", (f.corrects,)).fetchone()
    if not prior and row["kind"] == "edit":
        prior = c.execute(
            """SELECT i.* FROM items i JOIN sources s ON i.id=s.item JOIN messages m ON s.msg=m.id
        WHERE m.grp=? AND m.mid=? AND i.category=? ORDER BY i.id DESC LIMIT 1""",
            (row["grp"], row["mid"], f.category),
        ).fetchone()
    if not prior:
        prior = c.execute(
            """SELECT DISTINCT i.* FROM items i JOIN sources s ON i.id=s.item JOIN messages m ON m.id=s.msg
            WHERE i.title=? COLLATE NOCASE AND i.category=? AND i.deadline IS ? AND (m.body=? AND m.body!='' OR m.blob=?)
            AND abs(m.at-?)<604800 LIMIT 1""",
            (f.title, f.category, deadline, row["body"], row["blob"], row["at"]),
        ).fetchone()
    vals = (
        f.title,
        f.description,
        f.category,
        f.subject,
        deadline,
        f.priority,
        confidence,
        f.action,
    )
    if prior:
        item = prior["id"]
        if not prior["manual"] and (f.corrects in allowed or row["kind"] == "edit"):
            c.execute(
                """UPDATE items SET title=?,description=?,category=?,subject=?,deadline=?,priority=?,confidence=?,action=?,version=version+1 WHERE id=?""",
                (*vals, item),
            )
    else:
        item = c.execute(
            """INSERT INTO items(title,description,category,subject,deadline,priority,confidence,action,status)
        VALUES(?,?,?,?,?,?,?,?,?)""",
            (*vals, "pending" if f.action else "info"),
        ).lastrowid
    if (
        prior
        and not prior["manual"]
        and (f.corrects in allowed or row["kind"] == "edit")
    ):
        if f.cancelled and confidence == "confirmed":
            c.execute("UPDATE items SET status='cancelled' WHERE id=?", (item,))
        elif prior["status"] == "overdue" and deadline != prior["deadline"]:
            c.execute("UPDATE items SET status='pending' WHERE id=?", (item,))
    c.execute("INSERT OR IGNORE INTO sources VALUES(?,?)", (item, row["id"]))
    for extra in f.additional_sources:
        c.execute("INSERT OR IGNORE INTO sources VALUES(?,?)", (item, extra))
    if (
        f.category in cfg["urgent"]
        or (f.priority in ("high", "urgent") and "high" in cfg["urgent"])
    ) and (not prior or f.corrects in allowed):
        enqueue(
            c,
            f"alert-{item}-{row['id']}",
            f"{f.category.title()} · {f.title}\n{f.description}\nSource #{row['id']} · {confidence}",
            cfg,
        )


def analyze():
    with db() as c:
        cfg = config(c)
        rows = c.execute(
            "SELECT * FROM messages WHERE state='queued' AND retry<=? ORDER BY id LIMIT 6",
            (time.time(),),
        ).fetchall()
    if not rows:
        return False
    batch = []
    for r in rows:
        if r["grp"] != rows[0]["grp"]:
            continue
        # Analyze replies, edits and withdrawals after committing prior evidence.
        if r["quoted"] or r["kind"] != "message":
            if not batch:
                batch.append(r)
            break
        batch.append(r)
    rows = batch
    records = []
    candidates = {}
    for row in rows:
        try:
            if row["kind"] == "delete":
                with db(True) as c:
                    c.execute(
                        """UPDATE items SET confidence='ambiguous',version=version+1 WHERE id IN
                        (SELECT s.item FROM sources s JOIN messages m ON m.id=s.msg WHERE m.grp=? AND m.mid=?)""",
                        (row["grp"], row["mid"]),
                    )
                    c.execute(
                        "UPDATE messages SET state='done',error=NULL WHERE id=?",
                        (row["id"],),
                    )
                continue
            if trivial(row):
                with db(True) as c:
                    c.execute("UPDATE messages SET state='done',error=NULL WHERE id=?", (row["id"],))
                continue
            body = ai.redact(bounded(row["body"] + "\n" + document(row, cfg)))
            stamp = datetime.fromtimestamp(
                row["at"], ZoneInfo(cfg["timezone"])
            ).isoformat()
            records.append(
                {
                    "source": row["id"],
                    "at": stamp,
                    "text": body,
                    "kind": row["kind"],
                    "quoted": ai.redact(row["quoted_text"] or "")[:1500],
                }
            )
            candidates[row["id"]] = row
            if row["kind"] == "edit" or row["quoted"]:
                break
        except Exception as exc:
            with db(True) as c:
                retry(c, "messages", row["id"], row["attempt"], exc, "queued")
    if not records:
        return True
    try:
        with db() as c:
            ctx = source_context(c, candidates[records[0]["source"]])
        ids = {x["id"] for x in ctx["items"]}
        # Forwarded standalone notices share results only for identical source date/content.
        standalone = (
            len(records) == 1
            and not candidates[records[0]["source"]]["quoted"]
            and records[0]["kind"] == "message"
        )
        key = hashlib.sha256(
            json.dumps(
                [
                    cfg["provider"],
                    cfg["model"],
                    records[0]["at"][:10],
                    records[0]["text"],
                ]
            ).encode()
        ).hexdigest()
        with db() as c:
            cached = (
                c.execute("SELECT result FROM cache WHERE key=?", (key,)).fetchone()
                if standalone
                else None
            )
        if cached:
            findings = [
                ai.Finding.model_validate(x | {"source": records[0]["source"]})
                for x in json.loads(cached[0])
            ]
        else:
            findings = ai.ask(cfg, records, ctx)
        texts = {r["source"]: r["text"] for r in records}
        with db(True) as c:
            for f in findings:
                if (
                    any(id not in texts for id in f.additional_sources)
                    or f.source not in texts
                    or f.evidence not in texts[f.source]
                    or (f.corrects is not None and f.corrects not in ids)
                ):
                    raise ValueError("Unverified evidence")
                persist(c, candidates[f.source], f, texts[f.source], ids, cfg)
            for id in texts:
                c.execute(
                    "UPDATE messages SET state='done',error=NULL WHERE id=?", (id,)
                )
            if (
                standalone
                and findings
                and all(
                    f.corrects is None and not f.additional_sources and f.deadline
                    for f in findings
                )
            ):
                c.execute(
                    "INSERT OR IGNORE INTO cache VALUES(?,?)",
                    (key, json.dumps([f.model_dump() for f in findings])),
                )
    except Exception as exc:
        with db(True) as c:
            for row in candidates.values():
                retry(c, "messages", row["id"], row["attempt"], exc, "queued")
    return True
