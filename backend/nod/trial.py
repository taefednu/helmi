"""F30-4: the trial run of a new agent: «on the recent messages it would have acted N times»,
with 1-3 examples.

Read only. The messages come from ``ChatReader`` (the real one is ``TelegramChatReader``: the F27
rules decide per chat and a chat they forbid costs no request at all), go to the model as data and
are forgotten: the result lives in the return value, nothing is written to the database or the
log (INV-5), and nothing is sent anywhere (INV-1).
"""

import logging
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel

from nod.adapters.tg_client import Dialog
from nod.agent.inbox import ChatReader
from nod.agent.runtime import AgentError
from nod.agent.spec import AgentSpec
from nod.chat_policy import ChatInfo
from nod.display import fit

if TYPE_CHECKING:
    from nod.gateway import Hub

log = logging.getLogger(__name__)
CHATS_MAX = 40  # dialogs looked at
FOLDER_CHATS_MAX = 200  # a folder zone: its chats are rarely all among the latest 40
WINDOW = timedelta(days=7)  # only messages not older than this are counted (F30-4)
PER_CHAT = 20  # latest incoming messages of one chat
JUDGE_MAX = 120  # texts to the model in one call
TEXT_MAX = 200  # one text to the model
EXAMPLES_MAX = 3
EXAMPLE_MAX = 80

Judge = Callable[[AgentSpec, list[str]], Awaitable[list[int]]]  # ``Builder.judge``
Dialogs = Callable[[str, int], Awaitable[Sequence[Dialog]]]


class TrialExample(BaseModel):
    chat: str
    text: str


class TrialResult(BaseModel):
    count: int  # how many messages it would have taken up
    scanned: int  # how many it looked at
    examples: list[TrialExample]


@dataclass(frozen=True)
class _Seen:
    chat: str
    text: str


def _fits(spec: AgentSpec, d: Dialog, folders: frozenset[int] = frozenset()) -> bool:
    """The scope of the agent, as for routing: a private chat is matched by id only."""
    sc = spec.scope
    if sc.kind == "all_private":
        return d.kind == "private"
    if sc.kind == "folder":
        return sc.folder_id in folders
    if sc.kind == "chats":
        return d.chat_id in sc.chat_ids or (
            d.kind != "private" and d.title.casefold() in {n.casefold() for n in sc.chat_names}
        )
    return True  # a topic fits any chat: the model decides


async def trial(
    spec: AgentSpec,
    dialogs: Dialogs,
    reader: ChatReader,
    judge: Judge,
    since: datetime | None = None,
    folders_of: Callable[[ChatInfo], Awaitable[frozenset[int]]] | None = None,
) -> TrialResult:
    """The number of messages the agent would have taken up and up to three examples.
    ``reader`` enforces the privacy rules; its empty answer is an excluded chat. ``since``: older
    messages are not counted (a message with no date is)."""
    seen: list[_Seen] = []
    limit = FOLDER_CHATS_MAX if spec.scope.kind == "folder" else CHATS_MAX
    listed = await dialogs("", limit)
    fit_n = read_n = got_n = 0  # counts only, never a text (INV-5)
    for d in listed:
        if len(seen) >= JUDGE_MAX:
            break
        in_folders = frozenset[int]()
        if spec.scope.kind == "folder" and folders_of is not None:
            n = int(d.chat_id)
            in_folders = await folders_of(ChatInfo(kind=d.kind, id=abs(n), marked_id=n))
        if not _fits(spec, d, in_folders):
            continue
        fit_n += 1
        got = await reader.recent_messages(d.chat_id, PER_CHAT)
        read_n += bool(got)
        got_n += len(got)
        seen += [
            _Seen(d.title, m.text)
            for m in got
            if not m.from_me and m.text.strip() and (since is None or m.at is None or m.at >= since)
        ][-PER_CHAT:]
    seen = seen[:JUDGE_MAX]
    log.info(
        "trial scope=%s dialogs=%d fit=%d readable=%d messages=%d counted=%d",
        spec.scope.kind, len(listed), fit_n, read_n, got_n, len(seen),
    )  # fmt: skip
    if not seen:
        return TrialResult(count=0, scanned=0, examples=[])
    hits = await judge(spec, [fit(s.text, TEXT_MAX) for s in seen])
    picked = [seen[i] for i in dict.fromkeys(hits) if 0 <= i < len(seen)]
    return TrialResult(
        count=len(picked),
        scanned=len(seen),
        examples=[
            TrialExample(chat=s.chat, text=fit(s.text, EXAMPLE_MAX)) for s in picked[:EXAMPLES_MAX]
        ],
    )


async def trial_for(hub: "Hub | Any", spec: AgentSpec) -> TrialResult:
    """The trial on the user's own Telegram, with the live reader (it enforces the F27 rules).
    AgentError ``ai_off`` / ``telegram_off`` when it cannot run, ``empty`` when there is not one
    incoming message of the last 7 days to look at (no run, not «0 times»); the model's errors go
    up as is."""
    from nod.live import TelegramChatReader  # lazy: live imports the whole hub

    if hub.ctl.builder is None:
        raise AgentError("ai_off")
    link = hub.link
    if link.client is None or not link.connected or hub.ctl.dialogs is None:
        raise AgentError("telegram_off")
    sc = spec.scope
    if sc.kind == "folder" and sc.folder_id is not None:  # picking a folder = consent to read it
        await hub.rules.allow_folder(sc.folder_id, sc.folder_title)
    res = await trial(
        spec, hub.ctl.dialogs, TelegramChatReader(link.client, hub.settings, hub.rules),
        hub.ctl.builder.judge, hub.now() - WINDOW, hub.rules.folders_of,
    )  # fmt: skip
    if res.scanned == 0:
        raise AgentError("empty")
    return res
