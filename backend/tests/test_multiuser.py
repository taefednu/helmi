"""F25 multi-user and INV-10 (v3 B2): two or more users in one process, nothing crosses.

Live mode on fakes (in mock mode the glasses token is not checked, so nothing would be proven).
Session files go under tmp_path: the real ``secrets/`` is never touched.
"""

import ast
import asyncio
import inspect
import json
import logging
import re
import signal
from collections.abc import Callable, Generator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import httpx
import pytest
from fastapi.testclient import TestClient

import nod
from nod.adapters.tg_client import TgClient
from nod.agent.runtime import AgentError
from nod.app import create_app
from nod.chat_rules import ChatRules
from nod.db import OWNER_ID, UserDb, open_db
from nod.errands import ErrandStore
from nod.gateway import Hub
from nod.items import AgentStore, ItemStore, ReceiptStore
from nod.live import LiveIngest
from nod.memory import Memory
from nod.promises import PromiseStore
from nod.queue import Queue
from nod.schemas import Card, Item, Receipt
from nod.settings import Settings
from nod.spend import MeteredClient
from nod.users import Users
from tests.fake_tg import FakeTg

CANARY_A, CANARY_B = "CANARY-A", "CANARY-B"
TG_ID = {"u1": 777, "u2": 888, "u3": 999, "u4": 1111}  # users.tg_user_id = FakeTg.owner_id
ACCOUNT: dict[str, int] = {}  # a test may sign a user in with another account
T0 = datetime(2026, 11, 27, 12, 0, tzinfo=UTC)


class Clock:
    def __init__(self) -> None:
        self.t = T0

    def __call__(self) -> datetime:
        return self.t


class BotApi:
    """Fake Bot API: every sendMessage is kept as (chat_id, text)."""

    def __init__(self) -> None:
        self.sent: list[tuple[int, str]] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        method = req.url.path.rsplit("/", 1)[1]
        body = json.loads(req.content)
        if method == "getUpdates":
            return httpx.Response(200, json={"ok": True, "result": []})
        if method == "sendMessage":
            self.sent.append((body["chat_id"], body["text"]))
        return httpx.Response(200, json={"ok": True, "result": {"message_id": len(self.sent)}})


