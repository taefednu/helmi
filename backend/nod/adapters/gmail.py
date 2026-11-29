"""GmailPort over Gmail REST (httpx), same style as gcal.py. Called by the poller (read) and by
the executor (send, INV-1). Mail text and addresses never reach a log line.

A send is not idempotent (Gmail has no client id for it): it is retried only after a 401 (the
request never ran), never after a timeout or a 5xx.
"""

import base64
import logging
import re
from datetime import UTC, datetime
from email.message import EmailMessage
from email.utils import parseaddr
from typing import Any

import httpx

from nod.adapters.ports import Mail, PortNotConnected
from nod.google_auth import GoogleTokens
from nod.phrases import t
from nod.settings import Settings

log = logging.getLogger(__name__)

API = "https://gmail.googleapis.com/gmail/v1/users/me"
# Promotions, Social, Updates and Forums are mailings; a thread with these is not "a person"
BULK_LABELS = {"CATEGORY_PROMOTIONS", "CATEGORY_SOCIAL", "CATEGORY_UPDATES", "CATEGORY_FORUMS"}
BULK_PRECEDENCE = {"bulk", "list", "junk"}
_AUTO = re.compile(r"no-?reply|do-?not-?reply|mailer-daemon|postmaster", re.IGNORECASE)
_TAGS = re.compile(r"<(script|style)\b.*?</\1>|<[^>]+>", re.IGNORECASE | re.DOTALL)
_HEADERS = ("From", "Subject", "List-Unsubscribe", "Precedence", "Auto-Submitted")


def is_bulk(headers: dict[str, str], labels: list[str]) -> bool:
    """A mailing or an automatic mail, not a person writing to the user."""
    if BULK_LABELS & set(labels) or "SENT" in labels:
        return True
    if "list-unsubscribe" in headers:
        return True
    if headers.get("precedence", "").lower() in BULK_PRECEDENCE:
        return True
    if headers.get("auto-submitted", "no").lower() != "no":
        return True
    return _AUTO.search(parseaddr(headers.get("from", ""))[1]) is not None


def _headers(msg: dict[str, Any]) -> dict[str, str]:
    rows = msg.get("payload", {}).get("headers", [])
    return {str(h.get("name", "")).lower(): str(h.get("value", "")) for h in rows}


def _line(s: str) -> str:
    return " ".join(s.split())  # no newline can get into a header we write


def _b64(data: str) -> str:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", "replace")


def _body(part: dict[str, Any]) -> tuple[str, str]:
    """(plain, html) text of a MIME tree; the first of each kind wins."""
    plain = html = ""
    mime = part.get("mimeType", "")
    data = part.get("body", {}).get("data")
    if data and mime == "text/plain":
        plain = _b64(data)
    elif data and mime == "text/html":
        html = _b64(data)
    for sub in part.get("parts", []):
        p, h = _body(sub)
        plain, html = plain or p, html or h
    return plain, html


def _mail(msg: dict[str, Any], cap: int, text: bool) -> Mail:
    h = _headers(msg)
    name, addr = parseaddr(h.get("from", ""))
    body = ""
    if text:
        plain, html = _body(msg.get("payload", {}))
        body = (plain or _TAGS.sub(" ", html)).strip()[:cap]
    ms = msg.get("internalDate")
    return Mail(
        id=msg["id"],
        thread_id=msg.get("threadId", msg["id"]),
        sender=name or addr,
        sender_email=addr,
        subject=_line(h.get("subject", "")),
        text=body,
        at=datetime.fromtimestamp(int(ms) / 1000, UTC) if ms else None,
        from_me="SENT" in msg.get("labelIds", []),
    )


def _why(r: httpx.Response) -> str:
    """Google's own reason for a refusal (SERVICE_DISABLED, insufficientPermissions...): an error
    envelope about the request, never mail text."""
    try:
        e = r.json()["error"]
        reasons = ",".join(str(x.get("reason", "")) for x in e.get("errors", []))
        return f"{e.get('status', '')} {reasons} {str(e.get('message', ''))[:200]}".strip()
    except (ValueError, KeyError, TypeError, AttributeError):
        return "unparsed"


