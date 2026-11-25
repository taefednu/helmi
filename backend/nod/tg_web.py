"""Telegram sign-in page and its JSON endpoints, local machine only (same guard as /pair).

QR first (spec.md section 6); the 2FA password, if the account has one, is typed on the same
page. The password is passed to Telegram and never logged or stored.
"""

from typing import Annotated, Any

import segno
from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from pydantic import BaseModel, SecretStr

from nod.adapters.telegram import TelegramLink
from nod.gateway import require_local

TG_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Nod: connect Telegram</title>
<style>body{font-family:sans-serif;max-width:24rem;margin:3rem auto;text-align:center}
#qr svg{display:block;width:300px;height:300px;margin:1rem auto;background:#fff}
input{font-size:1.2rem}button{font-size:1.2rem;margin-top:1rem}
</style></head><body><h1>Nod</h1><p id="m">Loading...</p><div id="qr"></div><p id="t"></p>
<form id="f" hidden><p>Your account has a cloud password. Enter it:</p>
<input id="p" type="password" autocomplete="off" required><br><button>Sign in</button></form>
<script>
const T = {
  not_configured: "Telegram is not configured. Set the Telegram app keys in the backend settings.",
  login: "In Telegram open Settings, Devices, Link Desktop Device, and scan this code.",
  password: "Almost done.", connected: "Telegram is connected. You can close this page.",
  error: "Could not connect to Telegram. Reload this page to try again."};
const $ = (id) => document.getElementById(id);
async function tick() {
  let s = await (await fetch("/api/telegram/status")).json();
  if (s.state === "login" && !s.qr_svg) {
    await fetch("/api/telegram/login", {method: "POST"});
    s = await (await fetch("/api/telegram/status")).json();
  }
  $("m").textContent = T[s.state];
  $("qr").innerHTML = s.state === "login" ? (s.qr_svg || "") : "";
  $("t").textContent = s.state === "login" && s.qr_svg ? `New code in ${s.qr_refresh_in} s` : "";
  $("f").hidden = s.state !== "password";
  if (s.state === "login" || s.state === "password") setTimeout(tick, 1000);
}
$("f").onsubmit = async (e) => {
  e.preventDefault();
  const r = await fetch("/api/telegram/password", {method: "POST",
    headers: {"Content-Type": "application/json"}, body: JSON.stringify({password: $("p").value})});
  $("p").value = "";
  if (r.status === 204) tick(); else $("m").textContent = "Wrong password. Try again.";
};
tick();
</script></body></html>
"""


def qr_svg(url: str) -> str:
    """Scalable QR: viewBox only (the page sets the size), 4-module white quiet zone."""
    return segno.make(url, error="m").svg_inline(
        scale=1, border=4, omitsize=True, dark="#000", light="#fff"
    )


class PasswordRequest(BaseModel):
    password: SecretStr


def _link(request: Request) -> TelegramLink:
    return request.app.state.tg_link


Link = Annotated[TelegramLink, Depends(_link)]


def build_tg_router() -> APIRouter:
    r = APIRouter(dependencies=[Depends(require_local)])

    @r.get("/telegram")
    async def page() -> HTMLResponse:  # pyright: ignore[reportUnusedFunction]
        return HTMLResponse(TG_PAGE)

    @r.get("/api/telegram/status")
    async def status(link: Link) -> dict[str, Any]:  # pyright: ignore[reportUnusedFunction]
        qr = link.qr_url if link.state == "login" else None
        return {
            "state": link.state,
            "qr_svg": qr_svg(qr) if qr else None,
            "qr_refresh_in": link.qr_refresh_in() if qr else None,
        }

    @r.post("/api/telegram/login")
    async def login(link: Link) -> Response:  # pyright: ignore[reportUnusedFunction]
        await link.begin_login()
        return Response(status_code=202)

    @r.post("/api/telegram/password")
    async def password(body: PasswordRequest, link: Link) -> Response:  # pyright: ignore[reportUnusedFunction]
        if not await link.submit_password(body.password.get_secret_value()):
            return JSONResponse({"code": "bad_request", "message": "wrong password"}, 400)
        return Response(status_code=204)

    return r
