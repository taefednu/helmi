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

from nod.adapters.fake import FakeCalendar, FakeDrive, FakeTelegram
from nod.adapters.gcal import GoogleCalendar
from nod.adapters.gdrive import GoogleDrive
from nod.adapters.ports import PortNotConnected
from nod.adapters.telegram import LiveTelegramPort, TelegramLink
from nod.adapters.tg_client import Dialog, TelethonClient, TgClient
from nod.agent.claude import ClaudeRuntime, make_client
from nod.agent.inbox import InboxInput
from nod.agent.runtime import AgentRuntime
from nod.agent.spec import Builder
from nod.agent.triage import TriageResult, VoiceRoute, route_voice, triage
from nod.bot import Bot
from nod.db import open_db
from nod.executor import Ports
from nod.gateway import Clock, Cors204, Hub, install_log_redaction, register
from nod.google_auth import GoogleTokens, build_google_router
from nod.ingest import Ingest
from nod.live import LiveIngest, Route, Triage
from nod.mcp import build_mcp_router
from nod.memory import Memory
from nod.notify import Notifier
from nod.phone import build_phone_router
from nod.phone_api import build_phone_api_router
from nod.phrases import t
from nod.promises import Detect, Direction, PromiseFound, detect_promise
from nod.queue import Queue
from nod.replay import ReplayIngest, ReplayOutbox, load_scenario
from nod.schemas import Integrations
from nod.settings import Settings, get_settings
from nod.stt import make_stt
from nod.tg_web import build_tg_router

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
        return Ports(telegram=FakeTelegram(), calendar=FakeCalendar())
    lang = settings.ui_lang
    telegram = LiveTelegramPort(link, settings) if link is not None else _NoTelegram(lang)
    return Ports(
        telegram=telegram, calendar=GoogleCalendar(settings, google or GoogleTokens(settings))
    )


def _brain(
    settings: Settings,
) -> tuple[AgentRuntime | None, Triage | None, Route | None, Detect | None]:
    """Claude engine and triage; without an Anthropic key: no engine, no cards from messages."""
    key = settings.anthropic_api_key.get_secret_value()
    if not key:
        log.warning("no ANTHROPIC_API_KEY: the AI is not connected, no cards from messages")
        return None, None, None, None
    client = make_client(key)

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

    return ClaudeRuntime(client, settings.agent_model), run_triage, run_route, run_detect


def create_app(
    settings: Settings | None = None,
    now: Clock | None = None,
    ingest_factory: Callable[[Hub], Ingest] | None = None,
    tg_client: TgClient | None = None,
    google_transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    """``now`` is the app clock (replay passes a fixed one); ``ingest_factory`` gets the Hub;
    ``tg_client`` replaces the Telethon client in live mode and ``google_transport`` the
    network under Google calls (tests)."""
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
    if live and tg_client is None and settings.telegram_api_id:
        if settings.telegram_api_hash.get_secret_value():
            tg_client = TelethonClient(settings)
    if live:

        def live_ingest(hub: Hub) -> LiveIngest:
            runtime, triage_fn, route_fn, detect_fn = _brain(settings)
            return LiveIngest(hub, stt, runtime, triage_fn, route_fn, promise_fn=detect_fn)

        ingest_factory = ingest_factory or live_ingest

    async def on_connected(client: TgClient) -> None:  # sign-in or startup: start receiving
        hub: Hub = app.state.hub
        if isinstance(hub.ingest, LiveIngest):
            await hub.ingest.attach(client)
        await hub.push_status()

    async def _owner_id() -> int | None:  # the Telegram account that signed in is the owner
        return await link.client.my_id() if link.client is not None and link.connected else None

    link = TelegramLink(tg_client if live else None, on_connected, settings.tg_qr_refresh_seconds)
    google = GoogleTokens(settings, google_transport)
    install_log_redaction()
    install_app_logging()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        # replay is a scripted demo: its own throwaway DB, never the live NOD_DB_PATH
        db = await open_db(":memory:" if settings.mode == "replay" else settings.db_path)
        ports = build_ports(settings, link if live else None, google)
        hub = Hub(db, Queue(db, settings.card_ttl_minutes), ports, settings, clock)
        drive = GoogleDrive(settings, google) if live else FakeDrive()
        app.state.memory = hub.memory = Memory(db, drive, settings, clock)
        if live and (key := settings.anthropic_api_key.get_secret_value()):  # F11/F12: Sonnet
            hub.ctl.builder = Builder(
                make_client(key),
                settings.agent_model,
                settings.ui_lang,
                settings.agent_build_timeout_seconds,
            )
        if live:

            async def dialogs(query: str, limit: int) -> list[Dialog]:
                if link.client is None or not link.connected:
                    return []
                return await link.client.list_dialogs(query, limit)

            hub.ctl.dialogs = dialogs  # names of an agent's chats -> ids (exact title)
            hub.integrations = lambda: Integrations(
                telegram="ok" if link.connected else "down",
                calendar="ok" if settings.google_token_path.exists() else "down",
                stt="ok" if isinstance(hub.ingest, LiveIngest) and hub.ingest.stt else "down",
                ai="ok" if isinstance(hub.ingest, LiveIngest) and hub.ingest.runtime else "down",
            )
        await hub.rules.seed()
        await hub.load_lang()
        await hub.load_pause()
        await hub.purge_texts()
        n, lost = await hub.queue.recover(hub.now())
        if n:
            log.warning("recovered %d interrupted cards", n)
        if ingest_factory is not None:
            hub.ingest = ingest_factory(hub)
        await hub.settle_lost(lost)  # after the ingest: the errands hooks are wired by it
        app.state.hub = hub
        if isinstance(hub.ingest, ReplayIngest):
            await hub.ingest.seed()
            outbox = app.state.outbox = ReplayOutbox()  # the bot, recorded and not sent
            notifier = Notifier(outbox, settings, hub.now, hub.glasses_open)
            hub.notify, hub.notify_item = notifier.card_new, notifier.item_needs_you
        await link.start()  # an already signed-in session starts receiving right here
        loop = asyncio.create_task(hub.expiry_loop())
        bot: Bot | None = None
        poll: asyncio.Task[None] | None = None
        if live:  # Helmi bot: live mode only, and only with a token
            bot = Bot(db, settings, _owner_id)
            if bot.enabled:
                notifier = Notifier(bot, settings, hub.now, hub.glasses_open)
                hub.notify, hub.notify_item = notifier.card_new, notifier.item_needs_you
                poll = asyncio.create_task(bot.run())
        yield
        loop.cancel()
        if poll is not None:
            poll.cancel()
        if bot is not None:
            await bot.close()
        await link.close()
        if isinstance(hub.ingest, LiveIngest):
            await hub.ingest.close()
        await hub.close()
        await db.close()

    app = FastAPI(title="Helmi", lifespan=lifespan)
    app.state.settings = settings
    app.state.tg_link = link
    app.add_middleware(
        Cors204,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    register(app)
    app.include_router(build_tg_router())
    app.include_router(build_google_router(google))
    app.include_router(build_phone_router())
    app.include_router(build_phone_api_router())
    app.include_router(build_mcp_router())
    return app


app = create_app()
