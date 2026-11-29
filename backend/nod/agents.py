# ruff: noqa: RUF001  # Cyrillic phrases of the agent
"""Agents as data (F11, F12): create, edit with history, roll back, delete, route.

One table ``agents`` (base agents ``inbox`` and ``errands`` are seeded by ``AgentStore``). Only
the agent's own instruction and the user's rules are stored here, never a correspondent's text
(INV-5). Time comes in as an aware ``now``.
"""

import json
import re
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any, Literal, get_args

import aiosqlite
from pydantic import BaseModel
from ulid import ULID

from nod.agent.factory import Persona, load_parts, reroll
from nod.agent.spec import AgentSpec, Scope, Section, Temper
from nod.db import UserDb
from nod.memory import DEFAULT_ACCESS
from nod.phrases import t

Source = Literal["glasses", "phone"]
SUMMARY_MAX = 46
_BASE_ACTIONS = ["reply", "fact"]
PERSONA_KEY = "persona:"


def _sections(chosen: Sequence[str]) -> list[str]:
    """Memory sections in the canonical order; ``about`` is never given to an agent that reads
    correspondents' text (prompt injection could leak it), so it is not stored."""
    return [s for s in get_args(Section) if s in chosen and s != "about"]


# F30-5: how an agent talks about itself on the glasses (toasts, «hands this to you»). ``business``
# is the plain phrase of phrases.py. Never used for a text written on the user's behalf.
_TEMPER = {
    "en": {
        "friendly": {
            "rolled_back": "All back as it was :)",
            "instruction_changed": "Got it, new instructions!",
            "rules_changed": "Got it, rules updated!",
            "call_line": "Hey, this one is for you!",
        },
        "grumpy": {
            "rolled_back": "Fine, reverted.",
            "instruction_changed": "Changed. Happy now?",
            "rules_changed": "Rules changed. Again.",
            "call_line": "Your turn. Don't look at me.",
        },
    },
    "ru": {
        "friendly": {
            "rolled_back": "Всё как было :)",
            "instruction_changed": "Понял, новая инструкция!",
            "rules_changed": "Понял, правила обновил!",
            "call_line": "Эй, это для тебя!",
        },
        "grumpy": {
            "rolled_back": "Ладно, вернул.",
            "instruction_changed": "Поменял. Доволен?",
            "rules_changed": "Правила поменял. Опять.",
            "call_line": "Твоя очередь. Не смотри на меня.",
        },
    },
}


def temper_say(lang: str, key: str, temper: Temper) -> str:
    """The agent's own phrase for the glasses, in its temper (F30-5)."""
    return _TEMPER[lang].get(temper, {}).get(key) or t(lang, key)


_BASE_TRIGGERS = {"inbox": ["message"], "errands": ["command"]}


