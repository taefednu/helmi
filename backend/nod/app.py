"""FastAPI application."""

import asyncio
import logging
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from datetime import datetime
from typing import NoReturn
from zoneinfo import ZoneInfo

import httpx
from fastapi import FastAPI

from nod.adapters.fake import FakeCalendar, FakeDrive, FakeGmail, FakeTelegram
from nod.adapters.gcal import GoogleCalendar
from nod.adapters.gdrive import GoogleDrive
from nod.adapters.gmail import GoogleMail
from nod.adapters.ports import PortNotConnected
from nod.adapters.telegram import LiveTelegramPort, TelegramLink
from nod.adapters.tg_client import Dialog, TelethonClient, TgClient
from nod.agent.claude import ClaudeRuntime, make_client
from nod.agent.inbox import InboxInput
from nod.agent.runtime import AgentRuntime
from nod.agent.spec import Builder
from nod.agent.triage import TriageResult, VoiceRoute, digest_group, route_voice, triage
from nod.bot import Bot
from nod.db import OWNER_ID, UserDb, open_db
from nod.executor import Ports
from nod.gateway import Clock, Cors204, Hub, install_log_redaction, register
from nod.gmail_ingest import gmail_loop
from nod.google_auth import GoogleTokens, build_google_router
from nod.ingest import Ingest
from nod.live import Digest, LiveIngest, Route, Triage
from nod.mcp import build_mcp_router
from nod.memory import Memory
from nod.notify import Notifier
from nod.phone import build_phone_router
from nod.phone_api import build_phone_api_router
from nod.phrases import t
from nod.plugin_signin import build_plugin_signin_router
from nod.promises import Detect, Direction, PromiseFound, detect_promise
from nod.queue import Queue
from nod.replay import ReplayIngest, ReplayOutbox, load_scenario
from nod.schemas import Card, Integrations
from nod.settings import Settings, get_settings
from nod.spend import MeteredClient, Spend
from nod.stt import make_stt
from nod.tg_web import build_tg_router
from nod.users import Users, user_google_path, user_session_path

log = logging.getLogger(__name__)


def install_app_logging() -> None:
    """nod.* at INFO next to uvicorn's lines. Every nod log line carries ids, kinds and
    durations only (tests check there is no message text), so INFO is safe to show."""
    lg = logging.getLogger("nod")
    if not any(getattr(h, "_nod", False) for h in lg.handlers):
        h = logging.StreamHandler()
        h.setFormatter(logging.Formatter("%(levelname)s:     %(name)s: %(message)s"))
        h._nod = True  # pyright: ignore[reportAttributeAccessIssue]
        lg.addHandler(h)
    lg.setLevel(logging.INFO)


class _NoTelegram:
    """Live without a Telegram link: every call fails with the reason, never a fake success."""

    def __init__(self, lang: str) -> None:
        self.lang = lang

    async def _no(self) -> NoReturn:
        raise PortNotConnected(t(self.lang, "tg_off"))

    async def send_message(self, chat_id: str, text: str, reply_to: int | None = None) -> int:
        return await self._no()

    async def send_link(self, chat_id: str, url: str, text: str | None = None) -> int:
        return await self._no()

    async def resolve_chat_title(self, chat_id: str) -> str:
        return await self._no()

    async def is_chat_allowed(self, chat_id: str) -> bool:
        return await self._no()


def build_ports(
    settings: Settings,
    link: TelegramLink | None = None,
    google: GoogleTokens | None = None,
) -> Ports:
    """The one place ports are assembled. Mock and replay get fakes; live never does (a fake
    "success" would tell the user something was sent or booked when it was not).

    Live Telegram refuses to send until connected; live Calendar reads the token file on every
    call, so linking Google needs no restart and, before it, the card fails "Google не подключён".
    """
    if settings.mode != "live":
        return Ports(telegram=FakeTelegram(), calendar=FakeCalendar(), gmail=FakeGmail())
    lang = settings.ui_lang
    telegram = LiveTelegramPort(link, settings) if link is not None else _NoTelegram(lang)
    tokens = google or GoogleTokens(settings)
    return Ports(
        telegram=telegram,
        calendar=GoogleCalendar(settings, tokens),
        gmail=GoogleMail(settings, tokens),
    )


