"""FastAPI application."""

import asyncio
import logging
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import FastAPI

from nod.adapters.fake import FakeCalendar, FakeTelegram
from nod.db import open_db
from nod.executor import Ports
from nod.gateway import Clock, Cors204, Hub, install_log_redaction, register
from nod.ingest import Ingest
from nod.queue import Queue
from nod.replay import ReplayIngest, load_scenario
from nod.settings import Settings, get_settings

log = logging.getLogger(__name__)


def build_ports(settings: Settings) -> Ports:
    """The one place ports are assembled.

    Phase 2: fake ports in EVERY mode. Real Telethon/Calendar adapters arrive in phase 3 and are
    chosen here by ``settings.mode``.
    """
    return Ports(telegram=FakeTelegram(), calendar=FakeCalendar())


def create_app(
    settings: Settings | None = None,
    now: Clock | None = None,
    ingest_factory: Callable[[Hub], Ingest] | None = None,
) -> FastAPI:
    """``now`` is the app clock (replay passes a fixed one); ``ingest_factory`` gets the Hub."""
    settings = settings or get_settings()
    tz = ZoneInfo(settings.timezone)
    clock: Clock = now or (lambda: datetime.now(tz))
    if settings.mode == "replay":  # fail at startup on a bad scenario; time starts at meta.now
        scenario = load_scenario(settings.replay_scenario)
        clock = now or scenario.clock()
        ingest_factory = ingest_factory or (
            lambda hub: ReplayIngest(hub, scenario, settings.replay_time_scale)
        )
    install_log_redaction()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        # replay is a scripted demo: its own throwaway DB, never the live NOD_DB_PATH
        db = await open_db(":memory:" if settings.mode == "replay" else settings.db_path)
        hub = Hub(db, Queue(db, settings.card_ttl_minutes), build_ports(settings), settings, clock)
        if n := await hub.queue.recover(hub.now()):
            log.warning("recovered %d interrupted cards", n)
        if ingest_factory is not None:
            hub.ingest = ingest_factory(hub)
        app.state.hub = hub
        loop = asyncio.create_task(hub.expiry_loop())
        yield
        loop.cancel()
        await hub.close()
        await db.close()

    app = FastAPI(title="Nod", lifespan=lifespan)
    app.state.settings = settings
    app.add_middleware(
        Cors204,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    register(app)
    return app


app = create_app()
