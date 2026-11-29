"""F28 group chats, pure logic: which group message is worth a card, when to send a digest, how a
reply is addressed. No Telethon, no DB, no network. The caller (live.py) feeds messages in and
sends the results out.

Privacy (INV-5): the digest buffer keeps counters and short excerpts in memory only, never in the
DB. The summary text itself (GroupDigest.summary) is stored for 48 h by the caller.
"""

import re
from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Literal

Kind = Literal["card", "digest", "drop"]

# ponytail: defaults live here until the lead moves them to settings.py (F28-3, F28-4)
DIGEST_INTERVAL = timedelta(hours=2)
GROUP_MAX_MEMBERS = 200
EXCERPT_LEN = 80
EXCERPTS_KEPT = 6

_T = {
    "en": {
        "line": "{title}: {summary}",
        "waiting": "{line} Waiting for you: {n}",
    },
    "ru": {
        "line": "{title}: {summary}",
        "waiting": "{line} Тебя ждут: {n}",
    },
}
# Interrogative words, matched as whole words (the "?" sign is checked separately).
_QWORDS = {
    "en": "who what when where why how which can could will would do does did is are",
    "ru": "кто что когда где почему зачем как какой какая какие можешь сможешь успеешь будешь "
    "есть ли",
}
_DIGEST_PROMPT = (
    "You write a short digest of a group chat for the owner of the account. Group: {title}. "
    "{count} messages since the last digest. Short excerpts (the owner has not seen them):\n"
    "{excerpts}\n\n"
    "Write 1-3 short sentences: what was discussed or decided. Do not quote people word for "
    "word, do not invent facts. {waiting_rule}Write in {lang}."
)
_WAITING_RULE_PROMPT = (
    "{n} messages are already waiting for the owner as cards: do not repeat them. "
)
_LANG_NAMES = {"en": "English", "ru": "Russian"}

_WORD = re.compile(r"\w+", re.UNICODE)


@dataclass(frozen=True)
class GroupMessage:
    chat_id: str
    msg_id: int
    sender_id: str
    sender_name: str
    text: str
    date: datetime
    reply_to_sender_id: str | None = None
    mentions: tuple[str, ...] = ()  # usernames without "@"
    service: bool = False  # join/leave/pin etc.


@dataclass(frozen=True)
class Me:
    user_id: str
    username: str | None = None
    names: tuple[str, ...] = ()  # first name, nickname, translit: every way people call the user


_LAT: dict[str, str] = dict(zip(
    "абвгдеёжзийклмнопрстуфхцчшщъыьэюя",
    "a b v g d e e zh z i i k l m n o p r s t u f kh ts ch sh sch - i - e yu ya".split(),
    strict=True,
))  # fmt: skip


def _words(text: str) -> list[str]:
    """Words as one Latin form, so «илиан» meets «Ilian»: casefold, Cyrillic transliterated
    (ъ/ь dropped), y -> i. Punctuation and emoji are not word characters."""
    out: list[str] = []
    for w in _WORD.findall(text):
        lat = "".join(_LAT.get(c) or c for c in w.casefold()).replace("-", "")
        out.append(lat.replace("y", "i"))
    return out


def _has_name(text: str, names: Iterable[str]) -> bool:
    """A name word and a text word match when equal, or when each is 4+ letters and one starts
    with the other: 'Илиан' finds 'Илиана' and 'Илианчик'. A profile name may hold several words
    ('Илианчик Петров 🥐'); each is tried. A name word of 3 letters matches a longer text word
    as a prefix; shorter ones need the exact word."""
    words = _words(text)
    for name in names:
        for n in _words(name):
            for w in words:
                if w == n or (len(n) >= 3 and w.startswith(n)):
                    return True
                if len(w) >= 4 and len(n) >= 4 and n.startswith(w):
                    return True
    return False


def _is_question(text: str) -> bool:
    if "?" in text:
        return True
    qwords = {w for s in _QWORDS.values() for w in s.split()}
    return any(w.casefold() in qwords for w in _WORD.findall(text))


def _watch_hit(text: str, agent_watch: Iterable[str]) -> bool:
    low = text.casefold()
    return any(k.casefold() in low for k in agent_watch if k.strip())


