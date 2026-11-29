# user-facing Russian strings
"""Phone page: a web page of the backend opened in the phone browser over an HTTPS tunnel.

Sign-in: the laptop (``/m/link``, local only) shows a one-time link (QR); opening it on the phone
sets an HttpOnly session cookie. Only the sha256 of links and sessions is stored. Tokens never
reach a log line (``k=`` is redacted in gateway.RedactTokenFilter).
"""

import asyncio
import re
from html import escape
from typing import Annotated, Any
from urllib.parse import quote, urlsplit

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from nod.db import OWNER_ID
from nod.gateway import (
    Hub,
    _bearer,  # pyright: ignore[reportPrivateUsage]
    require_local,
)
from nod.langs import accept_lang
from nod.pages import phone_head
from nod.phone_agents import agent_page, new_agent_page
from nod.phone_pages import (
    back_link,
    connections_page,
    exclusions_page,
    main_page,
    memory_page,
    onboarding_page,
    privacy_page,
    seen_page,
    telegram_page,
)
from nod.phone_pages_c import chain_page, import_page, share_page
from nod.phone_text import TEXT
from nod.recipes import build_recipes_router
from nod.settings import Settings
from nod.tg_web import PasswordRequest, qr_svg
from nod.users import sha256_hex

COOKIE = "helmi_phone"
# where a sign-in link may send on: F24 bot button, Google sign-in opened from the plugin
_NEXT = re.compile(r"/m/import/[\w-]+|/google/start")


def same_origin(request: Request) -> bool:
    """A write that came from our own page: browsers put the page's Origin on every POST, and a
    form on another site cannot choose it."""
    origin = request.headers.get("origin")
    return origin is not None and urlsplit(origin).netloc == request.headers.get("host", "")


async def account_label(hub: Hub) -> str:
    """Who this Helmi account is, for a confirm page: the Telegram name, else the id."""
    if hub.link.connected and hub.link.client is not None:
        try:
            async with asyncio.timeout(3):  # a stuck Telegram call must not hang the page
                username, names = await hub.link.client.my_profile()
        except Exception:  # TimeoutError included
            return hub.user_id
        if username or names:
            return f"@{username}" if username else names[0]
    return hub.user_id


_h = sha256_hex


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


async def phone_hub(request: Request) -> Hub | None:
    """The user's hub from the glasses token (``Authorization: Bearer``, how the Even plugin shows
    these pages) or, without that header, from the session cookie."""
    users = request.app.state.users
    auth = request.headers.get("authorization")
    if auth is not None:
        if request.app.state.settings.mode != "live":
            try:  # mock/replay map every token to the owner: only the laptop may show it
                await require_local(request)
            except HTTPException:
                return None
        return await users.hub_for_token(_bearer(auth))
    return await users.hub_for_session(request.cookies.get(COOKIE))


async def require_phone(request: Request) -> None:
    """``request.state.hub`` is the caller's hub (F25)."""
    hub = await phone_hub(request)
    if hub is None:
        raise HTTPException(status_code=401)
    request.state.hub = hub
    origin = request.headers.get("origin")  # CSRF guard: a write from another site is refused
    if (
        "authorization" not in request.headers  # a foreign site cannot set Authorization
        and request.method not in ("GET", "HEAD", "OPTIONS")
        and origin is not None
        and urlsplit(origin).netloc != request.headers.get("host", "")
    ):
        raise HTTPException(status_code=403)


async def require_signed_in(request: Request) -> None:
    """Routes that call the model: a waiting plugin user (no Telegram yet) has not earned tokens."""
    users = getattr(request.app.state, "users", None)
    if users is None:  # a one-hub app (no user store) has no plugin sign-ins to hold back
        return
    u = await users.get(request.state.hub.user_id)
    if u is not None and u.pending and u.tg_user_id is None:
        raise HTTPException(status_code=403, detail="signin_required")


async def require_local_or_phone(request: Request) -> None:
    """The laptop, or a phone with a session (Google pages are opened from either). Whoever
    shows a session or token is that user, also from the laptop: the credential comes first."""
    if request.headers.get("authorization") or request.cookies.get(COOKIE):
        try:
            await require_phone(request)
            return
        except HTTPException:
            pass
    try:
        await require_local(request)
    except HTTPException:
        raise HTTPException(status_code=403) from None
    request.state.hub = await request.app.state.users.hub(OWNER_ID)  # the laptop is the owner's


async def _api_get(request: Request, path: str) -> Any | None:
    """GET a /m/api route of this same app with the caller's session (the pages render from the
    public REST contract, not from the stores); None on any non-200."""
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=request.app),
        base_url=f"{request.url.scheme}://{request.headers.get('host', 'localhost')}",
        headers={k: v for k in ("cookie", "authorization") if (v := request.headers.get(k))},
    ) as c:
        resp = await c.get(path)
    return resp.json() if resp.status_code == 200 else None


