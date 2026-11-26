"""Phone JSON API (F16, phone-ux P5): chat exclusions and pause. Names and ids only, never texts."""

from datetime import datetime
from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from starlette.datastructures import UploadFile

from nod.adapters.ports import PortNotConnected
from nod.adapters.tg_client import Dialog
from nod.agent.runtime import AgentError
from nod.agent.spec import (
    CUSTOM_ICONS,
    AgentDraft,
    AgentSpec,
    DisplayMode,
    RuleText,
    Scope,
    Section,
)
from nod.agents import AgentDetail
from nod.chat_policy import _norm  # pyright: ignore[reportPrivateUsage]
from nod.chat_rules import Rule, keys_of
from nod.gateway import Hub
from nod.phone import require_phone
from nod.phone_text import TEXT
from nod.schemas import AgentTile, ItemState


class ChatRow(BaseModel):
    chat_id: str
    title: str
    kind: Literal["private", "group"]
    rule: Rule | None


class FileRow(BaseModel):
    id: str
    name: str
    link: str


class LangBody(BaseModel):
    lang: Literal["en", "ru"]


class RuleBody(BaseModel):
    rule: Rule
    title: str = ""


class OpenTexts(BaseModel):
    open: int


class PauseBody(BaseModel):
    paused: bool


class DraftBody(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class AgentBody(BaseModel):
    spec: AgentSpec


class AgentPatch(BaseModel):
    """Only the fields that were sent change (F12-3)."""

    model_config = ConfigDict(extra="forbid")
    instruction: str | None = Field(default=None, max_length=2000)
    rules: list[RuleText] | None = Field(default=None, max_length=10)
    display_mode: DisplayMode | None = None
    access: list[Section] | None = None
    paused: bool | None = None
    scope: Scope | None = None
    triggers: list[Literal["message", "command", "schedule"]] | None = Field(
        default=None, min_length=1
    )
    when_to_call: str | None = Field(default=None, max_length=120)


def _rule_of(d: Dialog, rules: dict[str, Rule]) -> Rule | None:
    keys = keys_of(d.chat_id, d.usernames)
    found: list[Rule] = [v for k, v in rules.items() if _norm(k) in keys]
    return "block" if "block" in found else (found[0] if found else None)  # block beats allow


RECENT_ITEMS = 10


class RecentItem(BaseModel):
    title: str
    state: ItemState
    updated_at: datetime


class AgentPageDetail(AgentDetail):
    """GET /m/api/agents/{id}: the detail plus the last errands (P3 «History of errands»)."""

    recent_items: list[RecentItem]


def build_phone_api_router() -> APIRouter:
    r = APIRouter(prefix="/m/api", dependencies=[Depends(require_phone)])

    def hub_of(request: Request) -> Hub:
        return request.app.state.hub

    @r.get("/chats")
    async def chats(request: Request, q: Annotated[str, Query()] = "") -> list[ChatRow]:
        hub = hub_of(request)
        link = request.app.state.tg_link
        if link.client is None or not link.connected:
            raise HTTPException(503, "telegram_off")
        rules = await hub.rules.all()
        found = await link.client.list_dialogs(q, hub.settings.phone_dialogs_max)
        return [  # bots, channels and service chats are never read: not offered
            ChatRow(chat_id=d.chat_id, title=d.title, kind=d.kind, rule=_rule_of(d, rules))
            for d in found
            if d.kind in ("private", "group")
        ]

    async def usernames_of(request: Request, chat_id: str) -> tuple[str, ...]:
        """The dialog's usernames (a rule may be stored under one); none when Telegram is off."""
        link = request.app.state.tg_link
        if link.client is None or not link.connected:
            return ()
        hub = hub_of(request)
        for d in await link.client.list_dialogs("", hub.settings.phone_dialogs_max):
            if d.chat_id == chat_id:
                return d.usernames
        return ()

    @r.put("/lang", status_code=204)
    async def set_lang(body: LangBody, request: Request) -> None:
        await hub_of(request).set_lang(body.lang)

    @r.put("/chats/{chat_id}/rule", status_code=204)
    async def set_rule(chat_id: str, body: RuleBody, request: Request) -> None:
        await hub_of(request).rules.set(
            chat_id, body.rule, body.title or chat_id, await usernames_of(request, chat_id)
        )

    @r.delete("/chats/{chat_id}/rule", status_code=204)
    async def clear_rule(chat_id: str, request: Request) -> None:
        await hub_of(request).rules.clear(chat_id, await usernames_of(request, chat_id))

    @r.get("/open-texts")
    async def get_open_texts(request: Request) -> OpenTexts:
        """INV-5: how many open errands and promises hold text right now."""
        return OpenTexts(open=await hub_of(request).open_text_count())

    @r.post("/open-texts")
    async def erase_open_texts(request: Request) -> OpenTexts:
        """The «Erase» button: close them all and delete their text at once (not after 48 h)."""
        hub = hub_of(request)
        await hub.close_open_texts(None, erase=True)
        return OpenTexts(open=await hub.open_text_count())

    @r.get("/pause")
    async def get_pause(request: Request) -> PauseBody:
        return PauseBody(paused=hub_of(request).agent == "paused")

    @r.put("/pause")
    async def set_pause(body: PauseBody, request: Request) -> PauseBody:
        await hub_of(request).set_agent("paused" if body.paused else "live")
        return body

    @r.post("/facts/{fact_id}/confirm", status_code=204)
    async def confirm_fact(fact_id: str, request: Request) -> None:
        """F13-4 ✓: the fact is appended to its Doc on Drive (the user's own tap, not an agent)."""
        try:
            found = await request.app.state.memory.confirm_fact(fact_id)
        except PortNotConnected:
            raise HTTPException(409, "google_off") from None
        except httpx.HTTPError:
            raise HTTPException(502, "drive_error") from None
        if not found:
            raise HTTPException(404, "no_such_fact")

    @r.post("/facts/{fact_id}/reject", status_code=204)
    async def reject_fact(fact_id: str, request: Request) -> None:
        if not await request.app.state.memory.reject_fact(fact_id):
            raise HTTPException(404, "no_such_fact")

    @r.get("/agents")
    async def agents(request: Request) -> list[AgentTile]:
        return await hub_of(request).agent_tiles()

    async def detail(hub: Hub, agent_id: str) -> AgentDetail:
        got = await hub.book.get(agent_id)
        if got is None:
            raise HTTPException(404, "no_such_agent")
        return got

    @r.get("/agents/{agent_id}")
    async def agent(agent_id: str, request: Request) -> AgentPageDetail:
        hub = hub_of(request)
        d = await detail(hub, agent_id)
        items = (await hub.items.by_agent(agent_id))[::-1][:RECENT_ITEMS]  # newest first
        return AgentPageDetail(
            **d.model_dump(),
            recent_items=[
                RecentItem(title=i.title, state=i.state, updated_at=i.updated_at) for i in items
            ],
        )

    @r.post("/agents/draft", response_model_exclude_none=True)
    async def draft(body: DraftBody, request: Request) -> AgentDraft:
        try:
            return await hub_of(request).ctl.draft(body.text)
        except AgentError as e:
            if e.code == "ai_off":
                raise HTTPException(503, "ai_off") from None
            raise HTTPException(502, "ai_error") from None

    @r.post("/agents", status_code=201)
    async def create_agent(body: AgentBody, request: Request) -> AgentDetail:
        if body.spec.icon_key not in CUSTOM_ICONS:
            raise HTTPException(422, "bad_icon")
        try:
            return await hub_of(request).ctl.create(body.spec, "phone")
        except ValueError as e:
            raise HTTPException(409 if str(e) == "name is taken" else 422, str(e)) from None

    @r.patch("/agents/{agent_id}")
    async def patch_agent(agent_id: str, body: AgentPatch, request: Request) -> AgentDetail:
        hub = hub_of(request)
        upd = {k: v for k in body.model_fields_set if (v := getattr(body, k)) is not None}
        if agent_id == "errands" and upd.get("paused"):  # its runs are not gated yet
            raise HTTPException(409, "pause_unsupported")
        if agent_id == "inbox" and "paused" in upd:  # the inbox switch is the global pause (26.11)
            await hub.set_agent("paused" if upd.pop("paused") else "live")
        if await hub.book.patch(agent_id, upd, hub.now()) is None:
            raise HTTPException(404, "no_such_agent")
        if upd.keys() & {"display_mode", "paused", "scope", "triggers"}:
            await hub.push_agents()
        return await detail(hub, agent_id)

    @r.post("/agents/{agent_id}/rollback/{history_id}")
    async def rollback(agent_id: str, history_id: str, request: Request) -> AgentDetail:
        hub = hub_of(request)
        await detail(hub, agent_id)
        if await hub.ctl.rollback(agent_id, history_id, "phone") is None:
            raise HTTPException(404, "no_such_history")
        return await detail(hub, agent_id)

    @r.delete("/agents/{agent_id}", status_code=204)
    async def delete_agent(agent_id: str, request: Request) -> None:
        hub = hub_of(request)
        if (await detail(hub, agent_id)).kind == "base":
            raise HTTPException(409, "base_agent")
        for c in await hub.queue.active():  # its open cards end unsent, a redraft in flight too
            if c.agent_id != agent_id:
                continue
            if c.status == "thinking" and (back := await hub.queue.cancel_edit(c.id, hub.now())):
                await hub.card_update(back)
                c = back
            if c.status == "pending":
                await hub.decide(c.id, "skip", c.version)
        await hub.book.delete(agent_id)
        await hub.push_agents()

    def files_error(request: Request, status: int, key: str) -> HTTPException:
        """A human phrase in the page's language: the page shows it as it is."""
        s = hub_of(request).settings
        return HTTPException(status, TEXT[s.ui_lang][key].format(n=s.upload_max_mb))

    @r.get("/files")
    async def list_files(request: Request) -> list[FileRow]:
        try:
            rows = await request.app.state.memory.list_files()
        except PortNotConnected:
            raise files_error(request, 409, "files_off") from None
        except httpx.HTTPError:
            raise files_error(request, 502, "files_err") from None
        return [FileRow(id=i, name=n, link=u) for i, n, u in rows]

    @r.post("/files")
    async def upload_files(request: Request) -> list[FileRow]:
        """P6 «Add files»: the user's own files go into Helmi Memory / Files. Bytes live in memory
        only until Drive has them; only the size and the id are logged."""
        cap = hub_of(request).settings.upload_max_mb * 1024 * 1024
        try:
            declared = int(request.headers.get("content-length", "0"))
        except ValueError:
            declared = 0
        if declared > cap:
            raise files_error(request, 413, "files_big")
        # ponytail: a body without Content-Length is parsed before the size is known (starlette
        # spools it); a browser always sends the length, a streaming reader would cap earlier
        form = await request.form()
        try:
            parts = [(f.filename, f.content_type, await f.read()) for f in form.getlist("files")
                     if isinstance(f, UploadFile)]  # fmt: skip
        finally:
            await form.close()
        if sum(len(d) for _, _, d in parts) > cap:
            raise files_error(request, 413, "files_big")
        if not parts:
            raise files_error(request, 400, "files_err")
        done: list[FileRow] = []
        try:
            for filename, mime, data in parts:
                name = (filename or "").replace("\\", "/").rsplit("/", 1)[-1][:200] or "file"
                fid, link = await request.app.state.memory.add_file(
                    name, mime or "application/octet-stream", data
                )
                done.append(FileRow(id=fid, name=name, link=link))
        except PortNotConnected:
            raise files_error(request, 409, "files_off") from None
        except httpx.HTTPError:
            raise files_error(request, 502, "files_err") from None
        return done

    return r
