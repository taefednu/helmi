"""F29-2 «the first minute»: what the recent messages in the chats the user allowed would have
cost them, as four whole numbers, and 2-3 agents that fit. Read only: the messages are read through
the ``ChatReader`` (the F27 rules decide per chat, a forbidden chat costs no request), counted and
forgotten: only numbers leave this module (INV-5). Nothing is sent (INV-1).

ponytail: counting is by words, no model calls, so the first minute costs nothing and is
repeatable; swap in the Haiku triage and ``detect_promise`` when the numbers feel too rough.
ponytail: ``ChatReader`` has no dates, so the latest messages of each chat are counted
(the UI says «recent», as in ``trial``); add ``since`` there and here to count a day."""

import re
from collections.abc import Callable
from typing import TYPE_CHECKING, Literal, get_args

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from nod.agent.inbox import ChatReader
from nod.agent.spec import AgentSpec, Scope
from nod.chat_policy import allowed
from nod.phone_text import TEXT, WORDS
from nod.schemas import IconKey
from nod.trial import CHATS_MAX, PER_CHAT, Dialogs

if TYPE_CHECKING:
    from nod.adapters.tg_client import TgClient
    from nod.gateway import Hub
    from nod.settings import Settings

SHORT_MAX = 300  # a longer message is not something a one-line reply answers
SUGGESTIONS_MAX = 3
SUGGESTED_CHATS = 10  # Onb2: the busiest private chats offered as «read these»
Key = Literal["clients", "meetings", "groups"]
KEYS = get_args(Key)
ICON: dict[Key, IconKey] = {"clients": "clients", "meetings": "calendar", "groups": "digest"}

_I = re.I
_NEEDS = re.compile(WORDS["needs"], _I)
_MEET = re.compile(WORDS["meet"], _I)
_PROMISE = re.compile(rf"(?=.*(?:{WORDS['do']}))(?=.*(?:{WORDS['day']}))", _I | re.S)


class Counts(BaseModel):
    total: int = 0  # incoming messages in the allowed chats
    not_needed: int = 0  # did not need the user: no question, no request
    would_answer: int = 0  # a short question or request a drafted reply fits
    promises: int = 0  # the user's own «I'll do X on day Y»
    meetings: int = 0  # messages that arrange a time
    group_chats: int = 0  # allowed group chats with something in them


class Suggestion(BaseModel):
    key: Key
    title: str
    why: str


class FirstMinute(BaseModel):
    total: int
    not_needed: int
    would_answer: int
    promises: int
    suggestions: list[Suggestion]


async def count(dialogs: Dialogs, reader: ChatReader) -> Counts:
    """Walk the user's dialogs; ``reader`` returns nothing for a chat the rules forbid."""
    c = Counts()
    for d in await dialogs("", CHATS_MAX):
        got = await reader.recent_messages(d.chat_id, PER_CHAT)
        incoming = [m.text for m in got if not m.from_me and m.text.strip()]
        c.group_chats += bool(incoming) and d.kind != "private"
        c.promises += sum(1 for m in got if m.from_me and _PROMISE.search(m.text))
        for t in incoming:
            c.total += 1
            if not _NEEDS.search(t):
                c.not_needed += 1
            elif len(t) <= SHORT_MAX:
                c.would_answer += 1
            c.meetings += bool(_MEET.search(t))
    return c


class SuggestedChat(BaseModel):
    chat_id: str
    title: str
    count: int  # incoming messages among the latest ones of the chat; never their text


async def suggested_chats(client: "TgClient", settings: "Settings") -> list[SuggestedChat]:
    """Onb2: the busiest private chats of the newest dialogs, busiest first. Only the F27 hard
    rules apply (blocklist, bots, channels, groups, Saved Messages, archive): the user has not
    chosen anything yet, that is the point. Messages are counted and forgotten (INV-5)."""
    out: list[SuggestedChat] = []
    for d in await client.list_dialogs("", CHATS_MAX):
        if d.kind != "private":
            continue
        info = await client.chat_info(d.chat_id)
        if not await allowed(info, settings, lambda cid=d.chat_id: client.is_archived(cid)):
            continue
        got = await client.recent_messages(d.chat_id, PER_CHAT)
        n = sum(1 for m in got if not m.from_me and m.text.strip())
        if n:
            out.append(SuggestedChat(chat_id=d.chat_id, title=d.title, count=n))
    out.sort(key=lambda x: -x.count)  # stable: equal counts stay newest first
    return out[:SUGGESTED_CHATS]


def suggest(c: Counts, lang: str) -> list[Suggestion]:
    """Patterns that showed up, strongest first; padded to two so the screen is never bare."""
    x = TEXT[lang]
    n: dict[Key, int] = {"clients": c.would_answer, "meetings": c.meetings, "groups": c.group_chats}
    order = list(KEYS)
    order.sort(key=lambda k: -n[k])
    hits = [k for k in order if n[k] > 0][:SUGGESTIONS_MAX]
    rest = [k for k in order if k not in hits]
    picked = [*hits, *rest][: max(2, len(hits))]
    return [
        Suggestion(key=k, title=x[f"onb5_s_{k}"], why=x[f"onb5_w_{k}"].format(n=n[k]))
        for k in picked
    ]


def result(c: Counts, lang: str) -> FirstMinute:
    return FirstMinute(
        total=c.total, not_needed=c.not_needed, would_answer=c.would_answer,
        promises=c.promises, suggestions=suggest(c, lang),
    )  # fmt: skip


def spec_of(key: Key, lang: str) -> AgentSpec:
    """The agent a toggle creates: text from the phone dictionary, in the user's language."""
    x = TEXT[lang]
    topic = Scope(kind="topic", topic=x[f"onb5_t_{key}"])
    return AgentSpec(
        name=x[f"onb5_s_{key}"],
        icon_key=ICON[key],
        scope=Scope(kind="all_private") if key == "clients" else topic,
        triggers=["schedule"] if key == "groups" else ["message"],
        instruction=x[f"onb5_i_{key}"],
        allowed_actions=["reply"],
        when_to_call=x[f"onb5_c_{key}"],
    )


class EnableBody(BaseModel):
    keys: list[Key]


class Enabled(BaseModel):
    created: list[Key]
    skipped: list[Key]  # already there (the name is taken) or refused


def build_first_minute_router(hub_of: "Callable[[Request], Hub]") -> APIRouter:
    r = APIRouter(prefix="/onboarding")

    @r.get("/first-minute")
    async def first_minute(request: Request) -> FirstMinute:
        from nod.live import TelegramChatReader  # the live reader: it enforces the F27 rules

        hub = hub_of(request)
        link = hub.link
        if link.client is None or not link.connected or hub.ctl.dialogs is None:
            raise HTTPException(503, "telegram_off")
        reader = TelegramChatReader(link.client, hub.settings, hub.rules)
        return result(await count(hub.ctl.dialogs, reader), hub.settings.ui_lang)

    @r.post("/first-minute/agents")
    async def enable(body: EnableBody, request: Request) -> Enabled:
        hub = hub_of(request)
        out = Enabled(created=[], skipped=[])
        for key in dict.fromkeys(body.keys):
            try:
                await hub.ctl.create(spec_of(key, hub.settings.ui_lang), "phone")
                out.created.append(key)
            except ValueError:
                out.skipped.append(key)
        if out.created:
            await hub.push_agents()
        return out

    return r
