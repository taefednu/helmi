# ruff: noqa: RUF001  # user-facing Russian strings
"""Google OAuth (Web application client): /google/start -> consent -> /google/callback.

Plain httpx against Google's endpoints (no sync google-auth flow, easy to fake in tests).
The token file lives under backend/secrets (gitignored, mode 0600). Tokens, codes and the client
secret never reach a log line or an error message.
"""

import asyncio
import base64
import hashlib
import json
import logging
import os
import secrets
import time
from typing import Any
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from nod.adapters.ports import PortNotConnected
from nod.pages import page_head
from nod.phone import redirect_uri_for, require_local_or_phone
from nod.phrases import t
from nod.settings import Settings

log = logging.getLogger(__name__)

# F8-2: exactly these three, nothing else may be requested.
SCOPES = (
    "https://www.googleapis.com/auth/calendar.events",
    "https://www.googleapis.com/auth/calendar.readonly",
    "https://www.googleapis.com/auth/drive.file",
)
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
_EARLY = 60  # seconds: refresh this long before the access token expires

DONE_PAGE = page_head("Helmi: Google") + (
    '<p class="big">Google подключён / connected ✓</p>'
    '<p class="dim">Эту страницу можно закрыть. You can close this page.</p></body></html>\n'
)


def _write_token(settings: Settings, data: dict[str, Any]) -> None:
    path = settings.google_token_path
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(data, f)
    os.chmod(tmp, 0o600)  # a leftover tmp from before keeps its old mode otherwise
    tmp.replace(path)


class GoogleTokens:
    """Reads the saved token, refreshes the access token when it is about to expire."""

    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None):
        self._s = settings
        self._transport = transport

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=self._transport, timeout=self._s.google_timeout_seconds)

    async def exchange(self, code: str, verifier: str, redirect_uri: str | None = None) -> None:
        """Authorization code -> token file."""
        data = await self._post(
            {
                "grant_type": "authorization_code",
                "code": code,
                "code_verifier": verifier,
                "redirect_uri": redirect_uri or self._s.google_redirect_uri,
            }
        )
        if not data.get("refresh_token"):  # keep the old one if Google did not repeat it
            data["refresh_token"] = self._load().get("refresh_token", "")
        self._save(data)

    async def _post(self, form: dict[str, str]) -> dict[str, Any]:
        form = {
            **form,
            "client_id": self._s.google_client_id,
            "client_secret": self._s.google_client_secret.get_secret_value(),
        }
        async with self.client() as c:
            r = await c.post(TOKEN_URL, data=form)
        if r.status_code != 200:
            log.error("google token endpoint answered %s", r.status_code)
            raise PortNotConnected(t(self._s.ui_lang, "google_off"))
        return r.json()

    def _load(self) -> dict[str, Any]:
        try:
            return json.loads(self._s.google_token_path.read_text())
        except (OSError, ValueError):
            return {}

    def _save(self, resp: dict[str, Any]) -> None:
        expires = time.time() + float(resp.get("expires_in", 3600))
        _write_token(
            self._s,
            {
                "access_token": resp["access_token"],
                "refresh_token": resp.get("refresh_token", ""),
                "expires_at": expires,
                "scope": resp.get("scope", ""),
            },
        )

    async def access_token(self, force: bool = False) -> str:
        """Raises PortNotConnected (shown on the card) when Google is not linked."""
        tok = self._load()
        if not tok.get("refresh_token") or not self._s.google_client_id:
            raise PortNotConnected(t(self._s.ui_lang, "google_off"))
        if force or tok.get("expires_at", 0) - _EARLY <= time.time():
            fresh = await self._post(
                {"grant_type": "refresh_token", "refresh_token": tok["refresh_token"]}
            )
            fresh.setdefault("refresh_token", tok["refresh_token"])
            self._save(fresh)
            tok = self._load()
        return tok["access_token"]


def _pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode()).digest()
    return verifier, base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


_background: set[asyncio.Task[None]] = set()  # strong refs: a bare task can be collected


async def _ensure_memory(request: Request) -> None:
    """F13-1: the Helmi Memory folder right after sign-in. Never fails the sign-in; it is retried
    lazily on the first memory read."""
    memory = getattr(request.app.state, "memory", None)
    if memory is None:
        return
    try:
        await memory.ensure()
    except Exception as e:
        log.warning("memory folder not created yet: %s", type(e).__name__)


def build_google_router(tokens: GoogleTokens) -> APIRouter:
    router = APIRouter(dependencies=[Depends(require_local_or_phone)])
    pending: dict[str, tuple[str, float, str]] = {}  # state -> (PKCE verifier, expires, redirect)

    def settings(request: Request) -> Settings:
        return request.app.state.settings

    @router.get("/google/start")
    async def start(request: Request) -> Response:  # pyright: ignore[reportUnusedFunction]
        s = settings(request)
        if not s.google_client_id:
            return HTMLResponse(page_head("Helmi: Google") + "<p>Google не настроен.</p>", 503)
        now = time.monotonic()
        for k in [k for k, (_, exp, _r) in pending.items() if exp <= now]:
            del pending[k]
        state = secrets.token_urlsafe(32)
        verifier, challenge = _pkce()
        redirect = redirect_uri_for(request, s)  # phone via the tunnel, else localhost
        pending[state] = (verifier, now + s.google_state_ttl_seconds, redirect)
        query = urlencode(
            {
                "client_id": s.google_client_id,
                "redirect_uri": redirect,
                "response_type": "code",
                "scope": " ".join(SCOPES),
                "access_type": "offline",
                "prompt": "consent",
                "state": state,
                "code_challenge": challenge,
                "code_challenge_method": "S256",
            }
        )
        return RedirectResponse(f"{AUTH_URL}?{query}", 302)

    @router.get("/google/callback")
    async def callback(  # pyright: ignore[reportUnusedFunction]
        request: Request, code: str = "", state: str = "", error: str = ""
    ) -> Response:
        entry = pending.pop(state, None)  # single use
        if error or not code or entry is None or entry[1] <= time.monotonic():
            return HTMLResponse(
                page_head("Helmi: Google") + "<p>Не вышло. Откройте /google/start заново.</p>", 400
            )
        try:
            await tokens.exchange(code, entry[0], entry[2])
        except (PortNotConnected, httpx.HTTPError) as e:
            log.error("google sign-in failed: %s", type(e).__name__)
            return HTMLResponse(
                page_head("Helmi: Google")
                + "<p>Google отказал. Откройте /google/start заново.</p>",
                502,
            )
        log.info("google connected")
        task = asyncio.create_task(_ensure_memory(request))
        _background.add(task)
        task.add_done_callback(_background.discard)
        return RedirectResponse("/google/done", 302)

    @router.get("/google/done")
    async def done() -> HTMLResponse:  # pyright: ignore[reportUnusedFunction]
        return HTMLResponse(DONE_PAGE)

    return router