def _ts(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat()


class Before(BaseModel):
    instruction: str
    rules: list[str]


class HistoryEntry(BaseModel):
    id: str
    at: datetime
    source: Source
    summary: str
    before: Before
    after: Before


class AgentDetail(BaseModel):
    id: str
    name: str
    icon_key: str
    kind: Literal["base", "custom"]
    created_via: str
    created_at: datetime
    enabled: bool
    paused: bool
    spec: AgentSpec
    history: list[HistoryEntry]
    persona: Persona | None = None  # F30/F31b; stored in prefs (``persona:<id>``), not on the spec


class AgentBrief(BaseModel):
    """What triage sees of a custom agent: its name and when it applies. No chat text."""

    id: str
    name: str
    about: str


def _hist(r: aiosqlite.Row) -> HistoryEntry:
    return HistoryEntry(
        id=r["id"], at=r["at"], source=r["source"], summary=r["summary"],
        before=Before.model_validate_json(r["before"]),
        after=Before.model_validate_json(r["after"]),
    )  # fmt: skip


class AgentBook:
    def __init__(self, db: UserDb, lang: Literal["en", "ru"]) -> None:
        self._db, self._lang = db, lang

    def set_lang(self, lang: Literal["en", "ru"]) -> None:
        self._lang = lang

    # ── reads ────────────────────────────────────────────────────────────
    def _spec(self, r: aiosqlite.Row) -> AgentSpec:
        base = r["kind"] == "base"
        access = json.loads(r["access_sections"]) if r["access_sections"] else None
        return AgentSpec.model_validate(
            {
                "name": r["name"], "icon_key": r["icon_key"],
                "scope": json.loads(r["scope"]) if r["scope"] else Scope().model_dump(),
                "triggers": json.loads(r["triggers"]) if r["triggers"]
                else _BASE_TRIGGERS.get(r["id"], ["message"]),
                "instruction": r["instruction"], "rules": json.loads(r["rules"]),
                "allowed_actions": json.loads(r["allowed_actions"]) if r["allowed_actions"]
                else (_BASE_ACTIONS if base else []),
                "when_to_call": r["when_to_call"] or "", "display_mode": r["display_mode"],
                "access": access if access is not None else DEFAULT_ACCESS.get(r["id"], []),
            }
        )  # fmt: skip

    async def _history(self, agent_id: str) -> list[HistoryEntry]:
        async with self._db.execute(
            "SELECT * FROM agent_history WHERE user_id=? AND agent_id=? ORDER BY at DESC, id DESC",
            (self._db.uid, agent_id),
        ) as cur:
            return [_hist(r) for r in await cur.fetchall()]

    async def get(self, agent_id: str) -> AgentDetail | None:
        async with self._db.execute(
            "SELECT * FROM agents WHERE user_id=? AND id=?", (self._db.uid, agent_id)
        ) as cur:
            r = await cur.fetchone()
        if r is None:
            return None
        return AgentDetail(
            id=r["id"], name=r["name"], icon_key=r["icon_key"], kind=r["kind"],
            created_via=r["created_via"], created_at=r["created_at"], enabled=bool(r["enabled"]),
            paused=bool(r["paused"]), spec=self._spec(r), history=await self._history(agent_id),
            persona=(await self._personas()).get(agent_id),
        )  # fmt: skip

    # ── persona (F30): a JSON row in prefs; the agents table itself is not changed ──────────
    async def _personas(self) -> dict[str, Persona]:
        async with self._db.execute(
            "SELECT key, value FROM prefs WHERE user_id=? AND key LIKE 'persona:%'", (self._db.uid,)
        ) as cur:
            rows = await cur.fetchall()
        return {
            r["key"].removeprefix(PERSONA_KEY): Persona.model_validate_json(r["value"])
            for r in rows
        }

    async def taken(self, skip: str | None = None) -> tuple[set[str], list[dict[str, str]]]:
        """Heroes and built faces that living agents wear (the one of ``skip`` is not counted)."""
        heroes: set[str] = set()
        faces: list[dict[str, str]] = []
        for id_, p in (await self._personas()).items():
            if id_ == skip:
                continue
            if p.avatar.kind == "hero" and p.avatar.key:
                heroes.add(p.avatar.key)
            elif p.avatar.parts:
                faces.append(p.avatar.parts)
        return heroes, faces

    async def set_persona(self, agent_id: str, persona: Persona) -> None:
        """Stores the persona; a hero or a face that another agent already wears is changed
        first (two equal characters on the main screen are not allowed, characters.md section 3)."""
        heroes, faces = await self.taken(skip=agent_id)
        a = persona.avatar
        if (a.kind == "hero" and a.key in heroes) or (a.parts and a.parts in faces):
            persona = reroll(persona, heroes, faces, load_parts())
        await self._db.execute(
            "INSERT INTO prefs (user_id, key, value) VALUES (?,?,?) "
            "ON CONFLICT(user_id, key) DO UPDATE SET value=excluded.value",
            (self._db.uid, PERSONA_KEY + agent_id, persona.model_dump_json()),
        )
        await self._db.commit()

    async def say(self, agent_id: str, key: str) -> str:
        """A phrase of the agent about itself, in its temper."""
        p = (await self._personas()).get(agent_id)
        return temper_say(self._lang, key, p.temper if p else "business")

    async def watch_words(self) -> list[str]:
        """F28: words of the topics of the user's own agents (enabled, not paused, triggered by a
        message): a group message that holds one is shown as a card. The only source of 'what the
        user's agents watch for' that exists; words of 4+ letters, the rest is noise."""
        async with self._db.execute(
            "SELECT * FROM agents WHERE user_id=? AND kind='custom' AND enabled=1 AND paused=0",
            (self._db.uid,),
        ) as cur:
            rows = await cur.fetchall()
        out: list[str] = []
        for r in rows:
            spec = self._spec(r)
            if "message" in spec.triggers and spec.scope.kind == "topic":
                out += [w for w in re.findall(r"\w+", spec.scope.topic) if len(w) >= 4]
        return out

    async def routable(
        self, chat_id: str, title: str, private: bool, folders: frozenset[int] = frozenset()
    ) -> list[AgentBrief]:
        """Custom agents that may take a message of this chat: enabled, not paused, triggered by
        a message and whose scope fits. A ``topic`` scope fits any chat; the triage decides from
        ``about``: what the agent does, then its when_to_call as an extra hint."""
        async with self._db.execute(
            "SELECT * FROM agents WHERE user_id=? AND kind='custom' AND enabled=1 AND paused=0 "
            "ORDER BY created_at, id",
            (self._db.uid,),
        ) as cur:
            rows = await cur.fetchall()
        out: list[AgentBrief] = []
        for r in rows:
            spec = self._spec(r)
            sc = spec.scope
            if "message" not in spec.triggers:
                continue
            fits = (
                private
                if sc.kind == "all_private"
                else sc.folder_id in folders
                if sc.kind == "folder"
                else chat_id in sc.chat_ids
                or (not private and title.casefold() in {n.casefold() for n in sc.chat_names})
                if sc.kind == "chats"
                else True
            )
            if fits:
                # what the agent DOES (its topic or instruction); when_to_call is only a hint
                about = sc.topic if sc.kind == "topic" else spec.instruction[:120]
                if spec.when_to_call:
                    about = f"{about}. {spec.when_to_call}"
                out.append(AgentBrief(id=r["id"], name=r["name"], about=about))
        return out

    async def usable(self, agent_id: str) -> AgentDetail | None:
        """The agent if it exists, is enabled and not paused (checked again right before a run)."""
        a = await self.get(agent_id)
        return a if a and a.enabled and not a.paused else None

    # ── writes ───────────────────────────────────────────────────────────
    async def name_taken(self, name: str) -> bool:
        async with self._db.execute(
            "SELECT 1 FROM agents WHERE user_id=? AND lower(name)=lower(?)", (self._db.uid, name)
        ) as cur:
            return await cur.fetchone() is not None

    async def create(
        self,
        spec: AgentSpec,
        via: Literal["voice", "phone", "template"],
        now: datetime,
        persona: Persona | None = None,
    ) -> AgentDetail:
        """A custom, enabled agent. ValueError: empty instruction or a name already taken."""
        if not spec.instruction.strip():
            raise ValueError("instruction is empty")
        async with self._db.execute(
            "SELECT 1 FROM agents WHERE user_id=? AND lower(name)=lower(?)",
            (self._db.uid, spec.name),
        ) as cur:
            if await cur.fetchone():
                raise ValueError("name is taken")
        id_ = str(ULID())
        await self._db.execute(
            "INSERT INTO agents (user_id, id, name, icon_key, kind, instruction, rules, enabled, "
            "paused, "
            "display_mode, created_via, created_at, access_sections, scope, triggers, "
            "allowed_actions, when_to_call) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                self._db.uid, id_, spec.name, spec.icon_key, "custom", spec.instruction,
                json.dumps(spec.rules),
                1, 0, spec.display_mode, via, _ts(now), json.dumps(_sections(spec.access)),
                spec.scope.model_dump_json(), json.dumps(spec.triggers),
                json.dumps(spec.allowed_actions), spec.when_to_call,
            ),
        )  # fmt: skip
        await self._db.commit()
        if persona is not None:
            await self.set_persona(id_, persona)
        a = await self.get(id_)
        assert a is not None
        return a

    async def delete(self, agent_id: str) -> bool:
        """Custom agents only; base agents stay. False: nothing deleted."""
        cur = await self._db.execute(
            "DELETE FROM agents WHERE user_id=? AND id=? AND kind='custom'",
            (self._db.uid, agent_id),
        )
        if cur.rowcount:
            await self._db.execute(
                "DELETE FROM agent_history WHERE user_id=? AND agent_id=?", (self._db.uid, agent_id)
            )
            await self._db.execute(
                "DELETE FROM prefs WHERE user_id=? AND key=?",
                (self._db.uid, PERSONA_KEY + agent_id),
            )
        await self._db.commit()
        return cur.rowcount == 1

    async def _set(self, agent_id: str, **cols: Any) -> None:
        sets = ", ".join(f"{k}=?" for k in cols)
        await self._db.execute(
            f"UPDATE agents SET {sets} WHERE user_id=? AND id=?",
            (*cols.values(), self._db.uid, agent_id),
        )
        await self._db.commit()

    async def set_text(
        self,
        agent_id: str,
        instruction: str,
        rules: list[str],
        summary: str,
        source: Source,
        now: datetime,
    ) -> str | None:
        """New instruction and rules and one history row; its id, None if there is no such agent."""
        a = await self.get(agent_id)
        if a is None:
            return None
        hid = str(ULID())
        before = Before(instruction=a.spec.instruction, rules=a.spec.rules)
        after = Before(instruction=instruction, rules=rules)
        await self._db.execute(
            "INSERT INTO agent_history (user_id, id, agent_id, at, source, summary, before, after) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (self._db.uid, hid, agent_id, _ts(now), source, summary[:SUMMARY_MAX],
             before.model_dump_json(), after.model_dump_json()),
        )  # fmt: skip
        await self._set(agent_id, instruction=instruction, rules=json.dumps(rules))
        return hid

    async def rollback(
        self, agent_id: str, history_id: str, source: Source, now: datetime
    ) -> str | None:
        """Back to the ``before`` of a history row; the new row's id, None if no such row."""
        async with self._db.execute(
            "SELECT before FROM agent_history WHERE user_id=? AND id=? AND agent_id=?",
            (self._db.uid, history_id, agent_id),
        ) as cur:
            r = await cur.fetchone()
        if r is None:
            return None
        b = Before.model_validate_json(r["before"])
        return await self.set_text(
            agent_id, b.instruction, b.rules, await self.say(agent_id, "rolled_back"), source, now
        )

    async def patch(self, agent_id: str, upd: dict[str, Any], now: datetime) -> AgentDetail | None:
        """Phone PATCH: instruction/rules (history), display_mode, access, paused, and for custom
        agents scope, triggers, when_to_call. Unknown ids give None."""
        a = await self.get(agent_id)
        if a is None:
            return None
        if "instruction" in upd or "rules" in upd:
            ins, rules = upd.get("instruction", a.spec.instruction), upd.get("rules", a.spec.rules)
            if (ins, rules) != (a.spec.instruction, a.spec.rules):
                which = "instruction_changed" if ins != a.spec.instruction else "rules_changed"
                await self.set_text(
                    agent_id, ins, rules, await self.say(agent_id, which), "phone", now
                )
        if "persona" in upd:  # «Другой», a new temper
            await self.set_persona(agent_id, upd["persona"])
        cols: dict[str, Any] = {}
        if "display_mode" in upd:
            cols["display_mode"] = upd["display_mode"]
        if "access" in upd:
            cols["access_sections"] = json.dumps(_sections(upd["access"]))
        if "paused" in upd:
            cols["paused"] = int(upd["paused"])
        if a.kind == "custom":
            if "scope" in upd:
                cols["scope"] = upd["scope"].model_dump_json()
            if "triggers" in upd:
                cols["triggers"] = json.dumps(upd["triggers"])
            if "when_to_call" in upd:
                cols["when_to_call"] = upd["when_to_call"]
        if cols:
            await self._set(agent_id, **cols)
        return await self.get(agent_id)