class World:
    def __init__(self, c: TestClient, clock: Clock, bot: BotApi, tgs: dict[str, FakeTg]) -> None:
        self.c, self.clock, self.bot, self.tgs = c, clock, bot, tgs
        self.users: Users = c.app.state.users  # type: ignore[attr-defined]
        self.token: dict[str, str] = {}  # glasses token by user
        self.cookie: dict[str, str] = {}  # phone session by user
        self.paths: list[Path] = []
        self.n = 0

    def run(self, fn: Callable[..., Any], *a: Any) -> Any:
        return self.c.portal.call(fn, *a)  # type: ignore[union-attr]

    def hub(self, uid: str) -> Hub:
        h = self.run(self.users.hub, uid)
        assert h is not None
        return h

    def add_user(self, uid: str) -> None:
        async def ins() -> None:
            await self.users._conn.execute(  # pyright: ignore[reportPrivateUsage]
                "INSERT INTO users (id, tg_user_id, bot_chat_id, created_at) VALUES (?,?,?,?)",
                (uid, TG_ID[uid], TG_ID[uid], "x"),
            )
            await self.users._conn.commit()  # pyright: ignore[reportPrivateUsage]

        self.run(ins)

    def pair(self, uid: str) -> None:
        async def go() -> str:
            st = await self.users.pair_start("test")
            assert st is not None and await self.users.pair_confirm(uid, st["code"])
            got = await self.users.pair_status(st["pair_id"])
            assert got is not None
            return got["token"]

        self.token[uid] = self.run(go)

        async def sess() -> str | None:
            return await self.users.redeem_link(await self.users.issue_link(uid))

        s = self.run(sess)
        assert s is not None
        self.cookie[uid] = s

    def drain(self, uid: str) -> None:
        h = self.hub(uid)

        async def go() -> None:
            await asyncio.gather(*list(h._tasks), return_exceptions=True)  # pyright: ignore

        self.run(go)

    def seed(self, uid: str, tag: str) -> str:
        """Every kind of the user's data carries ``tag``; returns the card id."""
        h, now = self.hub(uid), self.clock()
        self.n += 1
        cid = f"c{self.n}"  # ids carry no text: they may be logged

        async def go() -> str:
            card = Card.model_validate(
                {
                    "id": cid, "version": 1, "status": "pending", "created_at": now,
                    "source": "incoming", "from": tag, "gist": f"{tag} gist", "proposal": "p",
                    "preview": f"{tag} preview", "actions": [],
                }
            )  # fmt: skip
            made = await h.queue.create(card, now)
            await h.card_new(made)
            await h.receipts.add(
                Receipt(id=f"r-{cid}", card_id=made.id, kind="tg.message", target=tag, at=now,
                        text=f"{tag} receipt", ref="1")
            )  # fmt: skip
            await h.item_put(
                Item(id=f"i-{cid}", agent_id="errands", title=tag, line=f"{tag} item",
                     state="waiting", was=tag, now=tag, updated_at=now)
            )  # fmt: skip
            await h.memory.propose_fact("style", f"{tag} fact")  # type: ignore[union-attr]
            await h.rules.set("99" + tag[-1].lower(), "block", f"{tag} chat")
            return made.id

        return self.run(go)

    def get(self, uid: str, path: str, how: str) -> Any:
        if how == "token":
            return self.c.get(path, headers={"Authorization": f"Bearer {self.token[uid]}"})
        self.c.cookies.clear()
        return self.c.get(path, headers={"Cookie": f"helmi_phone={self.cookie[uid]}"})


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[World]:
    monkeypatch.chdir(tmp_path)
    s = Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        mode="live", db_path=tmp_path / "n.sqlite", expiry_check_seconds=3600,
        telegram_bot_token="T", public_url="https://h.example",
        telegram_session_path=tmp_path / "secrets" / "nod.session",
        google_token_path=tmp_path / "secrets" / "google_token.json",
        tg_send_delay_min_ms=0, tg_send_delay_max_ms=0,
    )  # fmt: skip
    clock, bot, tgs = Clock(), BotApi(), {OWNER_ID: FakeTg(authorized=True)}
    paths: list[tuple[str, Path]] = []

    def factory(uid: str, st: Settings) -> TgClient:
        paths.append((uid, st.telegram_session_path))
        tgs[uid] = tg = FakeTg(authorized=True)
        tg.owner_id = ACCOUNT.get(uid, TG_ID[uid])
        return tg

    app = create_app(
        s, clock, ingest_factory=lambda hub: LiveIngest(hub, None), tg_client=tgs[OWNER_ID],
        tg_factory=factory, bot_transport=httpx.MockTransport(bot),
    )  # fmt: skip
    with TestClient(app, base_url="http://localhost:8787", client=("127.0.0.1", 50000)) as c:
        w = World(c, clock, bot, tgs)
        w.paths = [p for _, p in paths]
        w.session_paths = paths  # type: ignore[attr-defined]
        yield w


def two_users(w: World) -> None:
    w.add_user("u2")
    for uid in (OWNER_ID, "u2"):
        w.hub(uid)
        w.pair(uid)


def frames_until(ws: Any, marker: str, limit: int = 30) -> list[str]:
    """Raw frames of a socket up to the one carrying ``marker`` (alarm: never hangs)."""

    def late(*_: object) -> None:
        raise TimeoutError(f"no frame with {marker!r}")

    old = signal.signal(signal.SIGALRM, late)
    signal.alarm(10)
    try:
        out: list[str] = []
        for _ in range(limit):
            raw = json.dumps(ws.receive_json())
            out.append(raw)
            if marker in raw:
                return out
        raise AssertionError(f"{marker!r} not seen in {limit} frames")
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old)


