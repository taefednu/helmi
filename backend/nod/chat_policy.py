"""Chat policy (spec.md section 6): the one function that says which chats Nod may read or write.

Called by LiveIngest on every message and by the Telegram port before every send (through
``TelegramPort.is_chat_allowed``). Pure over ``ChatInfo``; the Telethon mapping lives in
``adapters/tg_client.py``.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Literal

from nod.settings import Settings

ChatKind = Literal["private", "bot", "group", "channel", "service"]
IsArchived = Callable[[], Awaitable[bool]]


@dataclass(frozen=True)
class ChatInfo:
    kind: ChatKind  # "service" = Telegram's own notification account
    id: int  # Telegram's own id, positive
    marked_id: int  # id as Telethon prints it: -id for groups, -100<id> for channels/supergroups
    usernames: tuple[str, ...] = ()
    is_self: bool = False  # Saved Messages


def _norm(s: str) -> str:
    return s.strip().lstrip("@").lower()


def _listed(chat: ChatInfo, entries: list[str]) -> bool:
    keys = {str(chat.id), str(chat.marked_id), *(_norm(u) for u in chat.usernames)}
    return any(_norm(e) in keys for e in entries)


async def allowed(chat: ChatInfo, settings: Settings, is_archived: IsArchived) -> bool:
    """Cheap checks first; ``is_archived`` (an API call) runs last, on every call, because a chat
    can be un-archived at any time."""
    if _listed(chat, settings.chat_blocklist):  # the blocklist beats everything
        return False
    if chat.is_self or chat.kind in ("bot", "channel", "service"):
        return False
    if chat.kind == "group" and not _listed(chat, settings.group_allowlist):
        return False
    return not await is_archived()
