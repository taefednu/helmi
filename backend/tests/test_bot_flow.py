"""F26a: the card as a bot message end to end (F26-1..4, INV-10c, INV-4, E2E-13). Fake Bot API,
fake clock (the countdown's sleep moves it): no network, no real waiting."""

import asyncio
import json
from collections.abc import AsyncGenerator, Awaitable, Callable, Collection
from datetime import UTC, datetime, timedelta
from typing import Any

import aiosqlite
import httpx
import pytest

from nod import bot_cards as bc
from nod.adapters.fake import FakeCalendar, FakeTelegram
from nod.bot import Bot
from nod.db import OWNER_ID, UserDb, open_db
from nod.executor import Ports
from nod.gateway import Conn, Hub
from nod.live import LiveIngest
from nod.notify import Notifier
from nod.queue import Queue
from nod.schemas import Card
from nod.settings import Settings
from nod.users import Users

SECRET = "s3cret"
A, B = 777, 888  # Telegram ids of the owner (user A) and of a second user
T0 = datetime(2026, 11, 27, 12, 0, tzinfo=UTC)


class Api:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.updates: list[dict[str, Any]] = []
        self.next_id = 100

    def __call__(self, req: httpx.Request) -> httpx.Response:
        if "/file/" in req.url.path:
            return httpx.Response(200, content=b"ogg-bytes")
        method = req.url.path.rsplit("/", 1)[1]
        self.calls.append((method, json.loads(req.content)))
        if method == "getUpdates":
            return httpx.Response(200, json={"ok": True, "result": self.updates})
        if method == "getFile":
            return httpx.Response(200, json={"ok": True, "result": {"file_path": "v/1.ogg"}})
        self.next_id += 1
        return httpx.Response(200, json={"ok": True, "result": {"message_id": self.next_id}})

    def of(self, method: str) -> list[dict[str, Any]]:
        return [b for m, b in self.calls if m == method]

    def texts(self, chat: int) -> list[str]:
        return [b["text"] for b in self.of("sendMessage") if b["chat_id"] == chat]


class OpenWs:
    async def send_text(self, text: str) -> None:
        pass


class FakeStt:
    async def transcribe(self, audio: bytes, filename: str, langs: Collection[str] = ()) -> str:
        assert audio == b"ogg-bytes" and filename == "voice.ogg"
        return " spoken words "


class World:
    clock: datetime
    hooks: list[Callable[[], Awaitable[None]]]

    async def tick(self, seconds: float) -> None:
        self.clock += timedelta(seconds=seconds)
        if self.hooks:
            await self.hooks.pop(0)()
        await asyncio.sleep(0)

    def now(self) -> datetime:
        return self.clock

    async def card(self, hub: Hub, n: int = 1, preview: str = "hi") -> Card:
        card = Card.model_validate({
            "id": f"01J{n:023d}", "version": 1, "status": "pending", "created_at": T0,
            "source": "incoming", "from": "Amal", "gist": "g", "proposal": "Reply",
            "preview": preview, "agent_id": None,
            "actions": [{"kind": "tg.send_message", "chat_id": "c1", "chat_title": "Amal",
                         "text": preview}],
        })  # fmt: skip
        return await hub.queue.create(card, T0)

    async def press(
        self,
        action: str,
        card: Card,
        frm: int = A,
        chat: int | None = None,
        sig_for: int = A,
        mid: int = 50,
    ) -> None:
        data = bc.callback_data(SECRET, sig_for, card.id, card.version, action)
        q = {"id": "q1", "from": {"id": frm}, "data": data,
             "message": {"message_id": mid, "chat": {"id": chat or frm}}}  # fmt: skip
        self.api.updates = [{"update_id": 1, "callback_query": q}]
        await self.bot.poll_once()
        self.api.updates = []

    async def say(self, frm: int, **msg: Any) -> None:
        m = {"from": {"id": frm}, "chat": {"id": frm, "type": "private"}, **msg}
        self.api.updates = [{"update_id": 2, "message": m}]
        await self.bot.poll_once()
        self.api.updates = []

    api: Api
    bot: Bot
    users: Users
    hub: Hub
    hub_b: Hub
    port: FakeTelegram
    port_b: FakeTelegram
    uid_b: str


