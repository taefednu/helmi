"""Gmail: new mail from people -> a card; a tap -> one reply through the executor, nothing else
sends (INV-1). No network: httpx MockTransport and FakeGmail."""

import base64
import json
import logging
from collections.abc import AsyncIterator, Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from email import message_from_bytes
from pathlib import Path
from typing import Any

import httpx
import pytest

from nod.adapters.fake import FakeCalendar, FakeGmail, FakeTelegram
from nod.adapters.gmail import GoogleMail, is_bulk
from nod.adapters.ports import Mail, PortNotConnected
from nod.agent.inbox import InboxInput
from nod.agent.runtime import AgentError, Draft, Image, Limits, StepHook, Tool
from nod.agent.triage import TriageResult
from nod.db import OWNER_ID, UserDb, open_db
from nod.executor import Ports, execute
from nod.gateway import Hub
from nod.gmail_ingest import GmailInbox
from nod.google_auth import GMAIL_SCOPES, SCOPES, GoogleTokens
from nod.queue import Queue
from nod.schemas import Card, GmailSend
from nod.settings import Settings
from tests.test_executor import make

T0 = datetime(2026, 11, 29, 9, 0, tzinfo=UTC)
BODY = "the-secret-body-of-a-mail"
REPLY = "Yes, Thursday works."


def tmail(**kw: Any) -> Mail:
    base = Mail(
        id="m1", thread_id="t1", sender="Alina", sender_email="alina@example.com",
        subject="Meeting", text=BODY, at=T0 + timedelta(minutes=1),
    )  # fmt: skip
    return replace(base, **kw)


def settings(tmp_path: Path, scopes: Sequence[str] = SCOPES, **kw: Any) -> Settings:
    path = tmp_path / "google_token.json"
    path.write_text(
        json.dumps(
            {
                "access_token": "AT",
                "refresh_token": "RT",
                "expires_at": 9e12,
                "scope": " ".join(scopes),
            }
        )
    )
    return Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        db_path=":memory:", google_client_id="cid", google_token_path=path, **kw,
    )  # fmt: skip


# ── scopes and the "reconnect" answer ────────────────────────────────────
def test_gmail_scopes_are_asked_and_a_token_without_them_is_not_granted(tmp_path: Path) -> None:
    assert set(GMAIL_SCOPES) <= set(SCOPES)
    assert GoogleTokens(settings(tmp_path)).gmail_granted()
    old = [s for s in SCOPES if s not in GMAIL_SCOPES]
    assert not GoogleTokens(settings(tmp_path, old)).gmail_granted()


async def test_a_token_without_gmail_scopes_says_reconnect_and_makes_no_request(
    tmp_path: Path,
) -> None:
    s = settings(tmp_path, [x for x in SCOPES if x not in GMAIL_SCOPES])
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return httpx.Response(200, json={})

    port = GoogleMail(s, GoogleTokens(s, httpx.MockTransport(handler)))
    with pytest.raises(PortNotConnected, match="reconnect Google"):
        await port.new_mail(T0, 5)
    with pytest.raises(PortNotConnected, match="reconnect Google"):
        await port.send_reply("m1", "a@example.com", "x")
    assert seen == []


# ── the adapter: mailings out, a reply in the same thread ────────────────
def _hdr(**h: str) -> list[dict[str, str]]:
    return [{"name": k.replace("_", "-"), "value": v} for k, v in h.items()]


def _meta(mid: str, labels: list[str], **h: str) -> dict[str, Any]:
    return {
        "id": mid, "threadId": "t-" + mid, "labelIds": labels,
        "internalDate": str(int((T0 + timedelta(minutes=int(mid[1:]))).timestamp() * 1000)),
        "payload": {"headers": _hdr(From="Alina <alina@example.com>", Subject="Hi", **h)},
    }  # fmt: skip


def test_is_bulk_drops_mailings_and_automatic_mail() -> None:
    human = {"from": "Alina <alina@example.com>"}
    assert not is_bulk(human, ["INBOX", "UNREAD"])
    assert is_bulk(human, ["INBOX", "CATEGORY_PROMOTIONS"])
    assert is_bulk(human, ["CATEGORY_UPDATES"]) and is_bulk(human, ["CATEGORY_SOCIAL"])
    assert is_bulk(human | {"list-unsubscribe": "<mailto:x@y>"}, [])
    assert is_bulk(human | {"precedence": "bulk"}, [])
    assert is_bulk(human | {"auto-submitted": "auto-generated"}, [])
    assert is_bulk({"from": "No Reply <noreply@shop.example>"}, [])
    assert is_bulk(human, ["SENT"])


