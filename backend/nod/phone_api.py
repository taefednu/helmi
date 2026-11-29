"""Phone JSON API (F16, phone-ux P5): chat exclusions and pause. Names and ids only, never texts."""

from datetime import date, datetime
from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from starlette.datastructures import UploadFile

from nod.adapters.ports import PortNotConnected
from nod.adapters.tg_client import Dialog
from nod.agent.factory import Persona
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
from nod.chat_rules import Effect, Mode, PrivacyRule, Rule, keys_of
from nod.factory_api import build_factory_router
from nod.first_minute import SuggestedChat, build_first_minute_router, suggested_chats
from nod.gateway import Hub
from nod.handoff import Chain
from nod.phone import public_base, require_phone, require_signed_in
from nod.phone_text import TEXT
from nod.recipes import (
    ImportBody,
    ImportDraft,
    ShareOut,
    import_into,
    link_of,
    payload_of,
    recipes_of,
)
from nod.schemas import AgentTile, ItemState, PairConfirmRequest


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


ReaderLang = Literal["ru", "en", "uz"]
READER_LANGS = ("ru", "en", "uz")


class ReaderLangsBody(BaseModel):
    langs: list[ReaderLang]  # what the user reads without translation (F33); ui_lang always counts


class ReaderLangsOut(BaseModel):
    langs: list[str]  # the effective list now
    all: list[str]  # what the page offers
    names: dict[str, str]  # each language in its own tongue
    auto: bool  # True until the user picks by hand: then it follows what they write in


class RuleBody(BaseModel):
    rule: Rule
    title: str = ""


class PrivacyRuleBody(BaseModel):
    """One rule as the phone sees it: a folder by its Telegram id, a chat by id (or @username)."""

    kind: Literal["folder", "chat"]
    tg_id: int | None = None
    chat_id: str | None = None
    effect: Effect
    title: str = ""

    def to_rule(self) -> PrivacyRule:
        ref = self.chat_id if self.kind == "chat" and self.chat_id else self.tg_id
        if ref is None or ref == "":
            raise HTTPException(422, "rule_needs_tg_id")
        return PrivacyRule(self.kind, str(ref), self.effect, self.title or str(ref))


class PrivacyBody(BaseModel):
    mode: Mode
    rules: list[PrivacyRuleBody] = Field(default_factory=lambda: [])


class FolderRow(BaseModel):
    id: int
    title: str
    chats: int


class FolderPick(BaseModel):
    id: int
    title: str


class SeenChat(BaseModel):
    chat_id: str
    title: str
    count: int
    readable: bool


