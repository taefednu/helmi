"""F30 agent factory: the interview (which questions, in what order, how many) and the persona.

The model returns candidate questions and a persona hint in ONE call (``Builder.factory``); every
decision that must hold is made here in code: a question is asked only about what is still
``assumed``, the most important first, a simple phrase gets at most one, a complex one at most
five; an answer clears its slot, a skip or «enough» leaves it «(assumed)». The persona picks a
hero (characters.md section 3) or builds a face from parts.json keys (section 7); a key the model
made up is dropped. Nothing here sends or writes anywhere.
"""

import json
import zlib
from collections.abc import Collection, Sequence
from functools import cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from nod.agent.lang import input_lang
from nod.agent.spec import (
    LAYERS,
    NAME_MAX,
    SLOT_FIELDS,
    AgentSpec,
    Assumed,
    Builder,
    FactoryQuestion,
    FactoryRaw,
    PartsHint,
    PersonaHint,
    Slot,
    Temper,
    Understood,
    message_only,
    understood_of,
)
from nod.display import fit

SIMPLE_MAX, COMPLEX_MAX = 1, 5  # F30-1: a simple phrase 0-1 questions, a complex one 3-5
SLOT_ORDER: tuple[Slot, ...] = (
    "where",
    "allowed",
    "when",
    "never",
    "other",
)  # most important first
HEROES = ("seller", "scout", "secretary", "archivist", "owl")  # characters.md section 3
ROOKIE = "rookie"  # "all taken": never stored on a hired agent (section 7)
PARTS_PATH = Path(__file__).resolve().parents[3] / "assets" / "characters" / "parts.json"
RULES_MAX = 10


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Avatar(_M):
    kind: Literal["hero", "built"]
    key: str | None = None  # a hero
    parts: dict[str, str] | None = None  # built: layer -> key of parts.json
    seed: int = 0


class Persona(_M):
    """tz-v3 section 1 ``Agent.persona``. ``temper`` changes what the agent says about itself on
    the glasses, never a text written for the user."""

    avatar: Avatar
    temper: Temper = "business"
    name_ru: str = Field(default="", max_length=NAME_MAX)
    name_en: str = Field(default="", max_length=NAME_MAX)


class FactoryDraft(_M):
    spec: AgentSpec
    understood: Understood
    assumed: list[Assumed]
    complexity: Literal["simple", "complex"]
    questions: list[FactoryQuestion] = Field(max_length=COMPLEX_MAX)  # already planned
    persona: Persona
    soon: bool = False  # the phrase asked for a schedule or a command: not built yet
    lang: str | None = None  # the language of the user's phrase: texts of the draft are in it


class Finished(_M):
    """The end of the interview: what the phone shows as «Понял так» before the trial run."""

    spec: AgentSpec
    understood: Understood
    assumed: list[Assumed]


# ── the interview ─────────────────────────────────────────────────────────────────────────
def plan(raw: FactoryRaw) -> list[FactoryQuestion]:
    """Only slots the user did not state (still in ``assumed``), one per slot, the most
    important first, at most ``SIMPLE_MAX`` / ``COMPLEX_MAX``."""
    open_ = {s for s in SLOT_ORDER if s == "other" or set(SLOT_FIELDS[s]) & set(raw.assumed)}
    seen: set[Slot] = set()
    picked: list[FactoryQuestion] = []
    for q in sorted(raw.questions, key=lambda q: SLOT_ORDER.index(q.slot)):
        if q.slot in open_ and q.slot not in seen:
            seen.add(q.slot)
            picked.append(q)
    return picked[: SIMPLE_MAX if raw.complexity == "simple" else COMPLEX_MAX]


def finish(
    lang: str, draft: FactoryDraft, answers: Sequence[int | None], does: str | None = None
) -> Finished:
    """The spec with the chosen options. ``answers[i]`` is the option of question i; None (skip),
    an unknown index and a question without an answer («enough, do it») keep the default and the
    slot stays assumed. ``does``: the agent's own line (default: the draft's)."""
    spec = draft.spec.model_dump()
    assumed = set(draft.assumed)
    for q, o in zip(draft.questions, answers, strict=False):
        if o is None or not 0 <= o < len(q.options):
            continue
        opt = q.options[o].model_dump(exclude_none=True, exclude={"label", "rule"})
        spec |= opt
        rule = q.options[o].rule
        if rule and rule not in spec["rules"] and len(spec["rules"]) < RULES_MAX:
            spec["rules"] = [*spec["rules"], rule]
        assumed -= set(SLOT_FIELDS[q.slot])
    done = AgentSpec.model_validate(spec)
    return Finished(
        spec=done,
        understood=understood_of(draft.lang or lang, done, does or draft.understood.does),
        assumed=[a for a in draft.assumed if a in assumed],
    )


