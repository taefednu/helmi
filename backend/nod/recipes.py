# ruff: noqa: RUF001  # Cyrillic texts of the bot card
"""F24 «Share an agent»: the recipe (a whitelist of the agent's own settings), the code, the link
and the import. A recipe holds name, character, instruction, rules, triggers, glasses view and
temper; never chats, memory, exceptions or history (F24-1). It is public by its code, so it carries
no owner name either. Importing makes an ordinary agent in the importer's own hub: the agent only
proposes and the executor sends only an approved card, whatever the instruction says (F24-3)."""

import io
import secrets
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal
from weakref import WeakKeyDictionary

import aiosqlite
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response
from PIL import Image, ImageOps
from pydantic import BaseModel, ConfigDict, Field

from nod.agent.factory import FactoryDraft, Persona, load_parts, make_persona, reroll
from nod.agent.spec import (
    NAME_MAX,
    ActionKind,
    AgentSpec,
    DisplayMode,
    PersonaHint,
    RuleText,
    Scope,
    understood_of,
)
from nod.agents import AgentDetail
from nod.users import Users

if TYPE_CHECKING:
    from nod.gateway import Hub

_T = {
    "en": {
        "card": "A friend shared an agent with you: {name}\n\n{about}\n\nIt only suggests; "
        "nothing is sent without your tap. Your chats and memory stay yours.",
        "add": "Add to Helmi",
        "gone": "This agent link no longer works.",
        "no_page": "Open Helmi on your phone to add the agent: {name}.",
    },
    "ru": {
        "card": "Друг поделился с тобой агентом: {name}\n\n{about}\n\nОн только предлагает; "
        "без твоего тапа ничего не уходит. Твои чаты и память остаются твоими.",
        "add": "Добавить в Helmi",
        "gone": "Эта ссылка на агента больше не работает.",
        "no_page": "Открой Helmi на телефоне, чтобы добавить агента: {name}.",
    },
}

CHARACTER_KEYS = (
    "postman", "negotiator", "seller", "owl", "scout", "rookie", "secretary", "archivist"
)  # fmt: skip
CHARACTERS = Path(__file__).resolve().parents[2] / "assets" / "characters" / "out"
ABOUT_MAX = 400


class RecipePayload(BaseModel):
    """The whitelist. Adding a field here is the only way something enters a recipe."""

    model_config = ConfigDict(extra="forbid")
    name: str
    icon_key: str
    instruction: str = Field(max_length=2000)
    rules: list[RuleText] = Field(default_factory=lambda: list[str](), max_length=10)
    triggers: list[Literal["message", "command", "schedule"]] = Field(min_length=1, max_length=3)
    when_to_call: str = Field(max_length=120)
    display_mode: DisplayMode = "cards"
    allowed_actions: list[ActionKind] = Field(default_factory=lambda: list[ActionKind]())
    persona: Persona | None = None


class RecipeView(RecipePayload):
    """GET /recipes/{code}: public, so the payload and the code, nothing about the owner."""

    code: str


class ShareOut(BaseModel):
    code: str
    link: str


@cache
def _green(f: Path) -> bytes:
    """The glasses PNGs are greyscale (the display makes them green); the phone has no such
    display, so the same levels are tinted with the accent #3DDC6A."""
    out = io.BytesIO()
    ImageOps.colorize(Image.open(f).convert("L"), "#000000", "#3DDC6A").save(out, "PNG")
    return out.getvalue()


def payload_of(agent: AgentDetail) -> RecipePayload:
    s = agent.spec
    return RecipePayload(
        name=s.name, icon_key=s.icon_key, instruction=s.instruction, rules=s.rules,
        triggers=s.triggers, when_to_call=s.when_to_call, display_mode=s.display_mode,
        allowed_actions=s.allowed_actions, persona=agent.persona,
    )  # fmt: skip


class Recipes:
    """The table looks across users (a code is opened by someone else), so it takes the raw
    connection like ``Users`` does."""

    def __init__(self, conn: aiosqlite.Connection, users: Users | None = None) -> None:
        self._conn = conn
        self._users = users

    async def save(self, owner: str, agent_id: str, p: RecipePayload) -> str:
        """The recipe of this agent: a second share refreshes the payload and keeps the code."""
        async with self._conn.execute(
            "SELECT code FROM agent_recipes WHERE owner_user_id=? AND agent_id=?", (owner, agent_id)
        ) as cur:
            row = await cur.fetchone()
        if row is not None:
            await self._conn.execute(
                "UPDATE agent_recipes SET payload=? WHERE code=?", (p.model_dump_json(), row[0])
            )
            await self._conn.commit()
            return str(row[0])
        code = secrets.token_urlsafe(6)
        await self._conn.execute(
            "INSERT INTO agent_recipes (code, owner_user_id, agent_id, payload, created_at) "
            "VALUES (?,?,?,?,?)",
            (code, owner, agent_id, p.model_dump_json(), datetime.now(UTC).isoformat()),
        )
        await self._conn.commit()
        return code

    async def get(self, code: str) -> RecipePayload | None:
        """What the owner's agent is NOW: a deleted agent has no recipe, an edited instruction is
        the new one (the stored payload is only the fallback of a registry without users)."""
        async with self._conn.execute(
            "SELECT owner_user_id, agent_id, payload FROM agent_recipes WHERE code=?", (code,)
        ) as cur:
            row = await cur.fetchone()
        if row is None:
            return None
        if self._users is None:
            return RecipePayload.model_validate_json(row[2])
        hub = await self._users.hub(row[0])
        agent = None if hub is None else await hub.book.get(row[1])
        return None if agent is None else payload_of(agent)

    async def forget(self, owner: str, agent_id: str) -> None:
        """The agent was deleted: its recipe link stops working for good."""
        await self._conn.execute(
            "DELETE FROM agent_recipes WHERE owner_user_id=? AND agent_id=?", (owner, agent_id)
        )
        await self._conn.commit()

    async def imported(self, code: str) -> None:
        await self._conn.execute(
            "UPDATE agent_recipes SET imports_count=imports_count+1 WHERE code=?", (code,)
        )
        await self._conn.commit()

    async def imports(self, code: str) -> int:
        async with self._conn.execute(
            "SELECT imports_count FROM agent_recipes WHERE code=?", (code,)
        ) as cur:
            row = await cur.fetchone()
        return 0 if row is None else int(row[0])


