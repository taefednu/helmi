"""Telegram sign-in page and its JSON endpoints, local machine only (same guard as /pair).

QR first (spec.md section 6); the 2FA password, if the account has one, is typed on the same
page. The password is passed to Telegram and never logged or stored.
"""

import json
from typing import Annotated, Any

import segno
from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from pydantic import BaseModel, SecretStr

from nod.adapters.telegram import TelegramLink
from nod.gateway import require_local
from nod.pages import fill, page_head
from nod.phone_text import TEXT

# Page texts are `{@key}` markers filled from phone_text.TEXT; T and E (JS) get the same texts.
_TG_BODY = """<p id="m">{@tgw_loading}</p>
<div id="steps"><ol><li>{@tgw_s1}</li>
<li>{@tgw_s2}</li><li>{@tgw_s3}</li></ol></div>
<div id="qr"></div><p id="t" class="dim"></p>
<p><a href="#" id="alt">{@tgw_alt}</a></p>
<form id="ph" hidden><p>{@tgw_phone}</p>
<input id="n" type="tel" autocomplete="off" required><button>{@tgw_send_code}</button></form>
<form id="cd" hidden><p>{@tgw_code}</p>
<input id="c" inputmode="numeric" autocomplete="off" required><button>{@tgw_sign_in}</button></form>
<p id="e"></p>
<form id="f" hidden><p>{@tgw_cloud}</p>
<input id="p" type="password" autocomplete="off" required><button>{@tgw_sign_in}</button></form>
<p id="big" class="big" hidden>{@tgw_connected}</p>
<script>
const T = {@T};
const E = {@E};
const NEW_CODE = {@NEW_CODE};
const PW_BAD = {@PW_BAD};
const $ = (id) => document.getElementById(id);
let step = "qr";  // qr | phone | code
function show() {
  $("ph").hidden = step !== "phone";
  $("cd").hidden = step !== "code";
  $("alt").hidden = step !== "qr";
  $("qr").hidden = step !== "qr";
}
async function post(path, body) {
  const r = await fetch(path, {method: "POST",
    headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
  $("e").textContent = r.status === 204 ? "" : (E[(await r.json()).message] || E.failed);
  return r.status === 204;
}
$("alt").onclick = (e) => { e.preventDefault(); step = "phone"; show(); };
$("ph").onsubmit = async (e) => {
  e.preventDefault();
  if (await post("/api/telegram/phone", {phone: $("n").value})) { step = "code"; show(); }
};
$("cd").onsubmit = async (e) => {
  e.preventDefault();
  const ok = await post("/api/telegram/code", {phone: $("n").value, code: $("c").value});
  $("c").value = "";
  if (!ok) return;
  $("n").value = "";
  step = "qr"; show(); tick();
};
async function tick() {
  let s = await (await fetch("/api/telegram/status")).json();
  if (s.state === "login" && !s.qr_svg) {
    await fetch("/api/telegram/login", {method: "POST"});
    s = await (await fetch("/api/telegram/status")).json();
  }
  $("m").textContent = T[s.state];
  $("qr").innerHTML = s.state === "login" && step === "qr" ? (s.qr_svg || "") : "";
  $("t").textContent = s.state === "login" && s.qr_svg
    ? NEW_CODE.replace("{n}", s.qr_refresh_in) : "";
  $("f").hidden = s.state !== "password";
  if (s.state !== "login") { step = "qr"; show(); }
  $("alt").hidden = s.state !== "login" || step !== "qr";
  $("steps").hidden = s.state !== "login" || step !== "qr";
  $("big").hidden = s.state !== "connected";
  if (s.state === "login" || s.state === "password") setTimeout(tick, 1000);
}
$("f").onsubmit = async (e) => {
  e.preventDefault();
  const r = await fetch("/api/telegram/password", {method: "POST",
    headers: {"Content-Type": "application/json"}, body: JSON.stringify({password: $("p").value})});
  $("p").value = "";
  if (r.status === 204) tick(); else $("m").textContent = PW_BAD;
};
show(); tick();
</script></body></html>
"""

_STATES = ("not_configured", "login", "password", "connected", "error")
_ERRORS = ("bad_phone", "wrong_code", "expired", "flood", "failed")


def tg_page(lang: str) -> str:
    x = TEXT[lang]
    js = {
        "@T": {k: x[f"tgw_st_{k}"] for k in _STATES},
        "@E": {k: x[f"tgw_e_{k}"] for k in _ERRORS},
        "@NEW_CODE": x["tgw_new_code"],
        "@PW_BAD": x["pw_bad"],
    }
    body = fill(_TG_BODY, {**x, **{k[1:]: json.dumps(v) for k, v in js.items()}})
    return page_head(f"Helmi: {x['tgw_title']}", lang) + body


def qr_svg(url: str) -> str:
    """Scalable QR: viewBox only (the page sets the size), 4-module white quiet zone."""
    return segno.make(url, error="m").svg_inline(
        scale=1, border=4, omitsize=True, dark="#000", light="#fff"
    )


class PasswordRequest(BaseModel):
    password: SecretStr


class PhoneRequest(BaseModel):
    phone: SecretStr


class CodeRequest(PhoneRequest):
    code: SecretStr


def step_result(error: str | None) -> Response:
    """204 = step done; else 400 with a short key the page turns into text."""
    if error is None:
        return Response(status_code=204)
    return JSONResponse({"code": "bad_request", "message": error}, 400)


def _link(request: Request) -> TelegramLink:
    return request.app.state.tg_link


Link = Annotated[TelegramLink, Depends(_link)]


def build_tg_router() -> APIRouter:
    r = APIRouter(dependencies=[Depends(require_local)])

    @r.get("/telegram")
    async def page(request: Request) -> HTMLResponse:  # pyright: ignore[reportUnusedFunction]
        return HTMLResponse(tg_page(request.app.state.settings.ui_lang))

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

    @r.post("/api/telegram/phone")
    async def phone(body: PhoneRequest, link: Link) -> Response:  # pyright: ignore[reportUnusedFunction]
        return step_result(await link.send_code(body.phone.get_secret_value().strip()))

    @r.post("/api/telegram/code")
    async def code(body: CodeRequest, link: Link) -> Response:  # pyright: ignore[reportUnusedFunction]
        phone, code = body.phone.get_secret_value().strip(), body.code.get_secret_value().strip()
        return step_result(await link.submit_code(phone, code))

    return r