class Seen(BaseModel):
    chats: list[SeenChat]
    open_texts: int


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
    triggers: list[Literal["message"]] | None = Field(default=None, min_length=1)
    when_to_call: str | None = Field(default=None, max_length=120)
    persona: Persona | None = None  # F30/F31b: "Другой" on the agent page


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
        return request.state.hub

    r.include_router(build_factory_router(hub_of))  # F30 before /agents/{agent_id}: no shadowing
    r.include_router(build_first_minute_router(hub_of))  # F29-2

    @r.get("/chats")
    async def chats(request: Request, q: Annotated[str, Query()] = "") -> list[ChatRow]:
        hub = hub_of(request)
        link = request.state.hub.link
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
        link = request.state.hub.link
        if link.client is None or not link.connected:
            return ()
        hub = hub_of(request)
        for d in await link.client.list_dialogs("", hub.settings.phone_dialogs_max):
            if d.chat_id == chat_id:
                return d.usernames
        return ()

    @r.post("/pair/confirm", status_code=204)
    async def pair_confirm(body: PairConfirmRequest, request: Request) -> None:
        """The glasses showing this code become THIS user's (INV-10), not the owner's."""
        if not await request.app.state.users.pair_confirm(hub_of(request).user_id, body.code):
            raise HTTPException(404, "bad_request")

    @r.put("/lang", status_code=204)
    async def set_lang(body: LangBody, request: Request) -> None:
        await hub_of(request).set_lang(body.lang)

    @r.get("/reader_langs")
    async def get_reader_langs(request: Request) -> ReaderLangsOut:
        hub = hub_of(request)
        got = sorted(await hub.langs.reader_langs(hub.now()))
        auto = await hub.langs.chosen() is None
        names = {c: TEXT[hub.settings.ui_lang]["lang_" + c] for c in READER_LANGS}
        return ReaderLangsOut(langs=got, all=list(READER_LANGS), names=names, auto=auto)

    @r.api_route("/reader_langs", methods=["POST", "PUT"], status_code=204)
    async def set_reader_langs(body: ReaderLangsBody, request: Request) -> None:
        await hub_of(request).langs.set_chosen(body.langs)

    @r.put("/chats/{chat_id}/rule", status_code=204)
    async def set_rule(chat_id: str, body: RuleBody, request: Request) -> None:
        await hub_of(request).rules.set(
            chat_id, body.rule, body.title or chat_id, await usernames_of(request, chat_id)
        )

    @r.delete("/chats/{chat_id}/rule", status_code=204)
    async def clear_rule(chat_id: str, request: Request) -> None:
        await hub_of(request).rules.clear(chat_id, await usernames_of(request, chat_id))

    def _privacy(hub: Hub) -> PrivacyBody:
        return PrivacyBody(
            mode=hub.rules.mode,
            rules=[
                PrivacyRuleBody(
                    kind=x.kind,
                    tg_id=int(x.ref) if x.ref.lstrip("-").isdigit() else None,
                    chat_id=x.ref if x.kind == "chat" else None,
                    effect=x.effect,
                    title=x.title,
                )
                for x in hub.rules.rules
            ],
        )

    @r.get("/privacy")
    async def get_privacy(request: Request) -> PrivacyBody:
        return _privacy(hub_of(request))

    @r.post("/privacy", status_code=204)
    async def set_privacy(body: PrivacyBody, request: Request) -> None:
        """F27-1: the whole choice; the next incoming message is judged by it."""
        await hub_of(request).set_privacy(body.mode, [x.to_rule() for x in body.rules])

    @r.get("/privacy/folders")
    async def privacy_folders(request: Request) -> list[FolderRow]:
        """The user's Telegram folders; Telegram not connected: none (the page says so)."""
        link = hub_of(request).link
        if link.client is None or not link.connected:
            return []
        return [FolderRow(id=f.id, title=f.title, chats=len(f.chat_ids))
                for f in await link.client.folders()]  # fmt: skip

    @r.get("/folders")
    async def folders(request: Request) -> list[FolderPick]:
        """The folders an agent's zone can be (id, title); Telegram not connected: none."""
        return [
            FolderPick(id=f.id, title=f.title)
            for f in await hub_of(request).rules.folder_list() or []
        ]

    @r.get("/privacy/suggested")
    async def privacy_suggested(request: Request) -> list[SuggestedChat]:
        """Onb2: the 10 busiest private chats (names and counts); Telegram off: none."""
        hub = hub_of(request)
        link = hub.link
        if link.client is None or not link.connected:
            return []
        return await suggested_chats(link.client, hub.settings)

    @r.get("/privacy/seen")
    async def privacy_seen(request: Request, day: date | None = None) -> Seen:
        """F27-4: what was read on the day, numbers only; what is switched off reads 0."""
        hub = hub_of(request)
        rows = await hub.rules.seen((day or hub.now().date()).isoformat())
        return Seen(
            chats=[SeenChat(chat_id=c, title=t, count=n, readable=ok) for c, t, n, ok in rows],
            open_texts=await hub.open_text_count(),
        )

    @r.post("/chats/{chat_id}/stop-reading", status_code=204)
    async def stop_reading(chat_id: str, request: Request) -> None:
        """F27-5: deny rule, facts of the chat erased (DB and Drive), its open cards closed."""
        hub = hub_of(request)
        title = chat_id
        if hub.link.client is not None and hub.link.connected:
            for d in await hub.link.client.list_dialogs("", hub.settings.phone_dialogs_max):
                if d.chat_id == chat_id:
                    title = d.title
        if not await hub.stop_reading(chat_id, title, await usernames_of(request, chat_id)):
            raise HTTPException(502, "drive_error")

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
            found = await request.state.hub.memory.confirm_fact(fact_id)
        except PortNotConnected:
            raise HTTPException(409, "google_off") from None
        except httpx.HTTPError:
            raise HTTPException(502, "drive_error") from None
        if not found:
            raise HTTPException(404, "no_such_fact")

    @r.post("/facts/{fact_id}/reject", status_code=204)
    async def reject_fact(fact_id: str, request: Request) -> None:
        if not await request.state.hub.memory.reject_fact(fact_id):
            raise HTTPException(404, "no_such_fact")

    @r.get("/chains/{chain_id}")
    async def get_chain(chain_id: str, request: Request) -> Chain:
        """F23 «Цепочка дела»: steps with the agent, what it did and the receipt; no texts."""
        got = await hub_of(request).handoffs.chain(chain_id)
        if got is None:
            raise HTTPException(404, "unknown_chain")
        return got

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

    @r.post(
        "/agents/draft",
        response_model_exclude_none=True,
        dependencies=[Depends(require_signed_in)],
    )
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
        hub = hub_of(request)
        if not hub.ctl.was_tried(body.spec):  # F30-4: the same policy as /agents/factory/create
            raise HTTPException(409, "trial_required")
        try:
            return await hub.ctl.create(body.spec, "phone")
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
        before = await hub.book.get(agent_id)
        if await hub.book.patch(agent_id, upd, hub.now()) is None:
            raise HTTPException(404, "no_such_agent")
        after = await hub.book.get(agent_id)
        if (
            before
            and after
            and (before.spec.instruction, before.spec.rules)
            != (
                after.spec.instruction,
                after.spec.rules,
            )
        ):  # the pending card follows the new text, as after a voice edit
            await hub.ctl.changed(agent_id, None, None)
        if upd.keys() & {"display_mode", "paused", "scope", "triggers", "persona"}:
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
        await recipes_of(request.app.state.users).forget(hub.user_id, agent_id)
        await hub.push_agents()

    @r.post("/agents/{agent_id}/share")
    async def share_agent(agent_id: str, request: Request) -> ShareOut:
        """F24: the recipe of one of the user's own agents (settings only) and its link."""
        d = await detail(hub_of(request), agent_id)
        if d.kind == "base":
            raise HTTPException(409, "base_agent")
        users = request.app.state.users
        code = await recipes_of(users).save(hub_of(request).user_id, agent_id, payload_of(d))
        return ShareOut(
            code=code, link=link_of(users, public_base(request.app.state.settings), code)
        )

    @r.post("/recipes/{code}/import", status_code=201)
    async def import_recipe(code: str, body: ImportBody, request: Request) -> ImportDraft:
        rec = recipes_of(request.app.state.users)
        p = await rec.get(code)
        if p is None:
            raise HTTPException(404, "no_such_recipe")
        made = await import_into(hub_of(request), p, body.scope)
        await rec.imported(code)
        return made

    def files_error(request: Request, status: int, key: str) -> HTTPException:
        """A human phrase in the page's language: the page shows it as it is."""
        s = hub_of(request).settings
        return HTTPException(status, TEXT[s.ui_lang][key].format(n=s.upload_max_mb))

    def drive_off(request: Request) -> HTTPException:
        """Drive said no: «connect Google» is wrong when Google is connected (Drive API off)."""
        key = "files_drive" if hub_of(request).google_connected() else "files_off"
        return files_error(request, 409, key)

    @r.post("/memory/ensure", status_code=204)
    async def ensure_memory(request: Request) -> None:
        """P6 «Create the Drive folder»: the same ensure() as right after the Google sign-in."""
        try:
            await request.state.hub.memory.ensure()
        except PortNotConnected:
            raise drive_off(request) from None
        except httpx.HTTPError:
            raise files_error(request, 502, "mem_create_err") from None

    @r.get("/files")
    async def list_files(request: Request) -> list[FileRow]:
        try:
            rows = await request.state.hub.memory.list_files()
        except PortNotConnected:
            raise drive_off(request) from None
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
                fid, link = await request.state.hub.memory.add_file(
                    name, mime or "application/octet-stream", data
                )
                done.append(FileRow(id=fid, name=name, link=link))
        except PortNotConnected:
            raise drive_off(request) from None
        except httpx.HTTPError:
            raise files_error(request, 502, "files_err") from None
        return done

    return r