def recipes_of(users: Users) -> Recipes:
    return Recipes(users._conn, users)  # pyright: ignore[reportPrivateUsage]  # the registry's connection


# ── the bot's name, for t.me/<bot>?start=agent_<code> ───────────────────────────────────────
_BOT_NAME: WeakKeyDictionary[Users, str] = WeakKeyDictionary()


def set_bot_name(users: Users, username: str) -> None:
    _BOT_NAME[users] = username


def link_of(users: Users, public: str | None, code: str) -> str:
    """The bot link when the bot's name is known (Bot API getMe); else the import page."""
    if (name := _BOT_NAME.get(users)) is not None:
        return f"https://t.me/{name}?start=agent_{code}"
    return f"{public or ''}/m/import/{code}"


def bot_text(lang: str, key: str, **kw: Any) -> str:
    return _T["ru" if lang == "ru" else "en"][key].format(**kw)


def card_about(p: RecipePayload) -> str:
    one = " ".join(p.instruction.split())
    return one if len(one) <= ABOUT_MAX else one[: ABOUT_MAX - 1].rstrip() + "…"


# ── import ─────────────────────────────────────────────────────────────────────────────────────
class ImportBody(BaseModel):
    """The importer chooses only where the agent works: their own chats."""

    model_config = ConfigDict(extra="forbid")
    scope: Scope = Field(default_factory=Scope)


def spec_of(p: RecipePayload, scope: Scope, name: str) -> AgentSpec:
    return AgentSpec(
        name=name, icon_key=p.icon_key, scope=scope, triggers=["message"],  # pyright: ignore[reportArgumentType]  # no schedules yet
        instruction=p.instruction, rules=p.rules, allowed_actions=p.allowed_actions,
        when_to_call=p.when_to_call, display_mode=p.display_mode,
    )  # fmt: skip


class ImportDraft(BaseModel):
    """What the phone gets after an import: the draft (shown on the glasses as ``agent.draft``
    with ``origin: 'import'``), the trial run and whether the glasses are open. Nothing is created
    yet: the importer hires it with a tap on the glasses, or with «Create» when they are not on."""

    draft_id: str
    spec: AgentSpec
    persona: Persona
    trial: dict[str, Any] | None = None  # the trial run (count, examples)
    trial_error: Literal["telegram_off", "empty", "model"] | None = None
    glasses: bool


async def import_into(hub: "Hub", p: RecipePayload, scope: Scope) -> ImportDraft:
    """The recipe in the importer's hub as a factory draft (no questions) and its trial run, sent
    to the glasses; the agent is created by the tap (``create_from_draft``). Its name is free
    («name 2» when taken) and its character is one nobody of theirs wears."""
    name = p.name
    for n in range(2, 30):
        if not await hub.book.name_taken(name):
            break
        name = f"{p.name[: NAME_MAX - len(str(n)) - 1]} {n}"
    else:
        raise HTTPException(409, "name_taken")
    spec, _ = await hub.ctl.resolve(spec_of(p, scope, name))
    heroes, faces = await hub.book.taken()
    persona = p.persona or make_persona(PersonaHint(), name, heroes, faces)
    a = persona.avatar
    if (a.kind == "hero" and a.key in heroes) or (a.parts and a.parts in faces):
        persona = reroll(persona, heroes, faces, load_parts())
    draft = FactoryDraft(
        spec=spec, understood=understood_of(hub.settings.ui_lang, spec, card_about(p)),
        assumed=[], complexity="simple", questions=[], persona=persona,
    )  # fmt: skip
    res, err = await hub.ctl.try_out(spec)
    if res:
        hub.ctl.trialed.add(spec.model_dump_json())  # the phone's «Create» (factory/create)
    draft_id = await hub.ctl.offer(draft, res, err, "import")
    return ImportDraft(
        draft_id=draft_id, spec=spec, persona=persona, trial=res, trial_error=err,  # pyright: ignore[reportArgumentType]
        glasses=hub.glasses_open(),
    )  # fmt: skip


# ── public routes: no session, the code is the key ───────────────────────────────────────────
def build_recipes_router() -> APIRouter:
    r = APIRouter()

    @r.get("/m/api/recipes/{code}")
    async def view(code: str, request: Request) -> RecipeView:  # pyright: ignore[reportUnusedFunction]
        got = await recipes_of(request.app.state.users).get(code)
        if got is None:
            raise HTTPException(404, "no_such_recipe")
        return RecipeView(**got.model_dump(), code=code)

    @r.get("/m/characters/{key}.png")
    async def character(key: str, size: int = 96) -> Response:  # pyright: ignore[reportUnusedFunction]
        f = CHARACTERS / f"{key}.idle.bright.{size}.png"
        if key not in CHARACTER_KEYS or size not in (64, 96, 128) or not f.is_file():
            raise HTTPException(404)
        return Response(_green(f), media_type="image/png")

    return r