# ── the persona ───────────────────────────────────────────────────────────────────────────
@cache
def load_parts(path: Path = PARTS_PATH) -> dict[str, list[str]]:
    """layer -> keys of assets/characters/parts.json ({} when the file is not there)."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))["parts"]
    except (OSError, KeyError, ValueError):
        return {}
    return {layer: list(raw.get(layer, {})) for layer in LAYERS}


def _h(*parts: object) -> int:
    return zlib.crc32(":".join(map(str, parts)).encode())  # builtin hash() is salted per process


def seed_of(name: str) -> int:
    return _h("seed", name.casefold())


def pick_hero(role: str, taken: Collection[str]) -> str:
    """The role's hero if free, else the first free, else ``rookie`` (characters.md §3)."""
    if role in HEROES and role not in taken:
        return role
    return next((h for h in HEROES if h not in taken), ROOKIE)


def _walk(
    keys: dict[str, list[str]], parts: dict[str, str], taken: Sequence[dict[str, str]]
) -> dict[str, str]:
    """``parts`` unless a living agent wears it: then ``top`` and ``prop`` step on until the face
    is new (bounded: at most top x prop steps; characters.md section 7)."""
    cur = dict(parts)
    for step in range(len(keys["top"]) * len(keys["prop"])):
        if cur not in taken:
            return cur
        layer = "top" if step % 2 == 0 else "prop"
        ks = keys[layer]
        cur[layer] = ks[(ks.index(cur[layer]) + 1) % len(ks)]
    return cur


def parts_from_seed(
    keys: dict[str, list[str]], seed: int, taken: Sequence[dict[str, str]] = ()
) -> dict[str, str]:
    """A face from the seed alone, new among the faces of the living agents."""
    return _walk(
        keys, {layer: keys[layer][_h(seed, layer) % len(keys[layer])] for layer in LAYERS}, taken
    )


def clean_parts(hint: PartsHint, keys: dict[str, list[str]], seed: int) -> dict[str, str]:
    """The model's keys that exist in parts.json; a missing or invented one comes from the seed."""
    base = parts_from_seed(keys, seed)
    return {
        layer: v if (v := getattr(hint, layer)) in keys[layer] else base[layer] for layer in LAYERS
    }


def make_persona(
    hint: PersonaHint,
    name: str,
    taken_heroes: Collection[str],
    taken_parts: Sequence[dict[str, str]],
    keys: dict[str, list[str]] | None = None,
) -> Persona:
    """A hero for a known role while one is free, otherwise a built face (a hired agent never
    gets «?»: characters.md section 7 beats the rookie of section 3)."""
    keys = load_parts() if keys is None else keys
    seed = seed_of(name)
    names = {
        "name_ru": hint.name_ru or fit(name, NAME_MAX),
        "name_en": hint.name_en or fit(name, NAME_MAX),
    }
    hero = pick_hero(hint.role, taken_heroes)
    if hint.role != "other" and hero != ROOKIE:
        return Persona(avatar=Avatar(kind="hero", key=hero, seed=seed), temper=hint.temper, **names)
    if not keys:  # no parts file: the least bad face
        return Persona(
            avatar=Avatar(kind="hero", key=ROOKIE, seed=seed), temper=hint.temper, **names
        )
    parts = _walk(keys, clean_parts(hint.parts, keys, seed), taken_parts)
    return Persona(avatar=Avatar(kind="built", parts=parts, seed=seed), temper=hint.temper, **names)


def reroll(
    p: Persona,
    taken_heroes: Collection[str],
    taken_parts: Sequence[dict[str, str]],
    keys: dict[str, list[str]] | None = None,
) -> Persona:
    """«Другой»: the next free hero after the current one, else a new built face. Always a
    different avatar from ``p`` (the agent itself is not in ``taken_*`` yet)."""
    keys = load_parts() if keys is None else keys
    a = p.avatar
    if a.kind == "hero" and a.key in HEROES:
        order = HEROES[HEROES.index(a.key) + 1 :] + HEROES[: HEROES.index(a.key)]
        nxt = next((h for h in order if h not in taken_heroes), None)
        if nxt:
            return p.model_copy(update={"avatar": Avatar(kind="hero", key=nxt, seed=a.seed)})
    if not keys:
        return p
    seed = _h("again", a.seed)
    used = [*taken_parts, *([a.parts] if a.parts else [])]
    parts = parts_from_seed(keys, seed, used)
    return p.model_copy(update={"avatar": Avatar(kind="built", parts=parts, seed=seed)})


async def start(
    builder: Builder,
    text: str,
    taken_heroes: Collection[str] = (),
    taken_parts: Sequence[dict[str, str]] = (),
    lang: str = "ru",
) -> FactoryDraft:
    """The phrase -> the draft with its planned questions and the persona. AgentError from the
    model (timeout, refusal, bad output) goes up as it is."""
    keys = load_parts()
    lang = input_lang(text, lang)
    raw = await builder.factory(text, keys)
    spec = message_only(raw.spec)
    return FactoryDraft(
        spec=spec,
        soon=spec != raw.spec,
        understood=understood_of(lang, spec, raw.understood.does),
        assumed=raw.assumed,
        complexity=raw.complexity,
        questions=plan(raw),
        persona=make_persona(raw.persona, raw.spec.name, taken_heroes, taken_parts, keys),
        lang=lang,
    )
