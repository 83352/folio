import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from .analysis import analyze
from .calendar_sync import sync
from .db import compact, db, config, deadline_end, get, incident, init, local_now, log, parse_deadline, put, selected_groups
from .notify import deliver, enqueue

SECTIONS = [
    "Urgent information",
    "Assignments and submissions",
    "Upcoming examinations",
    "Schedule changes",
    "Important announcements",
    "Shared attachments",
    "Upcoming events",
    "Pending tasks",
    "Corrections",
]


def times(cfg):
    return sorted(set(cfg.get("schedules") or [cfg["schedule"]]))


def slot_at(local, slots):
    """The latest scheduled slot at or before local time, as 'YYYY-MM-DD HH:MM'."""
    now = local.strftime("%H:%M")
    past = [t for t in slots if t <= now]
    if past:
        return f"{local.date()} {past[-1]}"
    return f"{local.date() - timedelta(days=1)} {slots[-1]}"


def schedule(now=None):
    stamp = time.time() if now is None else now
    with db(True) as c:
        cfg = config(c)
        zone = ZoneInfo(cfg["timezone"])
        local = datetime.fromtimestamp(stamp, zone)
        slots = times(cfg)
        slot = slot_at(local, slots)
        day = datetime.fromisoformat(slot[:10]).date()
        last = get(c, "schedule_slot")
        if last is None and get(c, "schedule_day"):
            # Older installs tracked one digest per day at cfg["schedule"].
            last = f"{get(c, 'schedule_day')} {cfg['schedule']}"
        if last is None:
            # Anchor installation before the next scheduled boundary.
            put(c, "schedule_slot", slot)
            return
        if slot <= last:
            return
        groups = selected_groups(c)
        msgs = c.execute(
            """SELECT m.*,g.name,substr(b.extracted,1,260) extract FROM messages m JOIN groups g ON m.grp=g.jid
            LEFT JOIN blobs b ON b.hash=m.blob WHERE digested=0 AND state='done' ORDER BY m.id"""
        ).fetchall()
        pending = c.execute(
            "SELECT count(*) FROM messages WHERE state!='done'"
        ).fetchone()[0]
        previous = c.execute("SELECT coalesce(max(created),0) FROM digests").fetchone()[
            0
        ]
        gaps = c.execute(
            "SELECT count(*) FROM gaps WHERE finish IS NULL OR finish>=?", (previous,)
        ).fetchone()[0]
        connected = (
            get(c, "connection") == "connected"
            and stamp - float(get(c, "capture_beat", "0")) < 120
        )
        incomplete = pending or gaps or not connected or not groups
        sections = {s: [] for s in SECTIONS}
        items = c.execute(
            "SELECT * FROM items WHERE version>reported ORDER BY priority='urgent' DESC,id"
        ).fetchall()
        refs_of = {}
        for r in c.execute(
            """SELECT s.item,m.id,g.name FROM sources s JOIN messages m ON m.id=s.msg JOIN groups g ON g.jid=m.grp
            WHERE s.item IN (SELECT id FROM items WHERE version>reported) ORDER BY s.rowid"""
        ):
            refs_of.setdefault(r["item"], []).append(r)
        summaries_of = {}
        for r in c.execute(
            """SELECT s.msg,i.description FROM items i JOIN sources s ON s.item=i.id
            WHERE s.msg IN (SELECT id FROM messages WHERE digested=0 AND state='done' AND blob IS NOT NULL)"""
        ):
            summaries_of.setdefault(r["msg"], []).append(r["description"])
        for i in items:
            refs = refs_of.get(i["id"], [])
            line = (
                f"• {i['title']} — {i['description']}"
                + (f" · Due {i['deadline']}" if i["deadline"] else "")
                + f" · {i['confidence']} · "
                + ", ".join(f"{r['name']} #{r['id']}" for r in refs)
            )
            section = {
                "assignment": 1,
                "submission": 1,
                "exam": 2,
                "syllabus": 2,
                "timetable": 3,
                "cancellation": 3,
                "event": 6,
            }.get(i["category"], 4)
            if i["reported"]:
                section = 8
            elif i["priority"] == "urgent":
                section = 0
            sections[SECTIONS[section]].append(line)
            c.execute("UPDATE items SET reported=version WHERE id=?", (i["id"],))
        for m in msgs:
            if m["blob"]:
                summary = " ".join(summaries_of.get(m["id"], [])) or "Extract: " + (m["extract"] or "")
                sections[SECTIONS[5]].append(
                    f"• {m['filename'] or m['mime']} · #{m['id']} · {summary}"
                )
            if m["kind"] in ("edit", "delete"):
                sections[SECTIONS[8]].append(f"• {m['kind']} · {m['name']} #{m['id']}")
        pending_tasks = c.execute(
            "SELECT count(*) FROM items WHERE status='pending'"
        ).fetchone()[0]
        sections[SECTIONS[7]].append(
            f"{pending_tasks} open. See Assignments for the full list."
        )
        label = slot if len(slots) > 1 else str(day)
        body = [
            f"Academic digest · {label}",
            f"Coverage {'INCOMPLETE' if incomplete else 'observed'} · {len(msgs)} processed revisions · {len(items)} new or updated items",
        ]
        if incomplete:
            body.append(
                f"{pending} unprocessed or failed · {gaps} capture gaps · {groups} monitored groups · device {'online' if connected else 'offline'}"
            )
        previous_slot = slot_at(datetime.fromisoformat(slot).replace(tzinfo=zone) - timedelta(minutes=1), slots)
        if last < previous_slot:
            body.append(f"Catch-up report covering activity since {last}.")
        for name, lines in sections.items():
            if lines:
                body.extend(["", name, *lines])
        body = "\n".join(body)
        c.execute(
            "INSERT INTO digests(day,created,body) VALUES(?,?,?)",
            (slot, stamp, body),
        )
        c.executemany(
            "UPDATE messages SET digested=1 WHERE id=?", [(m["id"],) for m in msgs]
        )
        enqueue(c, "digest-" + slot, body, cfg)
        put(c, "schedule_slot", slot)