@pytest.fixture
async def db() -> AsyncGenerator[aiosqlite.Connection]:
    conn = await open_db(":memory:")
    yield conn
    await conn.close()


@pytest.fixture
async def w(db: aiosqlite.Connection) -> AsyncGenerator[World]:
    w = World()
    w.clock, w.hooks, w.api = T0, [], Api()
    s = Settings.model_validate({
        "TELEGRAM_BOT_TOKEN": "T", "NOD_BOT_CALLBACK_SECRET": SECRET, "NOD_UNDO_SECONDS": 3,
        "NOD_EXPIRY_CHECK_SECONDS": 3600,
    })  # fmt: skip
    ports: dict[str, FakeTelegram] = {}

    async def make_hub(uid: str) -> Hub:
        udb = UserDb(db, uid)
        ports[uid] = FakeTelegram()
        return Hub(udb, Queue(udb, 120), Ports(ports[uid], FakeCalendar()), s, w.now)

    w.users = Users(db, s, w.now, make_hub)
    assert await w.users.claim_tg_user(OWNER_ID, A)
    w.uid_b = await w.users.create_pending(B, B)
    await w.users.set_bot_chat(OWNER_ID, A)
    w.bot = Bot(w.users, s, httpx.MockTransport(w.api), sleep=w.tick)
    hub, hub_b = await w.users.hub(OWNER_ID), await w.users.hub(w.uid_b)
    assert hub is not None and hub_b is not None
    w.hub, w.hub_b, w.port, w.port_b = hub, hub_b, ports[OWNER_ID], ports[w.uid_b]
    yield w
    await w.bot.close()
    await hub.close()
    await hub_b.close()


def wrote(w: World) -> list[str]:
    return [c[0] for c in w.port.calls if c[0] == "send_message"]


async def test_f26_1_card_message_has_who_gist_full_text_and_buttons(w: World) -> None:
    card = await w.card(w.hub, preview="the whole reply " * 20)
    await w.bot.push_card(OWNER_ID, card, "en")
    [msg] = w.api.of("sendMessage")
    assert msg["chat_id"] == A
    assert msg["text"] == f"Amal: g\n\n{card.preview}"
    rows = msg["reply_markup"]["inline_keyboard"]
    assert [b["callback_data"].split(":")[0] for r in rows for b in r] == [
        "send", "edit", "skip", "stop",
    ]  # fmt: skip


async def test_f33_bot_card_carries_the_translations_of_the_hub(w: World) -> None:
    card = await w.card(w.hub, preview="Ha, juma.")
    w.hub.card_lang(card.id, "uz", "Hello, Friday?", "Yes.")
    await w.bot.push_card(OWNER_ID, w.hub.with_lang(card), "en")  # as app.py does
    [msg] = w.api.of("sendMessage")
    assert "Translated from Uzbek:\nHello, Friday?" in msg["text"]
    assert msg["text"].endswith("Ha, juma.\n\nTranslation of the reply (not sent):\nYes.")
    assert "parse_mode" not in msg  # the text goes byte for byte (INV-8)


async def test_f26_2_send_counts_down_sends_through_the_executor_then_receipt(w: World) -> None:
    card = await w.card(w.hub)
    await w.press("send", card)
    assert w.api.of("editMessageText")[0]["text"] == "Sending in 3…"
    assert (await w.hub.queue.get(card.id)).status == "approved"  # type: ignore[union-attr]
    assert wrote(w) == []  # the window is open: nothing went out yet
    await w.bot.settle()
    edits = [b["text"] for b in w.api.of("editMessageText")]
    assert edits == ["Sending in 3…", "Sending in 2…", "Sending in 1…", "Amal: g"]
    assert "reply_markup" not in w.api.of("editMessageText")[-1]  # buttons gone
    assert wrote(w) == ["send_message"] and w.port.calls[-1][1][:2] == ("c1", "hi")
    receipt = w.api.texts(A)[-1]
    assert receipt.startswith("Sent to Amal at 12:00:") or receipt.startswith("Sent to Amal at")
    assert receipt.endswith("\n\nhi")  # a separate message, after the edits