# tz: INV-10a
def test_canary_of_one_user_never_reaches_the_other_on_any_output(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    two_users(world)
    card_b = world.seed("u2", CANARY_B)  # B first, while A is looking at the glasses
    world.drain("u2")
    outputs: list[str] = []

    # A's glasses: hello and everything pushed afterwards (B's data is already there)
    with world.c.websocket_connect(f"/ws?token={world.token[OWNER_ID]}") as ws:
        hello = json.dumps(ws.receive_json())
        world.seed("u2", CANARY_B + "-2")  # B acts again while A is connected
        card_a = world.seed(OWNER_ID, CANARY_A)
        outputs += [hello, *frames_until(ws, CANARY_A)]
    assert CANARY_A in "".join(outputs)  # the spy does see A's own data

    # A's REST and phone pages
    for path in ("/api/status", "/api/queue"):
        r = world.get(OWNER_ID, path, "token")
        assert r.status_code == 200
        outputs.append(r.text)
    for path in ("/m", "/m/memory", "/m/connections", "/m/privacy", "/m/exclusions",
                 "/m/api/status", "/m/api/open-texts", "/m/api/pause", "/m/api/agents",
                 "/m/api/mcp-keys"):  # fmt: skip
        r = world.get(OWNER_ID, path, "cookie")
        assert r.status_code == 200, path
        outputs.append(r.text)
    # B's ids do not exist for A: not found, and nothing of B in the answer
    r = world.get(OWNER_ID, f"/api/receipts/r-{card_b}", "token")
    assert r.status_code == 404
    outputs.append(r.text)
    for verb in ("approve", "skip"):
        r = world.c.post(
            f"/api/cards/{card_b}/{verb}", json={"version": 1},
            headers={"Authorization": f"Bearer {world.token[OWNER_ID]}"},
        )  # fmt: skip
        assert r.status_code == 404
        outputs.append(r.text)

    # the bot: each text goes to its own user's chat only
    to_a = [t for c, t in world.bot.sent if c == TG_ID[OWNER_ID]]
    to_b = [t for c, t in world.bot.sent if c == TG_ID["u2"]]
    assert any(CANARY_B in t for t in to_b)  # the spy does see B's own message in B's chat
    assert not any(CANARY_A in t for t in to_b)
    outputs += to_a
    # logs of the app carry ids only
    logs = "\n".join(r.getMessage() for r in caplog.records if r.name.startswith("nod"))

    assert CANARY_B not in "\n".join(outputs), "B's data reached A"
    assert CANARY_B not in logs and CANARY_A not in logs
    assert card_a


# tz: INV-10a (the other direction, B's own surfaces show B's data and not A's)
def test_each_user_sees_exactly_their_own_data(world: World) -> None:
    two_users(world)
    world.seed(OWNER_ID, CANARY_A)
    card_b = world.seed("u2", CANARY_B)
    q_a = world.get(OWNER_ID, "/api/queue", "token").json()
    q_b = world.get("u2", "/api/queue", "token").json()
    assert [c["gist"] for c in q_a] == [f"{CANARY_A} gist"]
    assert [c["gist"] for c in q_b] == [f"{CANARY_B} gist"]
    assert CANARY_B not in world.get(OWNER_ID, "/m/memory", "cookie").text
    assert CANARY_B in world.get("u2", "/m/memory", "cookie").text  # B's proposed fact
    assert world.get("u2", f"/api/receipts/r-{card_b}", "token").status_code == 200


# tz: INV-10d
def test_glasses_without_pairing_get_no_event(world: World) -> None:
    two_users(world)
    world.seed("u2", CANARY_B)
    for query in ("", "?token=not-a-token"):
        with world.c.websocket_connect(f"/ws{query}") as ws:
            first = ws.receive_json()
            assert first["type"] == "error" and first["payload"]["code"] == "unauthorized"
            world.seed("u2", CANARY_B + "-x" + str(len(query)))  # events happen meanwhile
            with pytest.raises(Exception):  # noqa: B017  # closed with 4401
                ws.receive_json()
    assert world.c.get("/api/queue").status_code == 401
    assert world.c.get("/api/queue?token=not-a-token").status_code == 401


def test_a_token_is_one_users_even_after_the_other_pairs(world: World) -> None:
    two_users(world)
    hub_a = world.hub(OWNER_ID)
    for uid in (OWNER_ID, "u2"):
        h = world.run(world.users.hub_for_token, world.token[uid])
        assert h is not None and h.user_id == uid
    assert world.hub("u2") is not hub_a


# tz: INV-10b
def test_stores_cannot_be_built_without_a_user_and_a_statement_without_user_id_is_refused() -> None:
    for cls in (Queue, Memory, ChatRules, ItemStore, ReceiptStore, AgentStore, ErrandStore,
                PromiseStore, Hub):  # fmt: skip
        p = inspect.signature(cls.__init__).parameters["db"]
        assert p.annotation in (UserDb, "UserDb"), cls
        assert p.default is inspect.Parameter.empty, cls  # no default user, ever

    async def go() -> None:
        conn = await open_db(":memory:")
        db = UserDb(conn, "u2")
        with pytest.raises(ValueError, match="user_id"):
            await db.execute("SELECT * FROM cards")
        with pytest.raises(ValueError, match="user_id"):
            await db.execute("DELETE FROM items WHERE id=?", ("x",))
        with pytest.raises(AttributeError):  # a raw connection is not a scope
            await Queue(conn, 60).active()  # type: ignore[arg-type]
        await conn.close()

    asyncio.run(go())


def test_every_query_of_a_user_table_names_user_id() -> None:
    """The static half of INV-10b: no string in the code selects, updates or deletes a user's
    table without ``user_id`` (db.py and users.py are the registry: they look across users)."""
    tables = ("cards|items|prefs|agents|memory_nodes|people_docs|memory_facts|receipts|errands|"
              "promises|chat_rules|agent_history|nudges|spend|mcp_keys")  # fmt: skip
    sql = re.compile(rf"\b(FROM|UPDATE|INTO|JOIN)\s+({tables})\b", re.I)
    bad: list[str] = []
    for path in Path(nod.__file__).parent.rglob("*.py"):
        if path.name in ("db.py", "users.py"):
            continue
        tree = ast.parse(path.read_text())
        parts = {id(v) for n in ast.walk(tree) if isinstance(n, ast.JoinedStr) for v in n.values}
        for node in ast.walk(tree):
            text: str | None = None
            if isinstance(node, ast.JoinedStr):  # an f-string: its fixed parts together
                text = " ".join(str(v.value) for v in node.values if isinstance(v, ast.Constant))
            elif isinstance(node, ast.Constant) and id(node) not in parts:
                text = node.value if isinstance(node.value, str) else None
            if text and re.match(r"\s*(SELECT|UPDATE|DELETE|INSERT)\b", text, re.I):
                if sql.search(text) and "user_id" not in text:
                    line = getattr(node, "lineno", 0)
                    bad.append(f"{path.name}:{line}: {text[:60]!r}")
    assert not bad, bad


async def test_two_scopes_on_one_connection_see_only_their_own_rows() -> None:
    conn = await open_db(":memory:")
    qa, qb = Queue(UserDb(conn, "ua"), 60), Queue(UserDb(conn, "ub"), 60)
    mk: dict[str, Any] = {"version": 1, "status": "pending", "created_at": T0, "source": "incoming",
          "from": "x", "gist": "g", "proposal": "p", "preview": "v", "actions": []}  # fmt: skip
    await qa.create(Card.model_validate({**mk, "id": "same"}), T0)
    await qb.create(Card.model_validate({**mk, "id": "same", "gist": "mine"}), T0)  # same id: ok
    assert [c.gist for c in await qa.active()] == ["g"]
    assert [c.gist for c in await qb.active()] == ["mine"]
    assert (await qa.get("same")) is not None and await qa.get("other") is None
    await qb.clear()
    assert [c.status for c in await qa.active()] == ["pending"]  # B's clear did not touch A
    await conn.close()


# tz: INV-10c (the function the bot buttons will call)
def test_authorize_answers_only_for_the_owner_of_the_card(world: World) -> None:
    two_users(world)
    card_a, card_b = world.seed(OWNER_ID, CANARY_A), world.seed("u2", CANARY_B)
    ok = world.run
    assert ok(world.users.authorize, OWNER_ID, card_a) is True
    assert ok(world.users.authorize, "u2", card_a) is False  # another user's card
    assert ok(world.users.authorize, OWNER_ID, card_b) is False
    assert ok(world.users.authorize, "nobody", card_a) is False
    assert ok(world.users.authorize, OWNER_ID, "no-such-card") is False


# tz: F25-1
def test_four_telegram_sessions_run_side_by_side_and_one_failing_user_stops_no_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    s = Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        mode="live", db_path=tmp_path / "n.sqlite", expiry_check_seconds=3600,
        telegram_session_path=tmp_path / "secrets" / "nod.session",
    )  # fmt: skip
    owner = FakeTg(authorized=True)
    tgs: dict[str, FakeTg] = {}
    paths: dict[str, Path] = {}

    class Boom(FakeTg):
        async def connect(self) -> None:
            raise OSError("network down for this account only")

    def factory(uid: str, st: Settings) -> TgClient:
        if uid == "u3":  # this user cannot even get a client
            raise RuntimeError("no session file")
        paths[uid] = st.telegram_session_path
        tgs[uid] = tg = Boom() if uid == "u4" else FakeTg(authorized=True)
        tg.owner_id = TG_ID[uid]
        return tg

    app = create_app(s, Clock(), ingest_factory=lambda hub: LiveIngest(hub, None),
                     tg_client=owner, tg_factory=factory)  # fmt: skip

    async def prepare() -> None:  # the users exist before the start, as after a restart
        conn = await open_db(tmp_path / "n.sqlite")
        for uid in ("u2", "u3", "u4"):
            await conn.execute(
                "INSERT INTO users (id, tg_user_id, created_at) VALUES (?,?,?)",
                (uid, TG_ID[uid], "x"),
            )
        await conn.commit()
        await conn.close()

    asyncio.run(prepare())
    with TestClient(app) as c:
        users: Users = c.app.state.users  # type: ignore[attr-defined]
        hubs = cast("list[Any]", users.hubs)  # pyright: ignore[reportUnknownMemberType]
        links: dict[str, Any] = {h.user_id: h.link for h in hubs}
        assert set(links) == {"u1", "u2", "u4"}  # u3 did not start, the others did
        assert links["u1"].connected and links["u2"].connected
        assert links["u4"].state == "error"  # its own failure, shown as its own state
        assert len(owner.handlers) == 1 and len(tgs["u2"].handlers) == 1
        assert len(tgs["u4"].handlers) == 0
        # a message of u2 goes to u2's handler only
        assert paths["u2"].name == "u2.session" and paths["u2"].parent == tmp_path / "secrets"
        assert paths["u4"].name == "u4.session"
        assert s.telegram_session_path.name == "nod.session"  # the owner keeps the old file