async def test_new_mail_lists_only_people(tmp_path: Path) -> None:
    s = settings(tmp_path)
    queries: list[str] = []
    meta = {
        "m1": _meta("m1", ["INBOX", "UNREAD"]),
        "m2": _meta("m2", ["INBOX", "UNREAD"], List_Unsubscribe="<https://x/u>"),
        "m3": _meta("m3", ["INBOX", "CATEGORY_PROMOTIONS"]),
        "m4": _meta("m4", ["INBOX", "UNREAD"]),
    }

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/messages"):
            queries.append(req.url.params["q"])
            return httpx.Response(200, json={"messages": [{"id": k} for k in meta]})
        return httpx.Response(200, json=meta[req.url.path.rsplit("/", 1)[1]])

    port = GoogleMail(s, GoogleTokens(s, httpx.MockTransport(handler)))
    got = await port.new_mail(T0, 5)
    assert [m.id for m in got] == ["m1", "m4"] and got[0].sender == "Alina"
    assert "is:unread" in queries[0] and "in:inbox" in queries[0]


async def test_send_reply_goes_to_the_sender_in_the_same_thread(tmp_path: Path) -> None:
    s = settings(tmp_path)
    posts: list[dict[str, Any]] = []
    orig = {
        "id": "m1", "threadId": "t1",
        "payload": {
            "headers": _hdr(
                From="Alina <alina@example.com>", Subject="Meeting", Message_ID="<a@x>",
                References="<z@x>", Reply_To="Alina <evil@elsewhere.example>",
            )
        },
    }  # fmt: skip

    def handler(req: httpx.Request) -> httpx.Response:
        if req.method == "POST":
            posts.append(json.loads(req.content))
            return httpx.Response(200, json={"id": "sent1"})
        return httpx.Response(200, json=orig)

    port = GoogleMail(s, GoogleTokens(s, httpx.MockTransport(handler)))
    assert await port.send_reply("m1", "alina@example.com", REPLY) == "sent1"
    assert posts[0]["threadId"] == "t1"
    raw = base64.urlsafe_b64decode(posts[0]["raw"])
    mail = message_from_bytes(raw)
    assert mail["To"] == "alina@example.com" and "evil" not in raw.decode()  # Reply-To ignored
    assert mail["Subject"] == "Re: Meeting"
    assert mail["In-Reply-To"] == "<a@x>" and mail["References"] == "<z@x> <a@x>"
    assert REPLY in raw.decode()


async def test_a_reply_to_another_address_than_the_senders_is_refused(tmp_path: Path) -> None:
    s = settings(tmp_path)
    posts: list[int] = []
    orig = {
        "id": "m1",
        "threadId": "t1",
        "payload": {"headers": _hdr(From="Alina <a@example.com>")},
    }

    def handler(req: httpx.Request) -> httpx.Response:
        posts.extend([1] if req.method == "POST" else [])
        return httpx.Response(200, json=orig)

    port = GoogleMail(s, GoogleTokens(s, httpx.MockTransport(handler)))
    with pytest.raises(ValueError):
        await port.send_reply("m1", "evil@elsewhere.example", "x")
    assert posts == []


async def test_a_send_is_not_repeated_after_a_5xx_but_after_a_401_it_is(tmp_path: Path) -> None:
    s = settings(tmp_path)
    orig = {"id": "m1", "threadId": "t1", "payload": {"headers": _hdr(From="a@example.com")}}
    posts: list[int] = []
    answers = [500]

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.host == "oauth2.googleapis.com":
            return httpx.Response(200, json={"access_token": "AT2", "expires_in": 3600})
        if req.method == "POST":
            posts.append(answers[0])
            return httpx.Response(answers[0], json={"id": "s"})
        return httpx.Response(200, json=orig)

    port = GoogleMail(s, GoogleTokens(s, httpx.MockTransport(handler)))
    with pytest.raises(httpx.HTTPStatusError):
        await port.send_reply("m1", "a@example.com", "x")
    assert posts == [500]  # one POST: the 5xx may have sent it
    posts.clear()
    answers[0] = 401
    with pytest.raises(PortNotConnected):  # 401 -> refresh -> one more try -> 401 again
        await port.send_reply("m1", "a@example.com", "x")
    assert posts == [401, 401]