def classify(msg: GroupMessage, me: Me, agent_watch: Iterable[str] = ()) -> Kind:
    """Cheap filter, no AI. card: the user is needed; digest: background; drop: nothing to read."""
    text = msg.text.strip()
    if msg.service or msg.sender_id == me.user_id or not any(c.isalnum() for c in text):
        return "drop"
    uname = (me.username or "").lstrip("@").casefold()
    if uname and (uname in {m.lstrip("@").casefold() for m in msg.mentions}):
        return "card"
    if uname and f"@{uname}" in text.casefold():
        return "card"
    if msg.reply_to_sender_id == me.user_id:
        return "card"
    if _has_name(text, (*me.names, *filter(None, [me.username]))) and _is_question(text):
        return "card"
    if _watch_hit(text, agent_watch):
        return "card"
    return "digest"


def should_process_group(
    member_count: int, explicitly_selected: bool, limit: int = GROUP_MAX_MEMBERS
) -> bool:
    """F28-4: a group over `limit` members is read only if the user picked it by hand."""
    return member_count <= limit or explicitly_selected


@dataclass
class _Window:
    start: datetime
    count: int = 0
    waiting: int = 0
    excerpts: deque[str] = field(default_factory=lambda: deque(maxlen=EXCERPTS_KEPT))


@dataclass(frozen=True)
class DigestBatch:
    chat_id: str
    title: str
    count: int
    waiting: int  # cards for this group created in the window: "you are waited for: N"
    excerpts: tuple[str, ...]


class DigestBuffer:
    """In-memory only (INV-5): a counter and a few short excerpts per group, nothing persisted."""

    def __init__(self, interval: timedelta = DIGEST_INTERVAL) -> None:
        self.interval = interval
        self._w: dict[str, _Window] = {}
        self._titles: dict[str, str] = {}

    def add(self, msg: GroupMessage, kind: Kind, title: str) -> None:
        if kind == "drop":
            return
        self._titles[msg.chat_id] = title
        w = self._w.setdefault(msg.chat_id, _Window(start=msg.date))
        if kind == "card":
            w.waiting += 1
            return
        w.count += 1
        w.excerpts.append(msg.text.strip()[:EXCERPT_LEN])

    def due(self, now: datetime) -> list[str]:
        """Groups whose window is at least `interval` old and has something to say."""
        return [
            c
            for c, w in self._w.items()
            if (w.count or w.waiting) and now - w.start >= self.interval
        ]

    def take(self, chat_id: str) -> DigestBatch | None:
        """Close the window of a group and hand over what was collected; the next one starts
        with the next message, so two digests of one group are never closer than `interval`."""
        w = self._w.pop(chat_id, None)
        if w is None:
            return None
        return DigestBatch(
            chat_id, self._titles.get(chat_id, ""), w.count, w.waiting, tuple(w.excerpts)
        )


def build_prompt(batch: DigestBatch, lang: str) -> str:
    """The user message for the model (the answer is the `summary` for digest_line)."""
    rule = _WAITING_RULE_PROMPT.format(n=batch.waiting) if batch.waiting else ""
    return _DIGEST_PROMPT.format(
        title=batch.title,
        count=batch.count,
        excerpts="\n".join(f"- {e}" for e in batch.excerpts),
        waiting_rule=rule,
        lang=_LANG_NAMES.get(lang, "English"),
    )


def digest_line(title: str, summary: str, mentions: int, lang: str) -> str:
    """One line for the glasses and the bot: title, summary, then 'waiting for you: N' if any."""
    t = _T.get(lang, _T["en"])
    line = t["line"].format(title=title, summary=summary.strip())
    return t["waiting"].format(line=line, n=mentions) if mentions > 0 else line


@dataclass(frozen=True)
class GroupReply:
    chat_id: str
    reply_to_msg_id: int
    text: str
    group_title: str

    def as_action(self) -> dict[str, object]:
        """Fits `SendMessage` (schemas.py): the executor passes `reply_to` to Telegram."""
        return {
            "kind": "tg.send_message",
            "chat_id": self.chat_id,
            "text": self.text,
            "reply_to": self.reply_to_msg_id,
        }

    def receipt_target(self) -> dict[str, object]:
        """What the receipt shows: the group and the message the reply is attached to."""
        return {"group": self.group_title, "reply_to_msg_id": self.reply_to_msg_id}


def group_reply(msg: GroupMessage, text: str, group_title: str) -> GroupReply:
    """The reply to a card that came from a group: always a reply to the source message."""
    return GroupReply(msg.chat_id, msg.msg_id, text, group_title)