def test_signing_in_with_another_telegram_account_is_refused(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    world.add_user("u2")  # u2 belongs to Telegram id 888 ...
    monkeypatch.setitem(ACCOUNT, "u2", 4242)  # ... but this session is somebody else's account
    hub = world.hub("u2")
    assert hub.link.state == "error"
    assert world.tgs["u2"].handlers == []  # nothing is read from the wrong account
    assert world.hub(OWNER_ID).link.connected  # the owner is untouched


# tz: F25-3
class _Usage:
    def __init__(self, n: int) -> None:
        self.input_tokens, self.output_tokens = n, 0


class _Msg:
    def __init__(self, n: int) -> None:
        self.usage = _Usage(n)


class _Inner:
    def __init__(self) -> None:
        self.calls = 0
        self.messages = self

    async def create(self, **kw: Any) -> Any:
        self.calls += 1
        return _Msg(60)


def test_over_the_daily_limit_the_user_rests_is_told_once_and_nothing_crashes(
    world: World,
) -> None:
    two_users(world)

    async def limit() -> None:
        await world.users._conn.execute(  # pyright: ignore[reportPrivateUsage]
            "UPDATE users SET spend_limit_tokens_day=100 WHERE id='u2'"
        )
        await world.users._conn.commit()  # pyright: ignore[reportPrivateUsage]

    world.run(limit)
    world.users._hubs.pop("u2")  # pyright: ignore[reportPrivateUsage]  # the limit is read at build
    hub_b, hub_a = world.hub("u2"), world.hub(OWNER_ID)
    assert hub_b.spend is not None and hub_a.spend is not None and hub_b.spend.limit == 100
    inner = _Inner()
    mb = MeteredClient(inner, hub_b.spend)  # type: ignore[arg-type]
    ma = MeteredClient(inner, hub_a.spend)  # type: ignore[arg-type]

    async def use() -> list[str]:
        out: list[str] = []
        for _ in range(4):
            try:
                await mb.messages.create(model="m")
                out.append("ok")
            except AgentError as e:
                out.append(e.code)
        await ma.messages.create(model="m")  # the other user is not limited by B's budget
        return out

    with world.c.websocket_connect(f"/ws?token={world.token['u2']}") as ws:
        ws.receive_json()  # hello
        got = world.run(use)
        status = json.loads(frames_until(ws, '"resting"')[-1])
    assert got == ["ok", "ok", "resting", "resting"]  # 60 + 60 >= 100: the third is refused
    assert inner.calls == 3  # two for B, one for A; the refused calls never left
    assert status["payload"]["agent"] == "resting"
    assert world.run(hub_b.status).agent == "resting"
    assert world.run(hub_a.status).agent == "live"
    resting = [t for c, t in world.bot.sent if c == TG_ID["u2"] and "resting" in t.lower()]
    assert len(resting) == 1  # told once a day, not on every refused call
    assert not any(c == TG_ID[OWNER_ID] and "resting" in t.lower() for c, t in world.bot.sent)
    world.clock.t += timedelta(days=1)  # the next local day: the counter starts again
    assert world.run(hub_b.status).agent == "live"


def test_phone_confirms_the_glasses_code_for_its_own_user_not_the_owner(world: World) -> None:
    two_users(world)

    async def start() -> dict[str, str]:
        st = await world.users.pair_start("glasses")
        assert st is not None
        return st

    st = world.run(start)
    world.c.cookies.clear()
    r = world.c.post(
        "/m/api/pair/confirm", json={"code": st["code"]},
        headers={"Cookie": f"helmi_phone={world.cookie['u2']}"},
    )  # fmt: skip
    assert r.status_code == 204
    got = world.run(world.users.pair_status, st["pair_id"])
    assert got is not None
    hub = world.run(world.users.hub_for_token, got["token"])
    assert hub is not None and hub.user_id == "u2"
    bad = world.c.post(
        "/m/api/pair/confirm", json={"code": "000000"},
        headers={"Cookie": f"helmi_phone={world.cookie['u2']}"},
    )  # fmt: skip
    assert bad.status_code == 404
    assert world.c.post("/m/api/pair/confirm", json={"code": "123456"}).status_code == 401