async def test_f26_2_undo_in_the_window_sends_nothing(w: World) -> None:
    card = await w.card(w.hub)
    await w.press("send", card)

    async def undo() -> None:
        await w.press("undo", card)

    w.hooks.append(undo)
    await w.bot.settle()
    await w.tick(10)  # the window is long over
    await w.hub.run_due()
    assert wrote(w) == []  # INV-4: not one write to the outside
    now = await w.hub.queue.get(card.id)
    assert now is not None and now.status == "pending"
    assert "Undone. Nothing was sent." in [b["text"] for b in w.api.of("editMessageText")]
    assert w.api.of("sendMessage")[-1]["reply_markup"]  # the card is back with its buttons


async def test_f26_2_skip_ends_the_card_and_clears_buttons(w: World) -> None:
    card = await w.card(w.hub)
    await w.press("skip", card)
    now = await w.hub.queue.get(card.id)
    assert now is not None and now.status == "skipped"
    assert w.api.of("editMessageReplyMarkup")[0]["reply_markup"] == {"inline_keyboard": []}
    assert wrote(w) == []


async def test_f26_3_edit_waits_for_text_then_new_draft_with_buttons(w: World) -> None:
    card = await w.card(w.hub)
    await w.press("edit", card)
    assert w.api.texts(A)[-1] == "Send the new text or a voice message."
    await w.say(A, text="better words")
    new = await w.hub.queue.get(card.id)
    assert new is not None and new.status == "pending" and new.preview == "better words"
    assert new.actions[0].text == "better words"  # type: ignore[union-attr]
    last = w.api.of("sendMessage")[-1]
    assert last["text"].endswith("better words") and last["reply_markup"]
    assert wrote(w) == []  # a draft only; sending still needs the button
    await w.say(A, text="ignored: nobody waits")
    assert (await w.hub.queue.get(card.id)).preview == "better words"  # type: ignore[union-attr]


async def test_f26_3_edit_by_voice(w: World) -> None:
    w.hub.ingest = LiveIngest(w.hub, FakeStt(), run_loop=False)
    card = await w.card(w.hub)
    await w.press("edit", card)
    await w.say(A, voice={"file_id": "f", "duration": 3, "file_size": 9})
    new = await w.hub.queue.get(card.id)
    assert new is not None and new.preview == "spoken words" and new.status == "pending"
    assert w.api.of("sendMessage")[-1]["reply_markup"]


async def test_stop_without_the_privacy_module_says_not_yet(w: World) -> None:
    card = await w.card(w.hub)
    await w.press("stop", card)
    [ans] = w.api.of("answerCallbackQuery")
    assert ans["text"] == "Not available yet."
    w.bot.on_stop = _stop_ok
    await w.press("stop", card)
    assert _STOPPED == [(OWNER_ID, card.id)]


async def _stop_ok(user_id: str, card_id: str) -> bool:
    _STOPPED.append((user_id, card_id))
    return True


_STOPPED: list[tuple[str, str]] = []


async def test_f26_4_one_surface_at_a_time(w: World) -> None:
    sent: list[str] = []

    async def sink(card: Card) -> None:
        sent.append(card.id)

    async def dup() -> bool:
        return await w.bot.wants_duplicate(w.hub)

    n = Notifier(w.bot.for_user(OWNER_ID), w.hub.settings, w.now, w.hub.glasses_open, sink, dup)
    w.hub.notify = n.card_new
    conn = Conn(OpenWs())  # type: ignore[arg-type]
    w.hub._clients.add(conn)  # pyright: ignore[reportPrivateUsage]
    conn.foreground = True
    c1 = await w.card(w.hub, 1)
    await w.hub.card_new(c1)
    await w.hub.close()
    assert sent == [] and w.api.of("sendMessage") == []  # glasses open: not in the bot
    await w.hub.db.execute(
        "INSERT INTO prefs (user_id, key, value) VALUES (?, 'duplicate_to_bot', '1')",
        (OWNER_ID,),
    )
    c2 = await w.card(w.hub, 2)
    await w.hub.card_new(c2)
    await w.hub.close()
    assert sent == [c2.id]  # the user asked for a copy
    conn.foreground = False
    await w.hub.db.execute(
        "DELETE FROM prefs WHERE user_id=? AND key='duplicate_to_bot'", (OWNER_ID,)
    )
    c3 = await w.card(w.hub, 3)
    await w.hub.card_new(c3)
    await w.hub.close()
    assert sent == [c2.id, c3.id]  # glasses closed: the card, not a "reply ready" notice


