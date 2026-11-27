"""CalendarPort over Google Calendar REST (httpx). Called only by the executor (INV-1).

Timeout from settings, one retry on a network error, 5xx or an expired token (NF-1). The event id
is chosen by us, so a retry after a lost answer cannot create a second event: Google answers 409
and we treat that as done.
"""

import base64
import hashlib
import logging
from datetime import datetime
from typing import Any
from urllib.parse import quote

import httpx

from nod.adapters.ports import CalEvent, PortNotConnected
from nod.google_auth import GoogleTokens
from nod.phrases import t
from nod.settings import Settings

log = logging.getLogger(__name__)

API = "https://www.googleapis.com/calendar/v3"


class GoogleCalendar:
    def __init__(self, settings: Settings, tokens: GoogleTokens) -> None:
        self._s, self._tokens = settings, tokens

    async def _call(
        self,
        method: str,
        path: str,
        body: dict[str, Any],
        ok_409: bool = False,
        params: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        force = False
        for attempt in (1, 2):
            token = await self._tokens.access_token(force=force)  # PortNotConnected passes up
            try:
                async with self._tokens.client() as c:
                    r = await c.request(
                        method,
                        API + path,
                        json=body or None,
                        params=params,
                        headers={"Authorization": f"Bearer {token}"},
                    )
            except httpx.TransportError as e:  # timeouts included
                log.warning("google calendar %s failed: %s", path, type(e).__name__)
                if attempt == 2:
                    raise
                continue
            if r.status_code == 401 and attempt == 1:
                force = True
                continue
            if r.status_code == 409 and ok_409:
                return {}
            if r.status_code >= 500 and attempt == 1:
                continue
            if r.status_code in (401, 403):
                log.error("google calendar refused: %s", r.status_code)
                raise PortNotConnected(t(self._s.ui_lang, "google_off"))
            r.raise_for_status()
            return r.json()
        raise AssertionError("unreachable")  # pragma: no cover

    async def create_event(
        self,
        title: str,
        start: datetime,
        end: datetime,
        attendees: list[str] | None,
        event_key: str | None = None,
    ) -> str:
        # Google event id: base32hex lowercase (a-v0-9), 5-1024 chars. Derived from the key, so a
        # retry of the same card action (even after a restart) hits 409 instead of a 2nd event.
        key = event_key or f"{title}{start.isoformat()}{end.isoformat()}"
        event_id = base64.b32hexencode(hashlib.sha1(key.encode()).digest()).decode().lower()
        body: dict[str, Any] = {
            "id": event_id,
            "summary": title,
            "start": {"dateTime": start.isoformat()},
            "end": {"dateTime": end.isoformat()},
        }
        if attendees:
            body["attendees"] = [{"email": a} for a in attendees]
        cal = quote(self._s.google_calendar_id, safe="")
        got = await self._call("POST", f"/calendars/{cal}/events", body, ok_409=True)
        return str(got.get("id", event_id))

    async def busy(self, start: datetime, end: datetime) -> list[tuple[datetime, datetime]]:
        cal_id = self._s.google_calendar_id
        body = {
            "timeMin": start.isoformat(),
            "timeMax": end.isoformat(),
            "items": [{"id": cal_id}],
        }
        got = await self._call("POST", "/freeBusy", body)
        rows = got.get("calendars", {}).get(cal_id, {}).get("busy", [])
        return [
            (datetime.fromisoformat(b["start"]), datetime.fromisoformat(b["end"])) for b in rows
        ]

    async def upcoming(self, start: datetime, end: datetime) -> list[CalEvent]:
        cal = quote(self._s.google_calendar_id, safe="")
        params = {
            "timeMin": start.isoformat(),
            "timeMax": end.isoformat(),
            "singleEvents": "true",
            "orderBy": "startTime",
        }
        got = await self._call("GET", f"/calendars/{cal}/events", {}, params=params)
        out: list[CalEvent] = []
        for e in got.get("items", []):
            at = e.get("start", {}).get("dateTime")  # all-day events have only "date": skipped
            if e.get("status") == "cancelled" or not at:
                continue
            until = e.get("end", {}).get("dateTime", at)
            who = [a.get("displayName") or a.get("email", "") for a in e.get("attendees", [])]
            out.append(
                CalEvent(
                    e["id"],
                    e.get("summary", ""),
                    datetime.fromisoformat(at),
                    datetime.fromisoformat(until),
                    [w for w in who if w],
                )
            )
        return out
