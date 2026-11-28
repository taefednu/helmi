"""Sign-in from inside the Even plugin: no pairing code (docs/product/phone-in-plugin.md, 1).

``POST /api/plugin/signin`` is public (it goes through the tunnel): it makes a waiting user with
a Telegram link of its own and hands out that user's glasses token. The phone/code steps then
run on THAT user's link (``/m/api/telegram/*`` by the token), never on the owner's one that
``/api/telegram/*`` (local only) works on. Phone, code and password are not logged or kept.
"""

import time
from collections import deque

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, Response

from nod.phone import require_phone
from nod.tg_web import CodeRequest, PhoneRequest, step_result


def build_plugin_signin_router() -> APIRouter:
    r = APIRouter()
    # ponytail: one window for all callers (behind a tunnel every peer looks the same);
    # per-IP only if the tunnel hands out a client address that can be trusted
    stamps: deque[float] = deque()
    codes: deque[float] = deque()  # send_code calls, all users, last minute
    asked: dict[str, int] = {}  # user id -> send_code calls so far

    @r.post("/api/plugin/signin", status_code=201)
    async def signin(request: Request) -> Response:  # pyright: ignore[reportUnusedFunction]
        s = request.app.state.settings
        users = request.app.state.users
        now = time.monotonic()
        while stamps and now - stamps[0] >= 60:
            stamps.popleft()
        if len(stamps) >= s.plugin_signin_per_minute:
            return JSONResponse({"code": "rate_limited"}, 429)
        stamps.append(now)
        await users.purge_stale_plugin_users()  # abandoned sign-ins go before the limits count
        if not users.take_plugin_signin():  # the plugin's own daily limit, not the bot's
            return JSONResponse({"code": "full"}, 429)
        uid = await users.create_pending(None, None)
        return JSONResponse({"token": await users.issue_token(uid)}, 201)

    guarded = APIRouter(dependencies=[Depends(require_phone)])

    @guarded.post("/m/api/telegram/phone")
    async def phone(body: PhoneRequest, request: Request) -> Response:  # pyright: ignore[reportUnusedFunction]
        s, uid = request.app.state.settings, request.state.hub.user_id
        now = time.monotonic()
        while codes and now - codes[0] >= 60:
            codes.popleft()
        if asked.get(uid, 0) >= s.plugin_send_code_per_user or (
            len(codes) >= s.plugin_send_code_per_minute
        ):
            return JSONResponse({"code": "rate_limited"}, 429)
        asked[uid] = asked.get(uid, 0) + 1
        codes.append(now)
        link = request.state.hub.link
        return step_result(await link.send_code(body.phone.get_secret_value().strip()))

    @guarded.post("/m/api/telegram/code")
    async def code(body: CodeRequest, request: Request) -> Response:  # pyright: ignore[reportUnusedFunction]
        link = request.state.hub.link
        phone, code = body.phone.get_secret_value().strip(), body.code.get_secret_value().strip()
        return step_result(await link.submit_code(phone, code))

    r.include_router(guarded)
    return r
