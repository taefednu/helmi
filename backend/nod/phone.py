# user-facing Russian strings
"""Phone page: a web page of the backend opened in the phone browser over an HTTPS tunnel.

Sign-in: the laptop (``/m/link``, local only) shows a one-time link (QR); opening it on the phone
sets an HttpOnly session cookie. Only the sha256 of links and sessions is stored. Tokens never
reach a log line (``k=`` is redacted in gateway.RedactTokenFilter).
"""

import asyncio
import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import quote, urlsplit

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from nod.gateway import Hub, require_local
from nod.pages import page_head
from nod.phone_agents import agent_page, new_agent_page
from nod.phone_pages import (
    connections_page,
    exclusions_page,
    main_page,
    memory_page,
    privacy_page,
    telegram_page,
)
from nod.phone_text import TEXT
from nod.settings import Settings
from nod.tg_web import PasswordRequest, qr_svg

COOKIE = "helmi_phone"


def _h(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _ts(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat()


# ── public address ───────────────────────────────────────────────────────────
def public_base(s: Settings) -> str | None:
    """Tunnel address: NOD_PUBLIC_URL, else the file tools/tunnel.sh writes (read on each call)."""
    raw = s.public_url
    if not raw:
        try:
            raw = s.public_url_file.read_text()
        except OSError:
            return None
    raw = raw.strip().rstrip("/")
    return raw if raw.startswith("https://") else None


def via_public_host(request: Request) -> bool:
    base = public_base(request.app.state.settings)
    host = urlsplit(f"//{request.headers.get('host', '')}").hostname
    return base is not None and host is not None and host == urlsplit(base).hostname


def redirect_uri_for(request: Request, s: Settings) -> str:
    """Google redirect URI: the tunnel callback for a request via the tunnel, else localhost.
    Both must be registered in Google."""
    base = public_base(s)
    if base is not None and via_public_host(request):
        return f"{base}/google/callback"
    return s.google_redirect_uri


# ── links and sessions (SQLite, hashed) ──────────────────────────────────────
async def issue_link(hub: Hub) -> str:
    now = hub.now()
    await hub.db.execute("DELETE FROM phone_links WHERE expires_at <= ?", (_ts(now),))
    token = secrets.token_urlsafe(32)
    exp = now + timedelta(minutes=hub.settings.phone_link_ttl_minutes)
    await hub.db.execute("INSERT INTO phone_links VALUES (?, ?)", (_h(token), _ts(exp)))
    await hub.db.commit()
    return token


async def redeem_link(hub: Hub, token: str) -> str | None:
    """Single use: the row is deleted by the same statement that checks it. Returns a session."""
    now = hub.now()
    cur = await hub.db.execute(
        "DELETE FROM phone_links WHERE hash = ? AND expires_at > ?", (_h(token), _ts(now))
    )
    ok = cur.rowcount == 1
    await hub.db.commit()
    if not ok:
        return None
    session = secrets.token_urlsafe(32)
    exp = now + timedelta(days=hub.settings.phone_session_days)
    await hub.db.execute("DELETE FROM phone_sessions WHERE expires_at <= ?", (_ts(now),))
    await hub.db.execute("INSERT INTO phone_sessions VALUES (?, ?)", (_h(session), _ts(exp)))
    await hub.db.commit()
    return session


async def _session_ok(hub: Hub, token: str | None) -> bool:
    if not token:
        return False
    h = _h(token)
    async with hub.db.execute(
        "SELECT hash FROM phone_sessions WHERE hash = ? AND expires_at > ?", (h, _ts(hub.now()))
    ) as cur:
        row = await cur.fetchone()
    # lookup by the hash of a random secret; the final check is constant-time
    return row is not None and secrets.compare_digest(row["hash"], h)


async def require_phone(request: Request) -> None:
    if not await _session_ok(request.app.state.hub, request.cookies.get(COOKIE)):
        raise HTTPException(status_code=401)
    origin = request.headers.get("origin")  # CSRF guard: a write from another site is refused
    if (
        request.method not in ("GET", "HEAD", "OPTIONS")
        and origin is not None
        and urlsplit(origin).netloc != request.headers.get("host", "")
    ):
        raise HTTPException(status_code=403)


async def require_local_or_phone(request: Request) -> None:
    """The laptop, or a phone with a session (Google pages are opened from either)."""
    try:
        await require_local(request)
    except HTTPException:
        try:
            await require_phone(request)
        except HTTPException:
            raise HTTPException(status_code=403) from None


async def _api_get(request: Request, path: str) -> Any | None:
    """GET a /m/api route of this same app with the caller's session (the pages render from the
    public REST contract, not from the stores); None on any non-200."""
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=request.app),
        base_url=f"{request.url.scheme}://{request.headers.get('host', 'localhost')}",
        headers={"cookie": request.headers.get("cookie", "")},
    ) as c:
        resp = await c.get(path)
    return resp.json() if resp.status_code == 200 else None


async def _tg_url(request: Request) -> str | None:
    """Starts the QR login (idempotent) and waits briefly for its tg://login URL."""
    link = request.app.state.tg_link
    await link.begin_login()
    for _ in range(30):
        if link.qr_url:
            return link.qr_url
        if link.state != "login":
            return None
        await asyncio.sleep(0.1)
    return None


