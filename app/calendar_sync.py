import os
import time
from datetime import date, timedelta
from urllib.parse import quote
from .db import db, parse_deadline


def sync():
    calendar = os.getenv("GOOGLE_CALENDAR_ID")
    if not calendar:
        return
    with db() as c:
        i = c.execute(
            """SELECT * FROM items WHERE version>calendar_version AND calendar_retry<=? AND
        ((deadline IS NOT NULL AND (confidence='confirmed' OR calendar_confirmed=version)) OR calendar_version>0) ORDER BY id LIMIT 1""",
            (time.time(),),
        ).fetchone()
    if not i:
        return
    try:
        from google.oauth2.service_account import Credentials
        from google.auth.transport.requests import AuthorizedSession

        credentials = Credentials.from_service_account_file(
            os.environ["GOOGLE_APPLICATION_CREDENTIALS"],
            scopes=["https://www.googleapis.com/auth/calendar.events"],
        )
        url = (
            "https://www.googleapis.com/calendar/v3/calendars/"
            + quote(calendar, safe="")
            + "/events"
        )
        event_id = i["calendar_key"]
        with AuthorizedSession(credentials) as session:
            target = url + "/" + event_id
            if (
                i["status"] == "cancelled"
                or not i["deadline"]
                or (
                    i["confidence"] != "confirmed"
                    and i["calendar_confirmed"] != i["version"]
                )
            ):
                response = session.delete(target, timeout=25)
                if response.status_code not in (404, 410):
                    response.raise_for_status()
            else:
                when = i["deadline"]
                if len(when) == 10:
                    start, end = (
                        {"date": when},
                        {"date": str(date.fromisoformat(when) + timedelta(days=1))},
                    )
                else:
                    start, end = (
                        {"dateTime": when},
                        {
                            "dateTime": (
                                parse_deadline(when) + timedelta(minutes=1)
                            ).isoformat()
                        },
                    )
                payload = {
                    "summary": i["title"],
                    "description": i["description"],
                    "start": start,
                    "end": end,
                }
                response = session.patch(target, json=payload, timeout=25)
                if response.status_code == 404:
                    response = session.post(
                        url, json=payload | {"id": event_id}, timeout=25
                    )
                    if response.status_code == 409:
                        response = session.patch(target, json=payload, timeout=25)
                response.raise_for_status()
        with db(True) as c:
            c.execute(
                "UPDATE items SET calendar_version=?,calendar_error=NULL WHERE id=?",
                (i["version"], i["id"]),
            )
    except Exception as exc:
        with db(True) as c:
            c.execute(
                "UPDATE items SET calendar_retry=?,calendar_error=? WHERE id=?",
                (time.time() + 300, type(exc).__name__, i["id"]),
            )