def _brain(
    hub: Hub,
) -> tuple[AgentRuntime | None, Triage | None, Route | None, Detect | None, Digest | None]:
    """Claude engine and triage; without an Anthropic key: no engine, no cards from messages.
    Every call goes through the user's own meter (F25-3)."""
    settings = hub.settings
    key = settings.anthropic_api_key.get_secret_value()
    if not key:
        log.warning("no ANTHROPIC_API_KEY: the AI is not connected, no cards from messages")
        return None, None, None, None, None
    client = make_client(key) if hub.spend is None else MeteredClient(make_client(key), hub.spend)

    async def run_triage(inp: InboxInput) -> TriageResult:
        return await triage(client, settings.triage_model, inp, settings.triage_timeout_seconds)

    async def run_route(text: str) -> VoiceRoute:
        return await route_voice(
            client, settings.triage_model, text, settings.triage_timeout_seconds
        )

    async def run_detect(direction: Direction, text: str, now_local: datetime) -> PromiseFound:
        return await detect_promise(
            client, settings.triage_model, direction, text, now_local,
            settings.promise_timeout_seconds,
        )  # fmt: skip

    async def run_digest(prompt: str) -> str:
        return await digest_group(
            client, settings.triage_model, prompt, settings.triage_timeout_seconds
        )

    runtime = ClaudeRuntime(
        client,
        settings.agent_model,
        settings.web_search_max_uses if settings.web_search_enabled else 0,
    )
    return runtime, run_triage, run_route, run_detect, run_digest