async def test_f26_4_closed_glasses_get_the_card_not_the_notice(w: World) -> None:
    n = Notifier(
        w.bot.for_user(OWNER_ID), w.hub.settings, w.now, w.hub.glasses_open,
        lambda c: w.bot.push_card(OWNER_ID, c, "en"),
    )  # fmt: skip
    await n.card_new(await w.card(w.hub))
    [msg] = w.api.of("sendMessage")
    assert msg["reply_markup"] and "reply ready" not in msg["text"]


@pytest.mark.parametrize("case", ["bad_sig", "other_account", "other_users_card", "garbage"])
async def test_inv_10c_refused_with_zero_writes(w: World, case: str) -> None:
    mine, theirs = await w.card(w.hub, 1), await w.card(w.hub_b, 2)
    asked: list[tuple[str, str]] = []
    real = w.users.authorize

    async def spy(user_id: str, card_id: str) -> bool:
        asked.append((user_id, card_id))
        return await real(user_id, card_id)

    w.users.authorize = spy  # type: ignore[method-assign]
    if case == "bad_sig":
        await w.press("send", mine, sig_for=B)  # signed for another account
    elif case == "other_account":
        await w.press("send", mine, frm=B, chat=B, sig_for=A)  # A's button pressed by B
    elif case == "other_users_card":  # B's own valid signature, but A's card
        await w.press("send", mine, frm=B, chat=B, sig_for=B)
    else:
        w.api.updates = [{"update_id": 1, "callback_query": {
            "id": "q1", "from": {"id": A}, "data": "send:nope", "message": {}}}]  # fmt: skip
        await w.bot.poll_once()
    await w.bot.settle()
    if case == "other_users_card":
        assert asked == [(w.uid_b, mine.id)]  # INV-10c: the bot asked, the answer was no
    else:
        assert asked == []
    [ans] = w.api.of("answerCallbackQuery")
    assert ans["show_alert"] is True and ans["text"] == "This button does not work"
    assert w.api.of("editMessageText") == [] and w.api.of("editMessageReplyMarkup") == []
    assert wrote(w) == [] and w.port_b.calls == []
    assert (await w.hub.queue.get(mine.id)).status == "pending"  # type: ignore[union-attr]
    assert (await w.hub_b.queue.get(theirs.id)).status == "pending"  # type: ignore[union-attr]


async def test_e2e_13_two_users_each_only_their_own_cards(w: World) -> None:
    mine = await w.card(w.hub, 1, preview="for Amal only")
    theirs = await w.card(w.hub_b, 2, preview="for B only")
    await w.bot.push_card(OWNER_ID, mine, "en")
    await w.bot.push_card(w.uid_b, theirs, "en")
    assert [b["chat_id"] for b in w.api.of("sendMessage")] == [A, B]
    await w.press("send", mine, frm=B, chat=B, sig_for=B)  # B reaches for A's card: refused
    assert w.port.calls == [] and w.port_b.calls == []
    await w.press("send", theirs, frm=B, chat=B, sig_for=B)  # B's own card goes
    await w.bot.settle()
    assert [c[1][1] for c in w.port_b.calls if c[0] == "send_message"] == ["for B only"]
    assert w.port.calls == []  # A's account wrote nothing
    assert all("for B only" not in t for t in w.api.texts(A))
    assert (await w.hub.queue.get(mine.id)).status == "pending"  # type: ignore[union-attr]


async def test_inv_8_a_card_rewritten_after_it_was_sent_to_the_bot_is_not_sent_by_the_old_button(
    w: World,
) -> None:
    old = await w.card(w.hub, preview="old text")
    await w.bot.push_card(OWNER_ID, old, "en")
    new = await w.hub.queue.update_content(old.id, preview="new text")
    assert new is not None and new.version > old.version
    await w.press("send", old)  # the button drawn for the old text
    now = await w.hub.queue.get(old.id)
    assert now is not None and now.status == "pending"  # nothing approved
    await w.tick(10)
    await w.hub.run_due()
    assert wrote(w) == []
    last = w.api.of("sendMessage")[-1]
    assert "new text" in last["text"] and last["reply_markup"]  # the fresh card, with buttons
    await w.press("send", new)  # the new button works
    assert (await w.hub.queue.get(old.id)).status == "approved"  # type: ignore[union-attr]
