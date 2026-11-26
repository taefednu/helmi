# ruff: noqa: RUF001  # user-facing Russian strings
"""Phone page: a web page of the backend opened in the phone browser over an HTTPS tunnel.

Sign-in: the laptop (``/m/link``, local only) shows a one-time link (QR); opening it on the phone
sets an HttpOnly session cookie. Only the sha256 of links and sessions is stored. Tokens never
reach a log line (``k=`` is redacted in gateway.RedactTokenFilter).
"""

import asyncio
import hashlib
import json
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from nod.gateway import Hub, require_local
from nod.pages import page_head
from nod.settings import Settings
from nod.tg_web import qr_svg

COOKIE = "helmi_phone"

TEXT = {
    "en": {
        "tg": "Telegram",
        "google": "Google",
        "open_tg": "Open Telegram and allow",
        "show_qr": "Show QR",
        "google_btn": "Connect Google",
        "no_tg": "Telegram is not available right now.",
        "link_off": "No tunnel address. Start tools/tunnel.sh first.",
        "link_hint": "Scan with the phone or open the link there. Valid for {n} min, once.",
        "bad_link": "This link is used or expired. Get a new one on the laptop: /m/link.",
        "no_session": "Open the link from the laptop page /m/link.",
    },
    "ru": {
        "tg": "Telegram",
        "google": "Google",
        "open_tg": "Открыть Telegram и разрешить",
        "show_qr": "Показать QR",
        "google_btn": "Подключить Google",
        "no_tg": "Telegram сейчас недоступен.",
        "link_off": "Нет адреса туннеля. Сначала запусти tools/tunnel.sh.",
        "link_hint": "Отсканируй телефоном или открой ссылку там. Действует {n} мин, один раз.",
        "bad_link": "Ссылка уже использована или истекла. Новая на ноутбуке: /m/link.",
        "no_session": "Открой ссылку со страницы ноутбука /m/link.",
    },
}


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


async def require_local_or_phone(request: Request) -> None:
    """The laptop, or a phone with a session (Google pages are opened from either)."""
    try:
        await require_local(request)
    except HTTPException:
        try:
            await require_phone(request)
        except HTTPException:
            raise HTTPException(status_code=403) from None


# ── page ─────────────────────────────────────────────────────────────────────
def _page(lang: str) -> str:
    x = TEXT[lang]
    return (
        page_head("Helmi")
        + f"""<p>{x["tg"]} <span id="tg">○</span> · {x["google"]} <span id="gg">○</span></p>
<p><button id="otg">{x["open_tg"]}</button></p>
<p><a href="#" id="qr_a">{x["show_qr"]}</a></p><div id="qr"></div><p id="e" class="dim"></p>
<p><button id="ogg">{x["google_btn"]}</button></p>
<script>
const NO_TG = {json.dumps(x["no_tg"])};
const $ = (id) => document.getElementById(id);
$("otg").onclick = () => {{ location.href = "/m/telegram/open"; }};
$("ogg").onclick = () => {{ location.href = "/google/start"; }};
$("qr_a").onclick = async (e) => {{
  e.preventDefault();
  const r = await fetch("/m/api/telegram/qr", {{method: "POST"}});
  const j = r.ok ? await r.json() : {{}};
  $("qr").innerHTML = j.qr_svg || ""; $("e").textContent = j.qr_svg ? "" : NO_TG;
}};
async function tick() {{
  const r = await fetch("/m/api/status");
  if (r.ok) {{
    const s = await r.json();
    $("tg").textContent = s.telegram ? "●" : "○"; $("gg").textContent = s.google ? "●" : "○";
  }}
  setTimeout(tick, 2000);
}}
tick();
</script></body></html>
"""
    )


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
        return HTMLResponse(page_head("Helmi") + f"<p>{TEXT[lang(request)][key]}</p>", status)

    @r.get("/m/link", dependencies=[Depends(require_local)])
    async def link_page(request: Request) -> HTMLResponse:  # pyright: ignore[reportUnusedFunction]
        base = public_base(request.app.state.settings)
        if base is None:
            return note(request, "link_off", 503)
        s = request.app.state.settings
        url = f"{base}/m?k={await issue_link(request.app.state.hub)}"
        hint = TEXT[lang(request)]["link_hint"].format(n=s.phone_link_ttl_minutes)
        return HTMLResponse(
            page_head("Helmi") + f'<div id="qr">{qr_svg(url)}</div><p class="dim">{hint}</p>'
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
        return HTMLResponse(_page(lang(request)))

    @guarded.get("/m/api/status")
    async def status(request: Request) -> dict[str, Any]:  # pyright: ignore[reportUnusedFunction]
        s: Settings = request.app.state.settings
        return {
            "telegram": request.app.state.tg_link.connected,
            "google": s.google_token_path.exists(),
        }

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
