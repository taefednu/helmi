"""Gateway: WS hub, REST per contract v1, pairing, decisions -> executor.

The gateway never writes to the outside world itself: approved cards go through
``executor.execute`` only. Logs carry ids, message types and durations only: no card or chat text,
no tokens, no query strings.
"""

import asyncio
import hmac
import json
import logging
import re
import secrets
import time
from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

import aiosqlite
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, WebSocket
from fastapi.responses import HTMLResponse, JSONResponse, Response
from pydantic import BaseModel, ValidationError
from starlette.datastructures import Headers
from starlette.middleware.cors import CORSMiddleware
from starlette.types import Receive, Scope, Send
from ulid import ULID

from nod.adapters.tg_client import PhotoUnavailable
from nod.agent.runtime import AgentError
from nod.agent_ctl import AgentCtl
from nod.agents import AgentBook
from nod.chat_rules import ChatRules
from nod.db import purge_texts
from nod.executor import ExecResult, Ports, execute
from nod.ingest import Ingest, Purpose
from nod.items import AgentStore, ItemStore, ReceiptStore
from nod.memory import Memory
from nod.pages import fill, page_head
from nod.phone_text import TEXT
from nod.phrases import t
from nod.queue import DecideResult, Queue
from nod.schemas import (
    AgentCreatePayload,
    AgentRollbackPayload,
    AgentSetPayload,
    AgentStep,
    AgentTile,
    AudioStartPayload,
    Card,
    CardDecidePayload,
    CardLookPayload,
    ClientStatePayload,
    DecideRequest,
    Integrations,
    Item,
    ItemActPayload,
    ItemDismissPayload,
    PairConfirmRequest,
    Receipt,
    Status,
    TgSendLink,
    TgSendMessage,
    client_event_adapter,
)
from nod.settings import Settings
from nod.stt import NoSpeech

log = logging.getLogger(__name__)

Clock = Callable[[], datetime]
Decision = Literal["approve", "skip", "undo", "retry"]
LookOutcome = Literal["started", "unknown", "stale", "not_pending", "unavailable"]
PHOTO_UNAVAILABLE = "Photo unavailable"
SPLIT_UNAVAILABLE = "Split unavailable"
_WINDOW_SLACK = 0.05  # s: the timer wakes just after run_at, so the claim sees the window over


# ── token redaction in uvicorn logs ────────────────────────────────────
_TOKEN_RE = re.compile(
    r"(\b(?:token|code|state|k)=)[^&\s\"]*"
)  # + the Google callback, the phone link