def housekeeping(prune=True):
    """Overdue marks and reminders run every 30 s; the retention deletes only when prune is set."""
    with db(True) as c:
        cfg = config(c)
        now = local_now(cfg)
        for i in c.execute(
            "SELECT * FROM items WHERE deadline IS NOT NULL AND status IN ('pending','overdue')"
        ):
            try:
                dt = parse_deadline(i["deadline"], now.tzinfo)
                end = deadline_end(i["deadline"], now.tzinfo)
            except ValueError:
                continue
            if now >= end and i["status"] == "pending":
                c.execute("UPDATE items SET status='overdue' WHERE id=?", (i["id"],))
            elif cfg["reminders"] and end > now and dt - now <= timedelta(hours=24):
                ref = c.execute(
                    "SELECT min(msg) FROM sources WHERE item=?", (i["id"],)
                ).fetchone()[0]
                enqueue(
                    c,
                    f"remind-{i['id']}-{i['deadline']}",
                    f"Deadline reminder · {i['title']}\n{i['deadline']} · Source #{ref}",
                    cfg,
                )
        put(c, "worker_beat", time.time())
        if not prune:
            return
        cutoff = time.time() - cfg["retention"] * 86400
        lost = c.execute(
            "SELECT count(*) FROM messages WHERE received<? AND (state!='done' OR digested=0)",
            (cutoff,),
        ).fetchone()[0]
        if lost:
            incident(c, f"Retention expired {lost} unreported revisions")
        expired = c.execute("DELETE FROM messages WHERE received<?", (cutoff,)).rowcount
        if expired:
            c.execute("DELETE FROM cache")
        c.execute(
            "DELETE FROM blobs WHERE hash NOT IN (SELECT blob FROM messages WHERE blob IS NOT NULL)"
        )
        c.execute(
            "DELETE FROM items WHERE status='completed' AND NOT EXISTS(SELECT 1 FROM sources WHERE item=items.id)"
        )
        c.execute("DELETE FROM digests WHERE created<?", (cutoff,))
        c.execute("DELETE FROM deliveries WHERE created<?", (cutoff,))
        c.execute("DELETE FROM service_log WHERE at<?", (cutoff,))
        old = time.time() - 180 * 86400
        c.execute("DELETE FROM usage WHERE at<?", (old,))
        c.execute("DELETE FROM gaps WHERE finish<?", (old,))
    compact()


def main():
    init()
    maintenance = prune_at = 0
    failed = False
    while True:
        try:
            schedule()
            if time.monotonic() >= maintenance:
                prune = time.monotonic() >= prune_at
                housekeeping(prune)
                if prune:
                    prune_at = time.monotonic() + 3600
                sync()
                maintenance = time.monotonic() + 30
            deliver()
            if failed:
                with db(True) as c:
                    c.execute("DELETE FROM settings WHERE key='worker_error'")
                failed = False
            if not analyze():
                time.sleep(2)
        except Exception as exc:
            failed = True
            log("worker_error", error=type(exc).__name__)
            with db(True) as c:
                put(c, "worker_error", type(exc).__name__)
            time.sleep(5)


if __name__ == "__main__":
    main()