class GoogleMail:
    def __init__(self, settings: Settings, tokens: GoogleTokens) -> None:
        self._s, self._tokens = settings, tokens

    def _off(self) -> PortNotConnected:
        return PortNotConnected(t(self._s.ui_lang, "gmail_off"))

    async def _call(self, method: str, path: str, *, idempotent: bool, **kw: Any) -> dict[str, Any]:
        if not self._tokens.gmail_granted():  # an older sign-in: no network, a clear answer
            raise self._off()
        force = False
        for attempt in (1, 2):
            token = await self._tokens.access_token(force=force)  # PortNotConnected passes up
            try:
                async with self._tokens.client() as c:
                    r = await c.request(
                        method, API + path, headers={"Authorization": f"Bearer {token}"}, **kw
                    )
            except httpx.TransportError as e:
                log.warning("gmail %s failed: %s", method, type(e).__name__)
                if attempt == 2 or not idempotent:
                    raise
                continue
            if r.status_code == 401 and attempt == 1:
                force = True
                continue
            if r.status_code >= 500 and attempt == 1 and idempotent:
                continue
            if r.status_code in (401, 403):  # no scope, API off or access revoked
                log.error("gmail refused: %s %s", r.status_code, _why(r))
                raise self._off()
            r.raise_for_status()
            return r.json()
        raise AssertionError("unreachable")  # pragma: no cover

    async def _get(self, message_id: str, full: bool) -> dict[str, Any]:
        params: dict[str, Any] = {"format": "full" if full else "metadata"}
        if not full:
            params["metadataHeaders"] = list(_HEADERS)
        return await self._call("GET", f"/messages/{message_id}", idempotent=True, params=params)

    async def new_mail(self, since: datetime, limit: int) -> list[Mail]:
        q = f"in:inbox is:unread after:{int(since.timestamp())}"
        got = await self._call(
            "GET", "/messages", idempotent=True, params={"q": q, "maxResults": limit * 4}
        )
        out: list[Mail] = []
        for ref in got.get("messages", []):
            msg = await self._get(ref["id"], full=False)
            if is_bulk(_headers(msg), msg.get("labelIds", [])):
                continue
            out.append(_mail(msg, 0, text=False))
        out.sort(key=lambda m: m.at or since)
        return out[:limit]

    async def read(self, message_id: str) -> Mail:
        return _mail(await self._get(message_id, full=True), self._s.gmail_body_chars, text=True)

    async def thread(self, thread_id: str, limit: int) -> list[Mail]:
        got = await self._call(
            "GET", f"/threads/{thread_id}", idempotent=True, params={"format": "full"}
        )
        cap = self._s.gmail_body_chars
        return [_mail(m, cap, text=True) for m in got.get("messages", [])][-limit:]

    async def own_mail(self, limit: int) -> list[Mail]:
        got = await self._call(
            "GET", "/messages", idempotent=True, params={"q": "in:sent", "maxResults": limit}
        )
        return [await self.read(ref["id"]) for ref in got.get("messages", [])]

    async def send_reply(self, message_id: str, to_email: str, text: str) -> str:
        orig = await self._call(
            "GET",
            f"/messages/{message_id}",
            idempotent=True,
            params={
                "format": "metadata",
                "metadataHeaders": ["From", "Reply-To", "Subject", "Message-ID", "References"],
            },
        )
        h = _headers(orig)
        # Reply-To is ignored: a sender could point it at someone else than the card shows
        to = parseaddr(h.get("from", ""))[1]
        if not to or to.lower() != to_email.lower():
            raise ValueError("the recipient is not the sender of the mail")
        subject = _line(h.get("subject", ""))
        mid = _line(h.get("message-id", ""))
        mail = EmailMessage()
        mail["To"] = to
        mail["Subject"] = subject if subject.lower().startswith("re:") else f"Re: {subject}"
        if mid:
            mail["In-Reply-To"] = mid
            mail["References"] = _line(f"{h.get('references', '')} {mid}")
        mail.set_content(text)
        raw = base64.urlsafe_b64encode(mail.as_bytes()).decode()
        sent = await self._call(
            "POST",
            "/messages/send",
            idempotent=False,
            json={"raw": raw, "threadId": orig.get("threadId", "")},
        )
        return str(sent.get("id", ""))