async def test_a_403_logs_googles_reason_and_no_mail_text(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    s = settings(tmp_path)
    err = {"error": {"status": "PERMISSION_DENIED", "message": "Gmail API has not been used",
                     "errors": [{"reason": "accessNotConfigured"}]}}  # fmt: skip
    port = GoogleMail(
        s, GoogleTokens(s, httpx.MockTransport(lambda req: httpx.Response(403, json=err)))
    )
    with caplog.at_level(logging.ERROR), pytest.raises(PortNotConnected):
        await port.new_mail(T0, 5)
    assert "PERMISSION_DENIED accessNotConfigured Gmail API has not been used" in caplog.text


# ── the executor: only an approved card sends, exactly once ──────────────
ACTION: dict[str, Any] = {
    "kind": "gmail.send", "message_id": "m1", "to_name": "Alina",
    "to_email": "alina@example.com", "text": REPLY,
}  # fmt: skip


def _ports(gmail: FakeGmail | None) -> Ports:
    return Ports(FakeTelegram(), FakeCalendar(), gmail)


# tz: INV-1
async def test_approved_mail_card_sends_once_and_leaves_a_receipt() -> None:
    g = FakeGmail()
    r = await execute(make([ACTION]), _ports(g))
    assert g.to == ["alina@example.com"]  # the stored address, nothing else
    assert r.ok and g.sent == [("m1", REPLY)] and r.summary == ["Sent to alina@example.com"]


# tz: INV-2
@pytest.mark.parametrize("status", ["pending", "skipped", "expired", "executing", "done"])
async def test_a_mail_card_that_is_not_approved_sends_nothing(status: str) -> None:
    g = FakeGmail()
    r = await execute(make([ACTION], status), _ports(g))
    assert not r.ok and g.sent == [] and g.calls == []


async def test_a_mail_card_without_gmail_fails_with_the_reconnect_text() -> None:
    r = await execute(make([ACTION]), _ports(None))
    assert not r.ok and "reconnect Google" in r.error and r.retry


async def test_a_timeout_on_a_mail_send_is_not_retried_and_the_log_has_no_text(
    caplog: pytest.LogCaptureFixture,
) -> None:
    class Slow(FakeGmail):
        async def send_reply(self, message_id: str, to_email: str, text: str) -> str:
            raise TimeoutError(text)

    with caplog.at_level(logging.DEBUG):
        r = await execute(make([ACTION]), _ports(Slow()))
    assert not r.ok and not r.retry and "Gmail" in r.error
    assert REPLY not in caplog.text and BODY not in caplog.text


# ── the poll: a new mail becomes a card ──────────────────────────────────
class _Runtime:
    def __init__(self) -> None:
        self.users: list[str] = []

    async def run(
        self, *, system: str, user: str, tools: Sequence[Tool], limits: Limits,
        on_step: StepHook | None = None, images: Sequence[Image] = (), agent: str = "",
    ) -> Draft | None:  # fmt: skip
        self.users.append(user)
        out = await next(t for t in tools if t.name == "propose_reply").run({"text": REPLY})
        assert out.action is not None
        return Draft("Asks to meet Thursday", "Reply: yes", [out.action])


class Env:
    verdicts: list[bool]
    triaged: list[InboxInput]

    async def open(self, tmp_path: Path, scopes: Sequence[str] = SCOPES) -> "Env":
        self.s = settings(tmp_path, scopes)
        self.db = await open_db(":memory:")
        self.gmail = FakeGmail()
        self.clock = [T0]
        self.hub = Hub(
            UserDb(self.db, OWNER_ID), Queue(UserDb(self.db, OWNER_ID), 120),
            Ports(FakeTelegram(), FakeCalendar(), self.gmail), self.s, lambda: self.clock[0],
        )  # fmt: skip
        self.hub.google = GoogleTokens(self.s)
        self.rt, self.verdicts, self.triaged = _Runtime(), [], []

        async def triage(inp: InboxInput) -> TriageResult:
            self.triaged.append(inp)
            ok = self.verdicts.pop(0) if self.verdicts else True
            return TriageResult(needs_action=ok, reason="r", kind="question")

        self.inbox = GmailInbox(self.hub, self.rt, triage)  # type: ignore[arg-type]
        return self

    async def cards(self) -> list[Card]:
        return await self.hub.queue.active()


@pytest.fixture
async def env(tmp_path: Path) -> AsyncIterator[Env]:
    e = await Env().open(tmp_path)
    yield e
    await e.db.close()


async def test_a_new_mail_becomes_a_card_with_a_gmail_send_action(env: Env) -> None:
    assert await env.inbox.poll_once() == 0  # the first poll only sets the watermark
    env.gmail.inbox.append(tmail())
    assert await env.inbox.poll_once() == 1
    (card,) = await env.cards()
    # the real address is on the card, the domain first so a cut gist still shows it
    assert "example dot com · alina" in card.gist
    assert card.gist.index("example dot com") < card.gist.index("Meeting")
    assert card.from_ == "Alina" and "Meeting" in card.gist and card.gist.startswith("Email")
    assert card.preview == REPLY and card.source == "incoming"
    assert card.actions == [
        GmailSend(
            kind="gmail.send",
            message_id="m1",
            to_name="Alina",
            to_email="alina@example.com",
            text=REPLY,
        )
    ]
    assert BODY in env.rt.users[0] and env.triaged[0].chat_id == "gmail:t1"


async def test_the_same_mail_is_not_handled_twice_even_after_a_restart(env: Env) -> None:
    await env.inbox.poll_once()
    env.gmail.inbox.append(tmail(at=None))
    assert await env.inbox.poll_once() == 1
    assert await env.inbox.poll_once() == 0  # listed again (same second): no second card
    again = GmailInbox(env.hub, env.rt, None)  # a restart: state is in the database
    assert await again.poll_once() == 0 and len(await env.cards()) == 1


async def test_a_mail_that_needs_no_answer_makes_no_card(env: Env) -> None:
    await env.inbox.poll_once()
    env.verdicts.append(False)
    env.gmail.inbox.append(tmail())
    assert await env.inbox.poll_once() == 0 and await env.cards() == []
    assert env.rt.users == []  # the agent was not called


async def test_a_paused_agent_reads_nothing_and_keeps_the_mail_for_later(env: Env) -> None:
    await env.inbox.poll_once()
    env.gmail.inbox.append(tmail())
    env.hub.agent = "paused"
    assert await env.inbox.poll_once() == 0 and env.rt.users == []
    env.hub.agent = "live"
    assert await env.inbox.poll_once() == 1


async def test_a_failing_agent_does_not_repeat_every_minute(env: Env) -> None:
    class Boom(_Runtime):
        async def run(self, **kw: Any) -> Draft | None:
            self.users.append("x")
            raise AgentError("timeout")

    env.inbox = GmailInbox(env.hub, Boom(), None)
    await env.inbox.poll_once()
    env.gmail.inbox.append(tmail())
    assert await env.inbox.poll_once() == 0
    assert await env.inbox.poll_once() == 0
    assert len([c for c in env.gmail.calls if c[0] == "read"]) == 1  # not retried


async def test_an_old_token_without_gmail_scopes_polls_nothing(tmp_path: Path) -> None:
    e = await Env().open(tmp_path, [x for x in SCOPES if x not in GMAIL_SCOPES])
    try:
        assert await e.inbox.poll_once() == 0 and e.gmail.calls == []
    finally:
        await e.db.close()


async def test_approving_the_mail_card_sends_through_the_hub_exactly_once(env: Env) -> None:
    await env.inbox.poll_once()
    env.gmail.inbox.append(tmail())
    await env.inbox.poll_once()
    (card,) = await env.cards()
    assert env.gmail.sent == []  # a pending card sent nothing
    env.hub.settings.undo_seconds = 0
    await env.hub.decide(card.id, "approve", card.version)
    await env.hub.run_due()
    while env.hub._tasks:  # pyright: ignore[reportPrivateUsage]
        await env.hub._tasks.copy().pop()  # pyright: ignore[reportPrivateUsage]
    assert env.gmail.sent == [("m1", REPLY)]
    await env.hub.run_due()
    assert len(env.gmail.sent) == 1