class RedactTokenFilter(logging.Filter):
    """The plugin passes the pair token as ``/ws?token=``; keep it out of access logs."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = _TOKEN_RE.sub(r"\1***", record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(
                _TOKEN_RE.sub(r"\1***", a) if isinstance(a, str) else a for a in record.args
            )
        return True


def install_log_redaction() -> None:
    # uvicorn.error carries the WebSocket "[accepted]" line with the full path and query.
    for name in ("uvicorn.access", "uvicorn.error"):
        lg = logging.getLogger(name)
        if not any(isinstance(f, RedactTokenFilter) for f in lg.filters):
            lg.addFilter(RedactTokenFilter())


# ── helpers ──────────────────────────────────────────────────────────────────
def _pending(queue: list[Card], items: list[Item]) -> dict[str, int]:
    """Pending cards per agent id (a card without an agent is the inbox's). A card whose item
    already needs the user counts once, as that item (the tile adds the items itself)."""
    linked = {i.card_id for i in items if i.state == "needs_you" and i.card_id}
    out: dict[str, int] = {}
    for c in queue:
        if c.status == "pending" and c.id not in linked:
            k = c.agent_id or "inbox"
            out[k] = out.get(k, 0) + 1
    return out


def dump(m: BaseModel) -> dict[str, Any]:
    return m.model_dump(mode="json", by_alias=True, exclude_none=True)


def _frame(type_: str, payload: dict[str, Any]) -> str:
    return json.dumps({"type": type_, "payload": payload})


def _ts(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat()


_ISSUED = ""  # pairs.token after the one-time handout


@dataclass
class _Audio:
    purpose: Purpose | Literal["agent"]
    card_id: str | None
    buf: bytearray
    item_id: str | None = None  # agent purpose: the errand being re-worded
    context: str | None = None  # command purpose: "home" or an agent id (v2 CP4)


class Conn:
    def __init__(self, ws: WebSocket) -> None:
        self.ws = ws
        self.audio: _Audio | None = None
        self.foreground = False  # Helmi open on the glasses; set by client.state, off on connect

    async def send(self, type_: str, payload: dict[str, Any]) -> None:
        try:
            await self.ws.send_text(_frame(type_, payload))
        except Exception:  # client gone; cleanup happens in the receive loop
            pass

    async def error(self, code: str, message: str) -> None:
        await self.send("error", {"code": code, "message": message})


class Hub:
    def __init__(
        self,
        db: aiosqlite.Connection,
        queue: Queue,
        ports: Ports,
        settings: Settings,
        now: Clock,
    ) -> None:
        self.db = db
        self.queue = queue
        self.ports = ports
        self.settings = settings
        self.now = now
        self.items = ItemStore(db)
        self.receipts = ReceiptStore(db)
        self.agents = AgentStore(db, settings.ui_lang)
        self.book = AgentBook(db, settings.ui_lang)  # F11/F12: custom agents, history
        self.ctl = AgentCtl(self)
        # live: redraft(agent_id) = rebuild that agent's pending card after a spoken edit; returns
        # the card id. transcribe(pcm) = speech to text for a command with a screen context.
        self.redraft: Callable[[str], Awaitable[str | None]] | None = None
        self.transcribe: Callable[[bytes], Awaitable[str]] | None = None
        self.memory: Memory | None = None  # F13: set by the app once the Drive port exists
        self.queue.clock = now  # approved cards carry the time left in the undo window
        self.ingest: Ingest | None = None
        self.integrations: Callable[[], Integrations] | None = None  # live: real states
        self.incoming: Callable[[], tuple[int, str | None]] | None = None  # live: open series
        # live: "Look at photo". has_photo(card_id) marks cards; look(card_id) runs it and returns
        # False when the card could not be taken (no longer pending).
        self.has_photo: Callable[[str], bool] | None = None
        self.photo_look: Callable[[str, int], Awaitable[bool]] | None = None
        # live: Split. parts(card_id) = messages of the card's series (0: not known, e.g. after a
        # restart); split_series(card_id) starts one new series per message.
        self.parts: Callable[[str], int] | None = None
        self.split_series: Callable[[str], None] | None = None
        # live: raw text of the card's series (memory only, INV-5); None after a restart
        self.incoming_text: Callable[[str], str | None] | None = None
        # live: the card's series had a voice message (memory only)
        self.has_voice: Callable[[str], bool] | None = None
        # live: pause = the AI reads nothing. resumed() runs on paused -> live; catch_up(go) runs
        # on the decision for the catch-up card (go = tap). Neither writes to the outside world.
        self.resumed: Callable[[], Awaitable[None]] | None = None
        self.catch_up: Callable[[bool], Coroutine[Any, Any, None]] | None = None
        self.agent: Literal["live", "paused"] = "live"
        self.rules = ChatRules(db, settings)  # F16-2: exclusions, live through the settings lists
        # live: errands (CP2 C5). agent_voice(item_id, pcm) = hold inside an item ("say it
        # differently", F7-4); executed(card_id, result) after the executor ran a card (the item
        # follows); tick() on every expiry check (nudges after silence, F7-5).
        self.agent_voice: Callable[[str, bytes], Awaitable[None]] | None = None
        self.executed: Callable[[str, ExecResult], Awaitable[None]] | None = None
        self.tick: Callable[[], Awaitable[None]] | None = None
        # live: has the other side read our message? (chat id, message id) -> True/False/None
        self.read_state: Callable[[str, int], Awaitable[bool | None]] | None = None
        self._tick_task: asyncio.Task[None] | None = None
        # live: item.act (tap on an item without a card); False = nothing to start
        self.item_act: Callable[[str], Awaitable[bool]] | None = None
        # live: a card ended without a send (skipped, expired, cleared): its item goes on waiting
        self.ended: Callable[[Card], Awaitable[None]] | None = None
        # live + bot token: runs for a new pending card (F3); never blocks the broadcast
        self.notify: Callable[[Card], Coroutine[Any, Any, None]] | None = None
        self.notify_item: Callable[[Item], Coroutine[Any, Any, None]] | None = None
        self._clients: set[Conn] = set()
        self._lock = asyncio.Lock()
        self._last_status: dict[str, Any] = {}
        self._last_tiles: dict[str, Any] = {}
        self._tasks: set[asyncio.Task[None]] = set()
        self._timers: dict[str, asyncio.Task[None]] = {}  # undo-window timers by card id
        self._done_day: date | None = None
        self._done_n = 0  # ponytail: in memory, resets on restart; persist if it matters

    # ── publishing (used by Ingest) ──────────────────────────────────────
    async def _send_all(self, type_: str, payload: dict[str, Any]) -> None:
        msg = _frame(type_, payload)
        for c in list(self._clients):
            try:
                await c.ws.send_text(msg)
            except Exception:
                self._clients.discard(c)

    async def _publish(self, type_: str, payload: dict[str, Any]) -> None:
        async with self._lock:
            await self._send_all(type_, payload)

    async def status(self) -> Status:
        waiting = sum(c.status == "pending" for c in await self.queue.active())
        today = self.now().date()
        done = self._done_n if self._done_day == today else 0
        # mock/replay run on fake ports: everything is ok; live reports the real thing
        ok = (
            self.integrations
            or (lambda: Integrations(telegram="ok", calendar="ok", stt="ok", ai="ok"))
        )()
        n, who = self.incoming() if self.incoming else (0, None)
        hidden = await self._hidden_n(today)
        return Status(
            agent=self.agent, mode=self.settings.mode, waiting=waiting, done_today=done,
            incoming=n, incoming_from=who, hidden_today=hidden, integrations=ok,
            lang=self.settings.ui_lang,
        )  # fmt: skip

    async def _hidden_n(self, today: date) -> int:
        async with self.db.execute("SELECT value FROM prefs WHERE key='hidden'") as cur:
            row = await cur.fetchone()
        day, _, n = (row["value"] if row else "").partition(":")
        return int(n) if day == today.isoformat() and n.isdigit() else 0

    async def count_hidden(self) -> None:
        """F2-11: triage said "no action": +1 for today (a number only, INV-5), no card, no bot."""
        today = self.now().date()
        n = await self._hidden_n(today) + 1
        await self.db.execute(
            "INSERT INTO prefs(key, value) VALUES('hidden', ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (f"{today.isoformat()}:{n}",),
        )
        await self.db.commit()
        await self.push_status()

    async def load_lang(self) -> None:
        """Startup: the language chosen on the phone beats ``NOD_LANG`` (F21-1)."""
        async with self.db.execute("SELECT value FROM prefs WHERE key='lang'") as cur:
            row = await cur.fetchone()
        if row is not None and row["value"] in ("en", "ru"):
            await self._apply_lang(row["value"])

    async def _apply_lang(self, lang: Literal["en", "ru"]) -> None:
        self.settings.ui_lang = lang
        await self.agents.set_lang(lang)
        self.book.set_lang(lang)
        if self.ctl.builder is not None:
            self.ctl.builder.set_lang(lang)

    async def set_lang(self, lang: Literal["en", "ru"]) -> None:
        """Phone settings: store the language, switch the interface, tell the glasses.

        Only the interface changes: drafts and replies keep the conversation's language.
        """
        await self.db.execute(
            "INSERT INTO prefs (key, value) VALUES ('lang', ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (lang,),
        )
        await self.db.commit()
        await self._apply_lang(lang)
        await self.push_status()

    async def load_pause(self) -> None:
        """Startup: the pause survives a restart (``agents.paused`` of the base ``inbox``)."""
        await self.agents.seed(self.now())
        async with self.db.execute("SELECT paused FROM agents WHERE id='inbox'") as cur:
            row = await cur.fetchone()
        self.agent = "paused" if row is not None and row["paused"] else "live"

    async def set_agent(self, state: Literal["live", "paused"]) -> None:
        """Pause or resume (glasses ``agent.set`` and the phone). Resume runs the catch-up hook."""
        was, self.agent = self.agent, state
        paused = int(state == "paused")
        await self.db.execute("UPDATE agents SET paused=? WHERE id='inbox'", (paused,))
        await self.db.commit()
        await self.push_status()
        if was == "paused" and state == "live" and self.resumed is not None:
            await self.resumed()

    async def push_status(self) -> None:
        """Broadcast ``status`` if it changed since the last one sent."""
        async with self._lock:
            st = dump(await self.status())
            if st != self._last_status:
                self._last_status = st
                await self._send_all("status", st)
        await self.push_agents(only_if_changed=True)  # a card change moves the tiles

    async def agent_tiles(self) -> list[AgentTile]:
        queue = await self.queue.active()
        items = await self.items.list_for_hello(self.now())
        return await self.agents.tiles(self.now(), _pending(queue, items), items)

    async def publish(self, type_: str, payload: dict[str, Any]) -> None:
        await self._publish(type_, payload)

    async def push_agents(self, only_if_changed: bool = False) -> None:
        """The tiles changed (agent created, deleted, paused, a new view, any card change)."""
        async with self._lock:  # computed under the lock: two pushes cannot cross and send stale
            payload = {"agents": [dump(t) for t in await self.agent_tiles()]}
            if only_if_changed and payload == self._last_tiles:
                return
            self._last_tiles = payload
            await self._send_all("agents", payload)

    async def item_put(self, item: Item) -> None:
        """Store an item, then ``item.upsert`` and the recomputed ``agents`` tiles (every item
        change goes through here)."""
        prev = await self.items.get(item.id)
        await self.items.upsert(item)
        if (
            self.notify_item is not None
            and item.state == "needs_you"
            and (prev is None or prev.state != "needs_you")
        ):
            self.spawn(self.notify_item(item))
        await self._publish("item.upsert", dump(item))
        await self.push_agents()

    async def card_thinking(self, card_id: str, from_: str) -> None:
        await self._publish("card.thinking", {"card_id": card_id, "from": from_})

    async def agent_step(self, card_id: str, text: str) -> None:
        await self._publish("agent.step", dump(AgentStep(card_id=card_id, text=text)))

    def view(self, card: Card) -> dict[str, Any]:
        """Added here: ``has_photo``, ``has_voice``, ``parts``, ``incoming``."""
        if card.status == "pending" and self.has_photo is not None and self.has_photo(card.id):
            card = card.model_copy(update={"has_photo": True})
        if card.status == "pending" and self.has_voice is not None and self.has_voice(card.id):
            card = card.model_copy(update={"has_voice": True})
        if card.status == "pending" and self.parts is not None and (n := self.parts(card.id)) > 1:
            card = card.model_copy(update={"parts": n})
        if card.status == "pending" and self.incoming_text is not None:
            if (text := self.incoming_text(card.id)) is not None:
                card = card.model_copy(update={"incoming": text})
        return dump(card)

    def glasses_open(self) -> bool:
        return any(c.foreground for c in self._clients)

    async def card_new(self, card: Card) -> None:
        await self._publish("card.new", self.view(card))
        if self.notify is not None:
            self.spawn(self.notify(card))
        await self.push_status()

    async def card_update(self, card: Card) -> None:
        await self._publish("card.update", self.view(card))
        await self.push_status()
        if self.ended is not None and card.status in ("skipped", "expired"):
            try:  # the card is settled either way: a broken item hook must not undo that
                await self.ended(card)
            except Exception as e:
                log.error("card %s item not updated: %s", card.id, type(e).__name__)

    async def card_done(
        self, card_id: str, summary: list[str], receipt_id: str | None = None
    ) -> None:
        today = self.now().date()
        self._done_n = self._done_n + 1 if self._done_day == today else 1
        self._done_day = today
        payload: dict[str, Any] = {"card_id": card_id, "summary": summary}
        if receipt_id:
            payload["receipt_id"] = receipt_id
        await self._publish("card.done", payload)
        await self.push_status()

    async def card_failed(self, card_id: str, error: str, retry: bool = False) -> None:
        payload: dict[str, Any] = {"card_id": card_id, "error": error}
        if retry:
            payload["retry"] = True
        await self._publish("card.failed", payload)
        await self.push_status()

    # ── background work ──────────────────────────────────────────────────
    def spawn(self, coro: Coroutine[Any, Any, None]) -> asyncio.Task[None]:
        t = asyncio.create_task(coro)
        self._tasks.add(t)
        t.add_done_callback(self._tasks.discard)
        return t

    async def close(self) -> None:
        for tm in self._timers.values():  # a sleeping window must not delay (or trigger) a send
            tm.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    async def close_open_texts(self, cutoff: datetime | None, erase: bool = False) -> int:
        """INV-5: close open errands and promises born before ``cutoff`` (None: all of them).

        An errand goes ``done`` (it leaves the tiles, nudges and the wait for an answer; the
        glasses get ``item.upsert``), a promise goes ``dismissed`` with ``due_at`` = now, which
        the 48 h purge counts from. ``erase``: delete the closed rows right away. A promise takes
        its errand with it. Returns how many items and promises were closed.
        """
        now = self.now()
        c = None if cutoff is None else cutoff.astimezone(UTC).isoformat()
        async with self.db.execute(
            "SELECT id, item_id FROM promises WHERE state IN ('open','overdue') "
            "AND (? IS NULL OR COALESCE(born_at, due_at) < ?)", (c, c)
        ) as cur:  # fmt: skip
            promises = [(r["id"], r["item_id"]) for r in await cur.fetchall()]
        async with self.db.execute(
            "SELECT id FROM items WHERE state!='done' "
            "AND (? IS NULL OR COALESCE(born_at, updated_at) < ?)", (c, c)
        ) as cur:  # fmt: skip
            item_ids = {r["id"] for r in await cur.fetchall()}
        item_ids |= {i for _, i in promises if i}
        n = 0
        for item_id in sorted(item_ids):
            item = await self.items.get(item_id)
            if item is not None and item.state != "done":
                n += 1
                await self.item_put(
                    item.model_copy(
                        update={"state": "done", "ask": None, "card_id": None, "updated_at": now}
                    )
                )
        for pid, _ in promises:
            await self.db.execute(
                "UPDATE promises SET state='dismissed', due_at=? WHERE id=?", (now.isoformat(), pid)
            )
        if erase:
            for item_id in item_ids:
                await self.db.execute("DELETE FROM errands WHERE item_id=?", (item_id,))
                await self.db.execute("DELETE FROM items WHERE id=?", (item_id,))
            for pid, _ in promises:
                await self.db.execute("DELETE FROM promises WHERE id=?", (pid,))
        await self.db.commit()
        return n + len(promises)

    async def open_text_count(self) -> int:
        """Open errands plus open promises that have no open errand of their own."""
        async with self.db.execute(
            "SELECT (SELECT COUNT(*) FROM items WHERE state!='done') + (SELECT COUNT(*) FROM "
            "promises WHERE state IN ('open','overdue') AND (item_id IS NULL OR item_id NOT IN "
            "(SELECT id FROM items WHERE state!='done'))) AS n"
        ) as cur:  # fmt: skip
            row = await cur.fetchone()
        return int(row["n"]) if row else 0

    async def purge_texts(self) -> None:
        await self.close_open_texts(self.now() - timedelta(days=self.settings.open_text_max_days))
        await purge_texts(self.db, self.now() - timedelta(hours=self.settings.text_retention_hours))

    async def expire_once(self) -> None:
        await self.purge_texts()
        for c in await self.queue.expire_due(self.now()):
            log.info("card %s expired", c.id)
            await self.card_update(c)
            await self._forget_missed(c)
        await self.run_due()  # safety net if a window timer was lost
        if self.tick is not None and (self._tick_task is None or self._tick_task.done()):
            # background: a slow agent run must not stall the expiry loop; one at a time
            self._tick_task = self.spawn(self._tick(self.tick))

    async def _tick(self, tick: Callable[[], Awaitable[None]]) -> None:
        try:
            await tick()
        except Exception as e:
            log.error("tick failed: %s", type(e).__name__)

    async def _forget_missed(self, c: Card) -> None:
        """A catch-up card that ended without a tap (expired, cleared) = skip what was missed."""
        if c.source == "catch_up" and self.catch_up is not None:
            await self.catch_up(False)

    async def expiry_loop(self) -> None:
        while True:
            await asyncio.sleep(self.settings.expiry_check_seconds)
            try:
                await self.expire_once()
            except Exception as e:  # keep the loop alive
                log.error("expiry check failed: %s", type(e).__name__)

    # ── decisions (WS card.decide and REST approve/skip/undo) ────────────
    def _window(self) -> float:
        """Undo window in seconds; replay runs on scaled time like its scenario."""
        k = self.settings.replay_time_scale if self.settings.mode == "replay" else 1.0
        return self.settings.undo_seconds * k

    async def decide(self, card_id: str, decision: Decision, version: int) -> DecideResult:
        now = self.now()
        card = await self.queue.get(card_id)
        if card is not None and card.source == "catch_up" and decision != "undo":
            # not a write to the outside: no undo window, no executor; the card just ends
            if decision == "approve" and card.status == "pending" and self.agent == "paused":
                return DecideResult(
                    "stale", card
                )  # paused again: the AI reads nothing, the card stays
            res = await self.queue.decide(card_id, "skip", version, now)
            log.info("decide %s %s -> %s", card_id, decision, res.outcome)
            if res.card is not None and res.outcome in ("applied", "expired"):
                await self.card_update(res.card)
                if self.catch_up is not None:  # tap reads, anything else (or expiry) forgets
                    self.spawn(self.catch_up(res.outcome == "applied" and decision == "approve"))
            return res
        if decision == "retry":
            res = await self.queue.retry(
                card_id, version, now, now + timedelta(seconds=self._window())
            )
        elif decision == "undo":
            res = await self.queue.undo(card_id, version, now)
        else:
            run_at = now + timedelta(seconds=self._window()) if decision == "approve" else None
            res = await self.queue.decide(card_id, decision, version, now, run_at)
        log.info("decide %s %s -> %s", card_id, decision, res.outcome)
        if res.card is not None and res.outcome in ("applied", "expired"):
            await self.card_update(res.card)
            if res.outcome == "applied" and decision in ("approve", "retry"):
                self._arm(card_id)
            elif res.outcome == "applied" and decision == "undo":
                if t := self._timers.pop(card_id, None):
                    t.cancel()
        return res

    async def split(self, card_id: str, version: int) -> tuple[LookOutcome, Card | None]:
        """Split a card built from a series of >= 2 messages: the card is skipped and each message
        goes through triage and the agent on its own. Writes nothing to the outside world."""
        card = await self.queue.get(card_id)
        if card is None:
            return "unknown", None
        if card.version != version:
            return "stale", card
        if card.status != "pending":
            return "not_pending", card
        if self.agent == "paused" or self.parts is None or self.split_series is None:
            return "unavailable", card
        if self.parts(card_id) < 2:
            return "unavailable", card
        res = await self.queue.decide(card_id, "skip", version, self.now())
        log.info("split %s -> %s", card_id, res.outcome)
        if res.outcome != "applied":  # lost a race with another decision
            return ("stale" if res.outcome == "stale" else "not_pending"), res.card
        assert res.card is not None
        await self.card_update(res.card)
        self.split_series(card_id)
        return "started", res.card

    async def look(self, card_id: str, version: int) -> tuple[LookOutcome, Card | None]:
        """ "Look at photo" (explicit user action). Checks now; on ``started`` the run goes on in
        the background: the card is ``thinking`` meanwhile and ends as ``card.update``."""
        card = await self.queue.get(card_id)
        if card is None:
            return "unknown", None
        if card.version != version:
            return "stale", card
        if card.status != "pending":
            return "not_pending", card
        if self.agent == "paused":  # paused: the AI reads nothing, not even by a tap
            return "unavailable", card
        if self.has_photo is None or self.photo_look is None or not self.has_photo(card_id):
            return "unavailable", card
        self.spawn(self._look(card_id, card.version, self.photo_look))
        return "started", card

    async def _look(
        self, card_id: str, version: int, run: Callable[[str, int], Awaitable[bool]]
    ) -> None:
        try:
            if await run(card_id, version):
                return
            err = ("bad_request", "cannot look")
        except Exception as e:  # the run already put the card back to pending
            log.error("look failed: %s", type(e).__name__)
            err = (
                "internal",
                PHOTO_UNAVAILABLE if isinstance(e, PhotoUnavailable) else "look failed",
            )
        await self._send_all("error", {"code": err[0], "message": err[1]})

    def _arm(self, card_id: str) -> None:
        async def after_window() -> None:
            await asyncio.sleep(self._window() + _WINDOW_SLACK)
            await self.run_due()

        t = asyncio.create_task(after_window())
        self._timers[card_id] = t
        t.add_done_callback(lambda _t: self._timers.get(card_id) is t and self._timers.pop(card_id))

    async def run_due(self) -> None:
        """Start the executor for approved cards whose undo window is over (the only start)."""
        for cid in await self.queue.due(self.now()):
            self.spawn(self._execute(cid))

    async def _execute(self, cid: str) -> None:
        try:
            running = await self.queue.mark_executing(cid, self.now())
            if running is None:  # undone, expired or claimed elsewhere
                return
            await self.card_update(running)
            # the claimed row, not a tap-time snapshot: undo + edit + re-approve sends the edit
            approved = running.model_copy(update={"status": "approved"})
            t0 = time.monotonic()
            try:
                res = await execute(approved, self.ports, self.receipts, self.now())
            except Exception as e:
                log.error("card %s executor crashed: %s", cid, type(e).__name__)
                res = ExecResult(ok=False, error=t(self.settings.ui_lang, "internal"))
            log.info(
                "card %s executed ok=%s in %.0f ms", cid, res.ok, (time.monotonic() - t0) * 1e3
            )
            if res.ok:
                if await self.queue.mark_done(cid, self.now(), res.summary) is not None:
                    await self.card_done(cid, res.summary, res.receipt_id)
            elif await self.queue.mark_failed(cid, self.now(), res.error, res.retry) is not None:
                await self.card_failed(cid, res.error, res.retry)
            if self.executed is not None:
                try:  # the card is settled either way: a broken item hook must not undo that
                    await self.executed(cid, res)
                except Exception as e:
                    log.error("card %s item not updated: %s", cid, type(e).__name__)
        except Exception as e:  # never leave the card in executing
            log.error("card %s execution task failed: %s", cid, type(e).__name__)
            try:
                msg = t(self.settings.ui_lang, "internal")
                if await self.queue.mark_failed(cid, self.now(), msg) is not None:
                    await self.card_failed(cid, msg)
            except Exception as e2:
                log.error("card %s could not be failed: %s", cid, type(e2).__name__)

    async def with_read(self, r: Receipt) -> Receipt:
        """F4-5: a sent message gets ``read`` from Telegram (None if unknown); events do not."""
        if r.kind != "tg.message" or self.read_state is None or not r.ref.isdigit():
            return r
        card = await self.queue.get(r.card_id)
        acts = card.actions if card else []
        sends = [a for a in acts if isinstance(a, TgSendMessage | TgSendLink)]
        head = r.target.removesuffix("…")  # the receipt target is a cut chat title
        mine = next((a for a in sends if a.chat_title.startswith(head)), None)
        if mine is None:
            return r
        return r.model_copy(update={"read": await self.read_state(mine.chat_id, int(r.ref))})

    async def settle_lost(self, card_ids: list[str]) -> None:
        """After a restart: cards that were executing are failed (result unknown); their items
        learn it like after a normal failure."""
        for cid in card_ids:
            if self.executed is None:
                return
            try:
                lost = ExecResult(ok=False, error=t(self.settings.ui_lang, "unknown_result"))
                await self.executed(cid, lost)
            except Exception as e:
                log.error("card %s item not updated: %s", cid, type(e).__name__)

    # ── pairing ──────────────────────────────────────────────────────────
    async def pair_start(self, client: str) -> dict[str, str] | None:
        """Anyone can call this, so live unpaired codes are capped per client address by evicting
        that address's oldest (other clients' codes are never touched), and over all clients by
        ``pair_max_live_codes_total`` (None -> 503)."""
        await self.db.execute("DELETE FROM pairs WHERE expires_at <= ?", (_ts(self.now()),))
        await self.db.commit()
        mine = [r for r in await self._live_pairs() if r["client"] == client]
        live = sorted(mine, key=lambda r: (r["expires_at"], r["id"]))
        for r in live[: max(0, len(live) - self.settings.pair_max_live_codes + 1)]:
            await self.db.execute("DELETE FROM pairs WHERE id=?", (r["id"],))
        await self.db.commit()
        if len(await self._live_pairs()) >= self.settings.pair_max_live_codes_total:
            return None
        async with self.db.execute("SELECT code FROM pairs WHERE token IS NULL") as cur:
            taken = {r["code"] for r in await cur.fetchall()}
        code = f"{secrets.randbelow(10**6):06d}"
        while code in taken:
            code = f"{secrets.randbelow(10**6):06d}"
        pid = str(ULID())
        exp = self.now() + timedelta(minutes=self.settings.pair_code_ttl_minutes)
        await self.db.execute(
            "INSERT INTO pairs (id, code, expires_at, client) VALUES (?,?,?,?)",
            (pid, code, _ts(exp), client),
        )
        await self.db.commit()
        return {"pair_id": pid, "code": code}

    async def _live_pairs(self) -> list[aiosqlite.Row]:
        async with self.db.execute("SELECT * FROM pairs WHERE token IS NULL") as cur:
            rows = await cur.fetchall()
        now = self.now()
        return [r for r in rows if datetime.fromisoformat(r["expires_at"]) > now]

    async def pair_confirm(self, code: str) -> bool:
        """Wrong guesses count against every live code; a code dies after ``pair_max_fails``."""
        live = await self._live_pairs()
        hit = next(
            (
                r
                for r in live
                if r["fails"] < self.settings.pair_max_fails
                and hmac.compare_digest(r["code"], code)
            ),
            None,
        )
        if hit is None:
            for r in live:
                await self.db.execute("UPDATE pairs SET fails=fails+1 WHERE id=?", (r["id"],))
            await self.db.commit()
            return False
        token = secrets.token_urlsafe(32)
        await self.db.execute("UPDATE pairs SET token=? WHERE id=?", (token, hit["id"]))
        await self.db.execute(
            "INSERT INTO tokens (token, created_at) VALUES (?,?)", (token, _ts(self.now()))
        )
        await self.db.commit()
        return True

    async def pair_status(self, pair_id: str) -> dict[str, str] | None:
        async with self.db.execute("SELECT * FROM pairs WHERE id=?", (pair_id,)) as cur:
            row = await cur.fetchone()
        if row is None:
            return None
        spent = row["fails"] >= self.settings.pair_max_fails
        if datetime.fromisoformat(row["expires_at"]) <= self.now() or spent:
            return None
        if row["token"] is None:
            return {"status": "waiting"}
        if row["token"] == _ISSUED:  # the token was already handed out
            return None
        # one-time: erase it here (it stays in `tokens`); '' keeps the row from reading as waiting
        await self.db.execute("UPDATE pairs SET token=? WHERE id=?", (_ISSUED, pair_id))
        await self.db.commit()
        return {"status": "paired", "token": row["token"]}

    async def token_ok(self, token: str | None) -> bool:
        if self.settings.mode != "live":
            return True
        if not token:
            return False
        async with self.db.execute("SELECT token FROM tokens WHERE token=?", (token,)) as cur:
            row = await cur.fetchone()
        return row is not None and hmac.compare_digest(row["token"], token)

    # ── WebSocket ────────────────────────────────────────────────────────
    async def serve_ws(self, ws: WebSocket) -> None:
        await ws.accept()
        token = ws.query_params.get("token") or _bearer(ws.headers.get("authorization"))
        conn = Conn(ws)
        if not await self.token_ok(token):
            await conn.error("unauthorized", "unauthorized")
            await ws.close(code=4401)
            return
        async with self._lock:
            st = await self.status()
            self._last_status = dump(st)
            queue = await self.queue.active()
            recent = await self.queue.recent(self.now(), self.settings.recent_result_minutes)
            items = await self.items.list_for_hello(self.now())
            tiles = await self.agents.tiles(self.now(), _pending(queue, items), items)
            await conn.send(
                "hello",
                {
                    "status": dump(st),
                    "queue": [self.view(c) for c in queue],
                    "recent": [dump(r) for r in recent],
                    "now": _ts(self.now()),
                    "agents": [dump(t) for t in tiles],
                    "items": [dump(i) for i in items],
                },
            )
            self._clients.add(conn)
        try:
            while True:
                msg = await ws.receive()
                if msg["type"] == "websocket.disconnect":
                    break
                if (pcm := msg.get("bytes")) is not None:
                    await self._pcm(conn, pcm)
                    continue
                try:
                    ev = client_event_adapter.validate_json(msg.get("text") or "")
                except ValidationError:
                    await conn.error("bad_request", "invalid message")
                    continue
                log.info("ws %s", ev.type)
                await self._handle(conn, ev.type, ev.payload)
        finally:
            self._clients.discard(conn)
            await self._audio_abort(conn)

    async def _handle(self, conn: Conn, type_: str, p: BaseModel) -> None:
        if type_ == "ping":
            await conn.send("pong", {})
        elif isinstance(p, CardDecidePayload):
            await self._ws_decide(conn, p)
        elif isinstance(p, CardLookPayload):
            await self._ws_look(conn, p)
        elif isinstance(p, ItemActPayload):
            await self._ws_item_act(conn, p)
        elif isinstance(p, ItemDismissPayload):
            await self._ws_item_dismiss(conn, p)
        elif isinstance(p, ClientStatePayload):
            conn.foreground = p.foreground
        elif isinstance(p, AgentSetPayload):
            await self.set_agent(p.state)
        elif isinstance(p, AgentCreatePayload):
            await self._ws_agent_create(conn, p)
        elif isinstance(p, AgentRollbackPayload):
            if await self.ctl.rollback(p.agent_id, p.history_id, "glasses") is None:
                await conn.error("unknown_agent", "no such agent or history entry")
        elif type_ == "queue.clear":
            for c in await self.queue.clear():
                await self.card_update(c)
                await self._forget_missed(c)
            await self.push_status()
        elif isinstance(p, AudioStartPayload):
            await self._audio_start(conn, p)
        elif type_ == "audio.end":
            await self._audio_end(conn)
        elif type_ == "audio.cancel":
            await self._audio_abort(conn)

    async def _ws_agent_create(self, conn: Conn, p: AgentCreatePayload) -> None:
        try:
            made = await self.ctl.create_from_draft(p.draft_id, p.answers)
        except ValueError as e:
            await conn.error("bad_request", str(e))
            return
        if made is None:
            await conn.error("unknown_draft", "no such draft")

    async def _ws_split(self, conn: Conn, p: CardDecidePayload) -> None:
        outcome, card = await self.split(p.card_id, p.version)
        if outcome == "unknown":
            await conn.error("unknown_card", "unknown card")
        elif outcome == "stale":
            await conn.error("stale_card", "stale card")
        elif outcome == "not_pending":
            await conn.error("bad_request", "cannot split")
        elif outcome == "unavailable":
            await conn.error("bad_request", SPLIT_UNAVAILABLE)
        if card is not None and outcome in ("stale", "not_pending"):
            await conn.send("card.update", self.view(card))

    async def _ws_decide(self, conn: Conn, p: CardDecidePayload) -> None:
        if p.decision == "split":
            return await self._ws_split(conn, p)
        res = await self.decide(p.card_id, p.decision, p.version)
        if res.outcome == "unknown":
            await conn.error("unknown_card", "unknown card")
        elif res.outcome == "stale":
            await conn.error("stale_card", "stale card")
        if res.card is not None and res.outcome in ("stale", "already"):
            await conn.send("card.update", self.view(res.card))

    async def _ws_item_act(self, conn: Conn, p: ItemActPayload) -> None:
        if await self.items.get(p.item_id) is None:
            await conn.error("unknown_item", "unknown item")
        elif self.agent == "paused":  # the AI does nothing while paused
            await conn.error("bad_request", "paused")
        elif self.item_act is None:
            await conn.error("bad_request", "item action unavailable")
        else:
            self.spawn(self._item_act(conn, p.item_id, self.item_act))

    async def _ws_item_dismiss(self, conn: Conn, p: ItemDismissPayload) -> None:
        """«Понял» on a note (``needs_you`` with no card and no question): done, nothing is sent."""
        it = await self.items.get(p.item_id)
        if it is None:
            await conn.error("unknown_item", "unknown item")
        elif (
            it.state != "needs_you"
            or it.card_id is not None
            or it.ask is not None
            or it.agent_id == "errands"  # an errand lives on: the other side may still answer
        ):
            await conn.error("bad_request", "nothing to dismiss")
        else:
            await self.item_put(it.model_copy(update={"state": "done", "updated_at": self.now()}))

    async def _item_act(
        self, conn: Conn, item_id: str, run: Callable[[str], Awaitable[bool]]
    ) -> None:
        try:
            if await run(item_id):
                return
            err = ("bad_request", "nothing to do")
        except Exception as e:
            log.error("item.act failed: %s", type(e).__name__)
            err = ("internal", "item action failed")
        await conn.error(*err)

    async def _ws_look(self, conn: Conn, p: CardLookPayload) -> None:
        outcome, card = await self.look(p.card_id, p.version)
        if outcome == "unknown":
            await conn.error("unknown_card", "unknown card")
        elif outcome == "stale":
            await conn.error("stale_card", "stale card")
        elif outcome == "not_pending":
            await conn.error("bad_request", "cannot look")
        elif outcome == "unavailable":
            await conn.error("bad_request", PHOTO_UNAVAILABLE)
        if card is not None and outcome == "stale":
            await conn.send("card.update", self.view(card))

    # ── audio ────────────────────────────────────────────────────────────
    async def _audio_start(self, conn: Conn, p: AudioStartPayload) -> None:
        if self.ingest is None:
            await conn.error("internal", "audio not available")
            return
        await self._audio_abort(conn)
        if p.purpose == "agent":  # hold inside an errand: "say it differently" (F7-4)
            if self.agent == "paused":  # no STT, no model while paused: say so at once
                await conn.error("bad_request", "paused")
                return
            if p.item_id is None or self.agent_voice is None:
                await conn.error("bad_request", "item_id required")
                return
            conn.audio = _Audio("agent", None, bytearray(), p.item_id)
            return
        if p.purpose == "command" and p.context is not None:  # create / edit an agent (F11, F12)
            if self.agent == "paused" or self.ctl.builder is None or self.transcribe is None:
                await conn.error("bad_request", "paused" if self.agent == "paused" else "ai_off")
                return
            if p.context != "home" and await self.book.get(p.context) is None:
                await conn.error("unknown_agent", "no such agent")
                return
            conn.audio = _Audio("command", None, bytearray(), context=p.context)
            return
        if p.purpose == "edit":
            if p.card_id is None:
                await conn.error("bad_request", "card_id required")
                return
            card = await self.queue.begin_edit(p.card_id)
            if card is None:
                unknown = await self.queue.get(p.card_id) is None
                await conn.error("unknown_card" if unknown else "bad_request", "cannot edit card")
                return
            await self.card_update(card)
        conn.audio = _Audio(p.purpose, p.card_id, bytearray())

    async def _pcm(self, conn: Conn, pcm: bytes) -> None:
        a = conn.audio
        if a is None:  # stray frame after cancel/end
            return
        a.buf += pcm
        if len(a.buf) > self.settings.audio_max_bytes:
            await conn.error("bad_request", "audio too long")
            await self._audio_abort(conn)

    async def _audio_abort(self, conn: Conn) -> None:
        a, conn.audio = conn.audio, None
        if a is None:
            return
        if a.purpose == "edit" and a.card_id is not None:
            if card := await self.queue.cancel_edit(a.card_id, self.now()):
                await self.card_update(card)
        if self.ingest is not None and a.purpose != "agent":
            await self.ingest.cancel_voice(a.purpose, a.card_id)

    async def _audio_end(self, conn: Conn) -> None:
        a, conn.audio = conn.audio, None
        if a is None:
            await conn.error("bad_request", "no audio in progress")
            return
        self.spawn(self._voice(conn, a))

    async def _voice(self, conn: Conn, a: _Audio) -> None:
        try:
            assert self.ingest is not None
            if a.context is not None:
                assert self.transcribe is not None
                await self.ctl.on_command(await self.transcribe(bytes(a.buf)), a.context)
            elif a.purpose == "agent":
                assert a.item_id is not None and self.agent_voice is not None
                await self.agent_voice(a.item_id, bytes(a.buf))
            else:
                await self.ingest.voice(a.purpose, a.card_id, bytes(a.buf))
        except Exception as e:
            log.error("voice failed: %s", type(e).__name__)
            if a.purpose == "edit" and a.card_id is not None:
                if card := await self.queue.cancel_edit(a.card_id, self.now()):
                    await self.card_update(card)
            if isinstance(e, NoSpeech):  # glasses show their generic failure line
                await conn.error("bad_request", "no_speech")
            else:
                await conn.error("internal", "voice failed")


def _bearer(header: str | None) -> str | None:
    if header and header.lower().startswith("bearer "):
        return header[7:].strip()
    return None


# ── CORS: preflight 204 per contract ─────────────────────────────────────────
class Cors204(CORSMiddleware):
    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in ("http", "websocket") and scope["path"].startswith("/m/"):
            return await self.app(scope, receive, send)  # phone routes: same-origin, no CORS
        await super().__call__(scope, receive, send)

    def preflight_response(self, request_headers: Headers) -> Response:
        r = super().preflight_response(request_headers)
        if r.status_code != 200:
            return r
        keep = {k: v for k, v in r.headers.items() if k not in ("content-length", "content-type")}
        return Response(status_code=204, headers=keep)


# ── REST ─────────────────────────────────────────────────────────────────────
def get_hub(request: Request) -> Hub:
    return request.app.state.hub


HubDep = Annotated[Hub, Depends(get_hub)]


async def require_auth(request: Request, hub: HubDep) -> None:
    token = request.query_params.get("token") or _bearer(request.headers.get("authorization"))
    if not await hub.token_ok(token):
        raise _Unauthorized


class _Unauthorized(Exception):
    pass


async def require_local(request: Request) -> None:
    """Pairing confirm only from the backend's own machine (NOD_PAIR_CONFIRM_HOSTS).

    Loopback alone is not enough: any web page open in the laptop's browser also comes from
    loopback. So the Host header must name an allowed host (blocks DNS rebinding) and a
    browser Origin, if sent, must be the backend itself (blocks cross-site requests).
    """
    allowed = {*request.app.state.settings.pair_confirm_hosts, "localhost"}
    peer = request.client.host if request.client else ""
    host_header = request.headers.get("host", "")
    name = urlsplit(f"//{host_header}").hostname or ""
    origin = request.headers.get("origin")
    if (
        "cf-connecting-ip" in request.headers  # came through the tunnel, whatever Host says
        or "x-forwarded-for" in request.headers
        or peer not in allowed
        or name not in allowed
        or (origin is not None and origin != f"{request.url.scheme}://{host_header}")
    ):
        raise HTTPException(status_code=403)


class CommandRequest(BaseModel):
    text: str
    context: str | None = None  # "home" creates an agent, an agent id edits it (v2 CP4)


class InjectRequest(BaseModel):
    chat: str
    text: str | None = None
    voice_fixture: str | None = None


def _err(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"code": code, "message": message}, status_code=status)


_PAIR_BODY = """<p id="m">{@pair_lead}</p>
<ol><li>{@pair_s1}</li><li>{@pair_s2}</li>
<li>{@pair_s3}</li></ol>
<form id="f"><input id="c" inputmode="numeric" pattern="[0-9]{6}" maxlength="6" autocomplete="off"
required autofocus><button>{@pair_btn}</button></form><p id="e"></p>
<script>
document.getElementById("f").onsubmit = async (e) => {
  e.preventDefault();
  const r = await fetch("/api/pair/confirm", {method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify({code: document.getElementById("c").value})});
  if (r.status === 204) {
    document.getElementById("f").hidden = true;
    document.getElementById("e").innerHTML = '<span class="big">{@pair_ok}</span>';
  } else document.getElementById("e").textContent = "{@pair_bad}";
};
</script></body></html>
"""


def pair_page_html(lang: str) -> str:
    x = TEXT[lang]
    return page_head(f"Helmi: {x['pair_title']}", lang) + fill(_PAIR_BODY, x)


def build_router() -> tuple[APIRouter, APIRouter]:
    public = APIRouter()
    private = APIRouter(dependencies=[Depends(require_auth)])

    @public.get("/api/health")
    async def health(request: Request) -> dict[str, bool | str]:  # pyright: ignore[reportUnusedFunction]
        return {"ok": True, "mode": request.app.state.settings.mode}

    @public.get("/pair", dependencies=[Depends(require_local)])
    async def pair_page(request: Request) -> HTMLResponse:  # pyright: ignore[reportUnusedFunction]
        return HTMLResponse(pair_page_html(request.app.state.settings.ui_lang))

    # open through the tunnel too: a real phone pairs over HTTPS; confirm stays laptop-only
    @public.post("/api/pair/start")
    async def pair_start(hub: HubDep, request: Request) -> Response:  # pyright: ignore[reportUnusedFunction]
        st = await hub.pair_start(request.client.host if request.client else "")
        return _err(503, "internal", "too many pairings") if st is None else JSONResponse(st)

    @public.post("/api/pair/confirm", dependencies=[Depends(require_local)])
    async def pair_confirm(  # pyright: ignore[reportUnusedFunction]
        body: PairConfirmRequest, hub: HubDep
    ) -> Response:
        if not await hub.pair_confirm(body.code):
            return _err(404, "bad_request", "wrong or expired code")
        return Response(status_code=204)

    @public.get("/api/pair/{pair_id}")
    async def pair_poll(pair_id: str, hub: HubDep) -> Response:  # pyright: ignore[reportUnusedFunction]
        st = await hub.pair_status(pair_id)
        return _err(404, "bad_request", "unknown pair") if st is None else JSONResponse(st)

    @private.get("/api/status")
    async def status(hub: HubDep) -> dict[str, Any]:  # pyright: ignore[reportUnusedFunction]
        return dump(await hub.status())

    @private.get("/api/queue")
    async def queue(hub: HubDep) -> list[dict[str, Any]]:  # pyright: ignore[reportUnusedFunction]
        return [hub.view(c) for c in await hub.queue.active()]

    @private.get("/api/receipts/{receipt_id}")
    async def receipt(receipt_id: str, hub: HubDep) -> Response:  # pyright: ignore[reportUnusedFunction]
        r = await hub.receipts.get(receipt_id)
        if r is None:
            return _err(404, "unknown_receipt", "unknown receipt")
        return JSONResponse(dump(await hub.with_read(r)))

    async def rest_decide(hub: Hub, card_id: str, decision: Decision, version: int) -> Response:
        res = await hub.decide(card_id, decision, version)
        if res.card is None:
            return _err(404, "unknown_card", "unknown card")
        body = hub.view(res.card)
        if res.outcome in ("stale", "expired") or res.card.status == "expired":
            return JSONResponse(body, status_code=409)
        if decision == "undo" and res.outcome != "applied":  # too late: the card is not pending
            return JSONResponse(body, status_code=409)
        fresh = res.outcome == "applied" and decision == "approve"
        return JSONResponse(body, status_code=202 if fresh else 200)

    @private.post("/api/cards/{card_id}/approve")
    async def approve(card_id: str, body: DecideRequest, hub: HubDep) -> Response:  # pyright: ignore[reportUnusedFunction]
        return await rest_decide(hub, card_id, "approve", body.version)

    @private.post("/api/cards/{card_id}/skip")
    async def skip(card_id: str, body: DecideRequest, hub: HubDep) -> Response:  # pyright: ignore[reportUnusedFunction]
        return await rest_decide(hub, card_id, "skip", body.version)

    @private.post("/api/cards/{card_id}/undo")
    async def undo(card_id: str, body: DecideRequest, hub: HubDep) -> Response:  # pyright: ignore[reportUnusedFunction]
        return await rest_decide(hub, card_id, "undo", body.version)

    @private.post("/api/cards/{card_id}/split")
    async def split(card_id: str, body: DecideRequest, hub: HubDep) -> Response:  # pyright: ignore[reportUnusedFunction]
        outcome, card = await hub.split(card_id, body.version)
        if outcome == "unknown":
            return _err(404, "unknown_card", "unknown card")
        if outcome == "unavailable":
            return _err(409, "bad_request", SPLIT_UNAVAILABLE)
        if outcome in ("stale", "not_pending") and card is not None:
            return JSONResponse(hub.view(card), status_code=409)
        assert card is not None
        return JSONResponse(hub.view(card), status_code=200)

    @private.post("/api/cards/{card_id}/look")
    async def look(card_id: str, body: DecideRequest, hub: HubDep) -> Response:  # pyright: ignore[reportUnusedFunction]
        outcome, card = await hub.look(card_id, body.version)
        if outcome == "unknown":
            return _err(404, "unknown_card", "unknown card")
        if outcome == "unavailable":
            return _err(409, "bad_request", PHOTO_UNAVAILABLE)
        if outcome in ("stale", "not_pending") and card is not None:
            return JSONResponse(hub.view(card), status_code=409)
        return Response(status_code=202)

    @private.post("/api/command")
    async def command(body: CommandRequest, hub: HubDep) -> Response:  # pyright: ignore[reportUnusedFunction]
        if body.context is not None:
            if hub.agent == "paused" or hub.ctl.builder is None:
                return _err(409, "bad_request", "paused" if hub.agent == "paused" else "ai_off")
            if body.context != "home" and await hub.book.get(body.context) is None:
                return _err(404, "unknown_agent", "no such agent")
            try:
                await hub.ctl.on_command(body.text, body.context)
            except (AgentError, ValueError) as e:
                return _err(502, "internal", str(e))
            return Response(status_code=202)
        if hub.ingest is None:
            return _err(503, "internal", "ingest not configured")
        await hub.ingest.command(body.text)
        return Response(status_code=202)

    @private.post("/api/dev/inject")
    async def inject(body: InjectRequest, hub: HubDep) -> Response:  # pyright: ignore[reportUnusedFunction]
        if hub.settings.mode == "mock":
            return _err(404, "bad_request", "not found")
        if (body.text is None) == (body.voice_fixture is None):
            return _err(400, "bad_request", "give exactly one of text, voice_fixture")
        if hub.ingest is None:
            return _err(503, "internal", "ingest not configured")
        await hub.ingest.inject(body.chat, body.text, body.voice_fixture)
        return Response(status_code=202)

    return public, private


def register(app: FastAPI) -> None:
    public, private = build_router()
    app.include_router(public)
    app.include_router(private)

    @app.exception_handler(_Unauthorized)
    async def _unauth(request: Request, exc: _Unauthorized) -> JSONResponse:  # pyright: ignore[reportUnusedFunction]
        return _err(401, "unauthorized", "unauthorized")

    @app.websocket("/ws")
    async def ws(websocket: WebSocket) -> None:  # pyright: ignore[reportUnusedFunction]
        await app.state.hub.serve_ws(websocket)