def create_app(
    settings: Settings | None = None,
    now: Clock | None = None,
    ingest_factory: Callable[[Hub], Ingest] | None = None,
    tg_client: TgClient | None = None,
    google_transport: httpx.AsyncBaseTransport | None = None,
    tg_factory: Callable[[str, Settings], TgClient] | None = None,
    bot_transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    """``now`` is the app clock (replay passes a fixed one); ``ingest_factory`` gets the Hub;
    ``tg_client`` replaces the owner's Telethon client in live mode, ``tg_factory(user_id,
    settings)`` the other users' (tests) and ``google_transport`` the network under Google
    calls. One Hub per user, built on first use (F25); the process and the SQLite file are the
    only things users share."""
    settings = settings or get_settings()
    tz = ZoneInfo(settings.timezone)
    clock: Clock = now or (lambda: datetime.now(tz))
    if settings.mode == "replay":  # fail at startup on a bad scenario; time starts at meta.now
        scenario = load_scenario(settings.replay_scenario)
        clock = now or scenario.clock()
        ingest_factory = ingest_factory or (
            lambda hub: ReplayIngest(hub, scenario, settings.replay_time_scale)
        )
    live = settings.mode == "live"
    stt = make_stt(settings) if live else None
    if live:

        def live_ingest(hub: Hub) -> LiveIngest:
            runtime, triage_fn, route_fn, detect_fn, digest_fn = _brain(hub)
            return LiveIngest(
                hub, stt, runtime, triage_fn, route_fn, promise_fn=detect_fn, digest_fn=digest_fn
            )

        ingest_factory = ingest_factory or live_ingest

    pristine = settings.model_copy()  # the start values, before the owner's phone changes any

    def user_settings(uid: str) -> Settings:
        """Each user's own copy: language, chat lists and file paths are theirs (INV-10). The
        owner works on the app's settings object itself (one-user demo, tests), the env chat
        lists and the old session/token paths are the owner's."""
        if uid == OWNER_ID:
            return settings
        return pristine.model_copy(
            update={
                "chat_blocklist": [],
                "group_allowlist": [],
                "telegram_session_path": user_session_path(pristine.telegram_session_path, uid),
                "google_token_path": user_google_path(pristine.google_token_path, uid),
            }
        )

    def client_for(uid: str, s: Settings) -> TgClient | None:
        if not live:
            return None
        if uid == OWNER_ID and tg_client is not None:
            return tg_client
        if tg_factory is not None:
            return tg_factory(uid, s)
        if s.telegram_api_id and s.telegram_api_hash.get_secret_value():
            return TelethonClient(s)
        return None

    install_log_redaction()
    install_app_logging()
    loops: list[asyncio.Task[None]] = []
    bot_ref: list[Bot] = []

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        # replay is a scripted demo: its own throwaway DB, never the live NOD_DB_PATH
        conn = await open_db(":memory:" if settings.mode == "replay" else settings.db_path)
        users: Users

        async def make_hub(uid: str) -> Hub:
            s = user_settings(uid)
            udb = UserDb(conn, uid)
            google = GoogleTokens(s, google_transport)
            hub: Hub

            async def on_connected(client: TgClient) -> None:  # sign-in or startup: start receiving
                if not await _own_account(users, hub, client):
                    return
                try:
                    await hub.adopt_lang(await client.my_lang())  # F33: the Telegram language
                except Exception as e:  # a language that is not known stays what it was
                    log.warning("user %s: telegram language not read: %s", uid, type(e).__name__)
                if isinstance(hub.ingest, LiveIngest):
                    await hub.ingest.attach(client)
                await hub.push_status()

            link = TelegramLink(client_for(uid, s), on_connected, s.tg_qr_refresh_seconds)
            ports = build_ports(s, link if live else None, google)
            hub = Hub(udb, Queue(udb, s.card_ttl_minutes), ports, s, clock)
            hub.link, hub.google = link, google
            if isinstance(ports.telegram, LiveTelegramPort):
                ports.telegram.rules = hub.rules  # sending follows the same F27 rules as reading
            hub.google_connected = s.google_token_path.exists
            drive = GoogleDrive(s, google) if live else FakeDrive()
            hub.memory = Memory(udb, drive, s, clock)
            if live:  # F25-3: this user's daily token budget; over it the hub rests until tomorrow

                async def rest() -> None:
                    await hub.push_status()
                    if bot_ref:
                        await bot_ref[0].for_user(uid).send(t(hub.settings.ui_lang, "resting_bot"))

                hub.spend = Spend(
                    udb, clock, await users.spend_limit(uid) or s.spend_limit_tokens_day, rest,
                    users.spent_today, s.spend_limit_tokens_day_total,
                )  # fmt: skip
            if live and (key := s.anthropic_api_key.get_secret_value()):  # F11/F12: Sonnet
                raw = make_client(key)
                hub.ctl.builder = Builder(
                    raw if hub.spend is None else MeteredClient(raw, hub.spend),
                    s.agent_model, s.ui_lang, s.agent_build_timeout_seconds,
                )  # fmt: skip
            if live:

                async def dialogs(query: str, limit: int) -> list[Dialog]:
                    if link.client is None or not link.connected:
                        return []
                    return await link.client.list_dialogs(query, limit)

                hub.ctl.dialogs = dialogs  # names of an agent's chats -> ids (exact title)
                hub.integrations = lambda: Integrations(
                    telegram="ok" if link.connected else "down",
                    calendar="ok" if s.google_token_path.exists() else "down",
                    stt="ok" if isinstance(hub.ingest, LiveIngest) and hub.ingest.stt else "down",
                    ai="ok"
                    if isinstance(hub.ingest, LiveIngest) and hub.ingest.runtime
                    else "down",
                )
            await hub.rules.seed()
            await hub.load_lang()
            await hub.load_pause()
            await hub.purge_texts()
            n, lost = await hub.queue.recover(hub.now())
            if n:
                log.warning("recovered %d interrupted cards", n)
            if ingest_factory is not None and (uid == OWNER_ID or live):
                hub.ingest = ingest_factory(hub)
            await hub.settle_lost(lost)  # after the ingest: the errands hooks are wired by it
            if isinstance(hub.ingest, ReplayIngest):
                await hub.ingest.seed()
                outbox = app.state.outbox = ReplayOutbox()  # the bot, recorded and not sent
                notifier = Notifier(outbox, s, hub.now, hub.glasses_open)
                hub.notify, hub.notify_item = notifier.card_new, notifier.item_needs_you
            elif bot_ref and bot_ref[0].enabled:
                bot = bot_ref[0]

                async def sink(card: Card) -> None:
                    await bot.push_card(uid, hub.with_lang(card), hub.settings.ui_lang)

                async def duplicate() -> bool:
                    return await bot.wants_duplicate(hub)

                notifier = Notifier(
                    bot.for_user(uid), s, hub.now, hub.glasses_open, sink, duplicate
                )
                hub.notify, hub.notify_item = notifier.card_new, notifier.item_needs_you
            await link.start()  # an already signed-in session starts receiving right here
            loops.append(asyncio.create_task(hub.expiry_loop()))
            if live:  # Gmail: new mail from people -> cards (idle until Google has the scopes)
                loops.append(asyncio.create_task(gmail_loop(hub)))
            return hub

        users = Users(conn, settings, clock, make_hub)
        app.state.users = users
        poll: asyncio.Task[None] | None = None
        if live:  # Helmi bot: live mode only, and only with a token
            bot = Bot(users, settings, bot_transport)

            async def stop_from_bot(uid: str, card_id: str) -> bool:
                """«Stop reading this chat» from a bot card: the same entry point as glasses."""
                hub = await users.hub(uid)
                got = None if hub is None else await hub.card_chat(card_id)
                return got is not None and hub is not None and await hub.stop_reading(*got)

            bot.on_stop = stop_from_bot
            bot_ref.append(bot)
        await users.start()  # one failing user does not stop the others (F25-1)
        owner = await users.hub(OWNER_ID)
        assert owner is not None
        # the owner's objects, for tests and the one-user demo; requests find their own user's
        app.state.hub, app.state.memory, app.state.tg_link = owner, owner.memory, owner.link
        if bot_ref and bot_ref[0].enabled:
            poll = asyncio.create_task(bot_ref[0].run())
        yield
        for loop in loops:
            loop.cancel()
        if poll is not None:
            poll.cancel()
        if bot_ref:
            await bot_ref[0].close()
            bot_ref.clear()
        for h in users.hubs:
            await h.link.close()
            if isinstance(h.ingest, LiveIngest):
                await h.ingest.close()
        await users.close()
        loops.clear()
        await conn.close()

    app = FastAPI(
        title="Helmi",
        lifespan=lifespan,
        docs_url=None if live else "/docs",  # T14: no API map in live
        redoc_url=None if live else "/redoc",
        openapi_url=None if live else "/openapi.json",
    )
    app.state.settings = settings
    app.add_middleware(
        Cors204,
        allow_origins=_cors_origins(settings),
        allow_methods=["*"],
        allow_headers=["*"],
    )
    register(app)
    app.include_router(build_tg_router())
    app.include_router(build_google_router())
    app.include_router(build_phone_router())
    app.include_router(build_plugin_signin_router())
    app.include_router(build_phone_api_router())
    app.include_router(build_mcp_router())
    return app


def _cors_origins(s: Settings) -> list[str]:
    """Explicit NOD_CORS_ORIGINS, else "*". The plugin runs in the Even app WebView (and the
    simulator on localhost); its origin is unknown. The API is bearer-token only (no cookies, no
    allow_credentials), so "*" exposes nothing a token does not already allow. 28.11: reverts the
    T14 public-URL default, which blocked the simulator and would block real glasses."""
    return s.cors_origins or ["*"]


async def _own_account(users: Users, hub: Hub, client: TgClient) -> bool:
    """F25: the Telegram account that signed in must be the user's own (its id is stored on the
    first sign-in). Another account: disconnected, nothing is read."""
    uid = hub.user_id
    if hub.settings.mode != "live":
        return True
    try:
        mine = await client.my_id()
    except Exception as e:
        log.error("user %s: telegram id unknown: %s", uid, type(e).__name__)
        mine = None
    if mine is not None and await users.claim_tg_user(uid, mine):
        return True
    if mine is not None and await users.merge_plugin_user(uid, mine) is not None:
        # plugin sign-in with an account that has a user: its token moved there, this duplicate
        # session is ended on Telegram's side and its file removed (the file is never read)
        try:
            await client.log_out()
        except Exception as e:
            log.error("user %s: duplicate session not logged out: %s", uid, type(e).__name__)
        await hub.close()
        users.erase_files(uid)
        return False
    log.warning("user %s: signed in with another Telegram account: refused", uid)
    hub.link.state = "error"
    await client.disconnect()
    return False


app = create_app()