def build_phone_router() -> APIRouter:
    r = APIRouter()
    guarded = APIRouter(dependencies=[Depends(require_phone)])

    def lang(request: Request) -> str:
        return request.app.state.settings.ui_lang

    def note(request: Request, key: str, status: int) -> HTMLResponse:
        return HTMLResponse(
            page_head("Helmi", lang(request)) + f"<p>{TEXT[lang(request)][key]}</p>", status
        )

    def state(request: Request) -> tuple[bool, bool]:
        """Real statuses: Telegram signed in, Google token present. The scripted demo (replay)
        has neither (FakeDrive stands in): its pages show the agents and the knowledge base, not
        the first-run steps."""
        demo = request.app.state.settings.mode == "replay"
        return (
            request.app.state.tg_link.connected or demo,
            request.app.state.settings.google_token_path.exists() or demo,
        )

    @r.get("/m/link", dependencies=[Depends(require_local)])
    async def link_page(request: Request) -> HTMLResponse:  # pyright: ignore[reportUnusedFunction]
        base = public_base(request.app.state.settings)
        if base is None:
            return note(request, "link_off", 503)
        s = request.app.state.settings
        url = f"{base}/m?k={await issue_link(request.app.state.hub)}"
        hint = TEXT[lang(request)]["link_hint"].format(n=s.phone_link_ttl_minutes)
        return HTMLResponse(
            page_head("Helmi", lang(request))
            + f'<div id="qr">{qr_svg(url)}</div><p class="dim">{hint}</p>'
            f'<p><a href="{url}">{url}</a></p></body></html>'
        )

    @r.get("/m")
    async def landing(request: Request, k: str = "") -> Response:  # pyright: ignore[reportUnusedFunction]
        hub: Hub = request.app.state.hub
        if k:
            session = await redeem_link(hub, k)
            if session is None:
                return note(request, "bad_link", 403)
            resp = RedirectResponse("/m", 303)  # drops k= from the address bar
            resp.set_cookie(
                COOKIE,
                session,
                max_age=hub.settings.phone_session_days * 86400,
                httponly=True,
                secure=True,
                samesite="lax",
            )
            return resp
        if not await _session_ok(hub, request.cookies.get(COOKIE)):
            return note(request, "no_session", 401)
        memory = request.app.state.memory
        n = len(await memory.proposed_facts()) if memory else 0
        tiles = await _api_get(request, "/m/api/agents")
        return HTMLResponse(main_page(lang(request), *state(request), n, tiles))

    @guarded.get("/m/api/status")
    async def status(request: Request) -> dict[str, Any]:  # pyright: ignore[reportUnusedFunction]
        s: Settings = request.app.state.settings
        return {
            "telegram": request.app.state.tg_link.connected,
            "google": s.google_token_path.exists(),
        }

    @guarded.get("/m/agents/new")
    async def agent_new(request: Request) -> HTMLResponse:  # pyright: ignore[reportUnusedFunction]
        return HTMLResponse(new_agent_page(lang(request)))

    @guarded.get("/m/agents/{agent_id}")
    async def agent_view(request: Request, agent_id: str, new: int = 0) -> HTMLResponse:  # pyright: ignore[reportUnusedFunction]
        detail = await _api_get(request, f"/m/api/agents/{quote(agent_id, safe='')}")
        if detail is None:
            return note(request, "not_found", 404)
        return HTMLResponse(agent_page(lang(request), detail, bool(new)))

    @guarded.get("/m/connections")
    async def connections(request: Request) -> HTMLResponse:  # pyright: ignore[reportUnusedFunction]
        rules = await request.app.state.hub.rules.all()
        blocked = sum(1 for v in rules.values() if v == "block")
        return HTMLResponse(connections_page(lang(request), *state(request), blocked))

    @guarded.get("/m/memory")
    async def memory_view(request: Request) -> HTMLResponse:  # pyright: ignore[reportUnusedFunction]
        memory = request.app.state.memory
        google = state(request)[1]
        return HTMLResponse(
            memory_page(
                lang(request),
                google,
                await memory.root_id(),
                await memory.counts(),
                await memory.proposed_facts(),
                public_base(request.app.state.settings),
            )
        )

    @guarded.get("/m/telegram")
    async def telegram(request: Request) -> HTMLResponse:  # pyright: ignore[reportUnusedFunction]
        return HTMLResponse(telegram_page(lang(request), state(request)[0]))

    @guarded.get("/m/exclusions")
    async def exclusions(request: Request) -> HTMLResponse:  # pyright: ignore[reportUnusedFunction]
        return HTMLResponse(exclusions_page(lang(request)))

    @guarded.get("/m/privacy")
    async def privacy(request: Request) -> HTMLResponse:  # pyright: ignore[reportUnusedFunction]
        return HTMLResponse(
            privacy_page(lang(request), await request.app.state.hub.open_text_count())
        )

    @guarded.get("/m/api/telegram/state")
    async def tg_state(request: Request) -> dict[str, str]:  # pyright: ignore[reportUnusedFunction]
        return {"state": request.app.state.tg_link.state}

    @guarded.post("/m/api/telegram/password")
    async def tg_password(body: PasswordRequest, request: Request) -> Response:  # pyright: ignore[reportUnusedFunction]
        """2FA step of the sign-in (F1-4): the password goes to Telegram, never to a log."""
        link = request.app.state.tg_link
        if not await link.submit_password(body.password.get_secret_value()):
            return JSONResponse({"code": "bad_request", "message": "wrong password"}, 400)
        return Response(status_code=204)

    @guarded.post("/m/api/telegram/qr")
    async def tg_qr(request: Request) -> Response:  # pyright: ignore[reportUnusedFunction]
        url = await _tg_url(request)
        return JSONResponse({"url": url, "qr_svg": qr_svg(url) if url else None})

    @guarded.get("/m/telegram/open")
    async def tg_open(request: Request) -> Response:  # pyright: ignore[reportUnusedFunction]
        if request.app.state.tg_link.connected:
            return RedirectResponse("/m", 303)
        url = await _tg_url(request)
        if url is None:
            return note(request, "no_tg", 503)
        return RedirectResponse(url, 302)  # tg://login?token=...: the phone opens Telegram

    r.include_router(guarded)
    return r