async def _tg_url(request: Request) -> str | None:
    """Starts the QR login (idempotent) and waits briefly for its tg://login URL."""
    link = request.state.hub.link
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
        hub: Hub | None = getattr(request.state, "hub", None)
        if not (hub and hub.lang_manual):  # F33: until picked by hand, the browser decides
            if (by_browser := accept_lang(request.headers.get("accept-language"))) is not None:
                return by_browser
        return (hub.settings if hub else request.app.state.settings).ui_lang

    def note(request: Request, key: str, status: int) -> HTMLResponse:
        return HTMLResponse(
            phone_head("Helmi", lang(request))
            + back_link(lang(request), "/m", "home_link")
            + f"<p>{TEXT[lang(request)][key]}</p></body></html>",
            status,
        )

    def state(request: Request) -> tuple[bool, bool]:
        """Real statuses: Telegram signed in, Google token present. The scripted demo (replay)
        has neither (FakeDrive stands in): its pages show the agents and the knowledge base, not
        the first-run steps."""
        hub: Hub = request.state.hub
        demo = hub.settings.mode == "replay"
        return (hub.link.connected or demo, hub.google_connected() or demo)

    @r.get("/m/link", dependencies=[Depends(require_local)])
    async def link_page(request: Request) -> HTMLResponse:  # pyright: ignore[reportUnusedFunction]
        # no tunnel: the laptop's own address (this page is local-only, the phone is the laptop)
        base = public_base(request.app.state.settings) or str(request.base_url).rstrip("/")
        s = request.app.state.settings
        # the laptop page is the owner's; another user gets their link from the bot
        url = f"{base}/m?k={await request.app.state.users.issue_link(OWNER_ID)}"
        hint = TEXT[lang(request)]["link_hint"].format(n=s.phone_link_ttl_minutes)
        return HTMLResponse(
            phone_head("Helmi", lang(request))
            + back_link(lang(request), "/m", "home_link")
            + f'<div id="qr">{qr_svg(url)}</div><p class="dim">{hint}</p>'
            f'<p><a href="{url}">{url}</a></p></body></html>'
        )

    @r.get("/m/import/{code}")
    async def import_view(request: Request, code: str) -> HTMLResponse:  # pyright: ignore[reportUnusedFunction]
        """Public by the code; adding needs a session (the bot's button brings one)."""
        hub = await phone_hub(request)
        request.state.hub = hub
        recipe = await _api_get(request, f"/m/api/recipes/{quote(code, safe='')}")
        return HTMLResponse(
            import_page(lang(request), code, recipe, hub is not None), 200 if recipe else 404
        )

    async def signed_in(request: Request, k: str, nxt: str) -> Response:
        session = await request.app.state.users.redeem_link(k)
        if session is None:
            return note(request, "bad_link", 403)
        # drops k= from the address bar; ``next`` only to a page of ours
        resp = RedirectResponse(nxt if _NEXT.fullmatch(nxt) else "/m", 303)
        resp.set_cookie(
            COOKIE,
            session,
            max_age=request.app.state.settings.phone_session_days * 86400,
            httponly=True,
            secure=True,
            samesite="lax",
        )
        return resp

    async def replace_confirm(request: Request, k: str, nxt: str, mine: Hub) -> Response:
        """The browser already holds another user's session: a link must not swap it silently."""
        x = TEXT[lang(request)]
        action = f"/m/link/confirm?k={quote(k, safe='')}&next={quote(nxt, safe='')}"
        who = escape(await account_label(mine))
        return HTMLResponse(
            phone_head("Helmi", lang(request)) + f"<p>{x['link_replace'].format(who=who)}</p>"
            f'<form method="post" action="{action}"><button>{x["link_replace_btn"]}</button></form>'
            "</body></html>"
        )

    @r.post("/m/link/confirm")
    async def link_confirm(  # pyright: ignore[reportUnusedFunction]
        request: Request, k: str = "", nxt: Annotated[str, Query(alias="next")] = ""
    ) -> Response:
        if not same_origin(request):  # a form on another site cannot send ours
            return note(request, "bad_link", 403)
        return await signed_in(request, k, nxt)

    @r.get("/m")
    async def landing(  # pyright: ignore[reportUnusedFunction]
        request: Request, k: str = "", nxt: Annotated[str, Query(alias="next")] = ""
    ) -> Response:
        if k:
            users = request.app.state.users
            mine = await phone_hub(request)
            theirs = await users.peek_link(k)
            if mine is not None and theirs is not None and mine.user_id != theirs:
                return await replace_confirm(request, k, nxt, mine)
            return await signed_in(request, k, nxt)
        hub = await phone_hub(request)
        if hub is None:
            return note(request, "no_session", 401)
        request.state.hub = hub
        memory = hub.memory
        n = len(await memory.proposed_facts()) if memory else 0
        tiles = await _api_get(request, "/m/api/agents")
        return HTMLResponse(main_page(lang(request), *state(request), n, tiles))

    @guarded.get("/m/api/status")
    async def status(request: Request) -> dict[str, Any]:  # pyright: ignore[reportUnusedFunction]
        hub: Hub = request.state.hub
        return {"telegram": hub.link.connected, "google": hub.google_connected()}

    @guarded.get("/m/agents/new")
    async def agent_new(request: Request) -> HTMLResponse:  # pyright: ignore[reportUnusedFunction]
        return HTMLResponse(new_agent_page(lang(request)))

    @guarded.get("/m/agents/{agent_id}")
    async def agent_view(request: Request, agent_id: str, new: int = 0) -> HTMLResponse:  # pyright: ignore[reportUnusedFunction]
        detail = await _api_get(request, f"/m/api/agents/{quote(agent_id, safe='')}")
        if detail is None:
            return note(request, "not_found", 404)
        return HTMLResponse(agent_page(lang(request), detail, bool(new)))

    @guarded.get("/m/share/{agent_id}")
    async def share(request: Request, agent_id: str) -> HTMLResponse:  # pyright: ignore[reportUnusedFunction]
        detail = await _api_get(request, f"/m/api/agents/{quote(agent_id, safe='')}")
        if detail is None:
            return note(request, "not_found", 404)
        return HTMLResponse(share_page(lang(request), detail))

    @guarded.get("/m/chain/{chain_id}")
    async def chain(request: Request, chain_id: str) -> HTMLResponse:  # pyright: ignore[reportUnusedFunction]
        hub: Hub = request.state.hub
        got = await _api_get(request, f"/m/api/chains/{quote(chain_id, safe='')}")
        title, texts = "", dict[str, str]()
        if got is not None:
            item = await hub.items.get(got["item_id"])
            title = item.title if item else ""
            for st in got["steps"]:
                if rid := st.get("receipt_id"):
                    rc = await hub.receipts.get(rid)
                    if rc is not None:
                        texts[rid] = rc.text
        return HTMLResponse(chain_page(lang(request), got, title, texts), 200 if got else 404)

    @guarded.get("/m/connections")
    async def connections(request: Request) -> HTMLResponse:  # pyright: ignore[reportUnusedFunction]
        rules = await request.state.hub.rules.all()
        blocked = sum(1 for v in rules.values() if v == "block")
        tg, google = state(request)
        hub: Hub = request.state.hub
        mail = google and (
            hub.settings.mode == "replay" or (hub.google is not None and hub.google.gmail_granted())
        )
        return HTMLResponse(connections_page(lang(request), tg, google, blocked, gmail=mail))

    @guarded.get("/m/memory")
    async def memory_view(request: Request) -> HTMLResponse:  # pyright: ignore[reportUnusedFunction]
        memory = request.state.hub.memory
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
        return HTMLResponse(privacy_page(lang(request), await request.state.hub.open_text_count()))

    @guarded.get("/m/onboarding")
    @guarded.get("/m/onboarding/{step}")
    async def onboarding(request: Request, step: int | None = None) -> HTMLResponse:  # pyright: ignore[reportUnusedFunction]
        return HTMLResponse(
            onboarding_page(lang(request), step or 1, state(request)[0], resume=step is None)
        )

    @guarded.get("/m/seen")
    async def seen(request: Request) -> HTMLResponse:  # pyright: ignore[reportUnusedFunction]
        return HTMLResponse(seen_page(lang(request)))

    @guarded.get("/m/api/google/link")
    async def google_link(request: Request) -> Response:  # pyright: ignore[reportUnusedFunction]
        """The plugin opens Google in the system browser, which has no Authorization header:
        a one-time sign-in link of this user that lands on /google/start."""
        hub: Hub = request.state.hub
        base = public_base(request.app.state.settings) or str(request.base_url).rstrip("/")
        k = await request.app.state.users.issue_link(hub.user_id)
        return JSONResponse({"url": f"{base}/m?k={k}&next=/google/start"})

    @guarded.get("/m/api/telegram/state")
    async def tg_state(request: Request) -> dict[str, str]:  # pyright: ignore[reportUnusedFunction]
        return {"state": request.state.hub.link.state}

    @guarded.post("/m/api/telegram/password")
    async def tg_password(body: PasswordRequest, request: Request) -> Response:  # pyright: ignore[reportUnusedFunction]
        """2FA step of the sign-in (F1-4): the password goes to Telegram, never to a log."""
        link = request.state.hub.link
        if not await link.submit_password(body.password.get_secret_value()):
            return JSONResponse({"code": "bad_request", "message": "wrong password"}, 400)
        return Response(status_code=204)

    @guarded.post("/m/api/telegram/qr")
    async def tg_qr(request: Request) -> Response:  # pyright: ignore[reportUnusedFunction]
        url = await _tg_url(request)
        return JSONResponse({"url": url, "qr_svg": qr_svg(url) if url else None})

    @guarded.get("/m/telegram/open")
    async def tg_open(request: Request) -> Response:  # pyright: ignore[reportUnusedFunction]
        if request.state.hub.link.connected:
            return RedirectResponse("/m", 303)
        url = await _tg_url(request)
        if url is None:
            return note(request, "no_tg", 503)
        return RedirectResponse(url, 302)  # tg://login?token=...: the phone opens Telegram

    r.include_router(build_recipes_router())
    r.include_router(guarded)
    return r
