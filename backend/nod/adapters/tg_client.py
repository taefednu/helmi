# pyright: basic
"""The thin Telethon layer. Telethon ships no type hints, so every call into it lives here, behind
the small ``TgClient`` protocol; tests swap in a fake and never touch the network.

Logs: error type names only (never message text, urls, tokens or passwords).
"""

import os
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol

from telethon import TelegramClient, errors, events, functions, types, utils

from nod.chat_policy import ChatInfo, ChatKind, IsArchived
from nod.schemas import link_body
from nod.settings import Settings

TELEGRAM_SERVICE_USER_ID = 777000  # "Telegram" account that sends login codes and notices
ARCHIVE_FOLDER_ID = 1
VOICE_MARK, PHOTO_MARK = "[voice]", "[photo]"


def lock_session(path: Path) -> None:
    """The session file is full access to the account: folder 0700, session and journal 0600.
    The empty file is created first so SQLite never makes it with the default 0644."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.parent.chmod(0o700)
    file = path if path.suffix == ".session" else path.with_name(path.name + ".session")
    os.close(os.open(file, os.O_CREAT | os.O_WRONLY, 0o600))
    for f in (file, file.with_name(file.name + "-journal")):
        if f.exists():
            f.chmod(0o600)


DIALOGS_SCAN = 300  # dialogs looked through when the user names a person


class TgFloodWait(Exception):
    def __init__(self, seconds: int) -> None:
        super().__init__("flood wait")
        self.seconds = seconds


class PasswordNeeded(Exception):
    """The account has 2FA: the QR scan worked, the cloud password is still required."""


class WrongPassword(Exception):
    pass


class BadPhone(Exception):
    """Telegram rejected the phone number."""


class WrongCode(Exception):
    pass


class CodeExpired(Exception):
    pass


class PhotoUnavailable(Exception):
    """The photo is gone, is not a photo any more, or is over the size limit."""


@dataclass
class IncomingMessage:
    chat: ChatInfo
    chat_title: str
    sender_name: str
    msg_id: int
    text: str
    voice_seconds: int | None  # None = not a voice message
    service: bool  # joins, calls, pins, ...
    is_archived: IsArchived
    download_voice: Callable[[], Awaitable[bytes]]  # into memory, never to disk
    voice_bytes: int = 0  # size announced by Telegram, checked before downloading
    photo: bool = False  # `text` is then the caption; bytes only via TgClient.download_photo
    # F28, a group message. ``sender_id`` comes with the update; the two callables ask Telegram
    # and are called only after the privacy cutoff (INV-6): the number of members of the group
    # (None: unknown) and the sender of the message this one replies to (None: no reply).
    sender_id: str = ""
    member_count: Callable[[], Awaitable[int | None]] | None = None
    reply_sender_id: Callable[[], Awaitable[str | None]] | None = None


@dataclass(frozen=True)
class RecentMessage:
    sender: str  # "" when Telegram gave no name
    text: str  # text with a [voice] / [photo] mark; media bytes are never fetched
    from_me: bool
    msg_id: int = 0
    at: datetime | None = None  # when it was sent (aware); None: not known


@dataclass(frozen=True)
class Dialog:
    """One row of the phone's chat picker: names and ids only, never a message."""

    chat_id: str  # marked id
    title: str
    kind: ChatKind
    usernames: tuple[str, ...] = ()


@dataclass(frozen=True)
class Folder:
    """A Telegram folder (dialog filter): names and ids only. A chat is in it when its marked id
    is listed in ``chat_ids``, or its kind is in ``kinds`` (a category folder: "Groups", "Contacts")
    and it is not in ``excluded``."""

    id: int
    title: str
    chat_ids: frozenset[str] = frozenset()
    kinds: frozenset[ChatKind] = frozenset()
    excluded: frozenset[str] = frozenset()

    def has(self, chat: ChatInfo) -> bool:
        ids = {str(chat.marked_id), str(chat.id)}
        if ids & self.excluded:
            return False
        return bool(ids & self.chat_ids) or chat.kind in self.kinds


class QrSession(Protocol):
    @property
    def url(self) -> str: ...

    async def wait(self) -> None:
        """Until the code is scanned. ``TimeoutError`` = expired (call ``recreate``);
        ``PasswordNeeded`` = scanned, 2FA password required."""
        ...

    async def recreate(self) -> None: ...


class TgClient(Protocol):
    async def connect(self) -> None: ...
    async def disconnect(self) -> None: ...
    async def log_out(self) -> None:
        """End this session on Telegram's side too (the plugin's duplicate of a known account)."""
        ...

    async def is_authorized(self) -> bool: ...
    async def my_id(self) -> int:
        """Telegram user id of the signed-in account (the owner of this Helmi)."""
        ...

    async def my_profile(self) -> tuple[str | None, tuple[str, ...]]:
        """The account's username (no @) and the names people call the user by (F28)."""
        ...

    async def my_lang(self) -> str | None:
        """The language code of the Telegram app of this account (``lang_code``), if it is known."""
        ...

    async def qr_login(self) -> QrSession: ...
    async def sign_in_password(self, password: str) -> None:
        """Raises ``WrongPassword``."""
        ...

    async def send_code(self, phone: str) -> str:
        """Phone fallback, step 1: Telegram sends a code to the account. Returns the
        ``phone_code_hash``. Raises ``BadPhone``, ``TgFloodWait``."""
        ...

    async def sign_in_code(self, phone: str, code: str, code_hash: str) -> None:
        """Phone fallback, step 2. Raises ``WrongCode``, ``CodeExpired``, ``TgFloodWait``,
        ``PasswordNeeded`` (2FA: then ``sign_in_password``)."""
        ...

    def on_message(self, handler: Callable[[IncomingMessage], Awaitable[None]]) -> None: ...

    def on_outgoing(self, handler: Callable[[IncomingMessage], Awaitable[None]]) -> None:
        """The user's own messages (from any of their devices), same shape as incoming ones."""
        ...

    def on_typing(self, handler: Callable[[str], Awaitable[None]]) -> None:
        """``handler(chat_id)`` whenever someone types or records a voice message in a chat."""
        ...

    async def chat_info(self, chat_id: str) -> ChatInfo: ...
    async def is_archived(self, chat_id: str) -> bool: ...
    async def read_outbox_max_id(self, chat_id: str) -> int:
        """Highest id of our own messages in this chat that the other side has read (0: none)."""
        ...

    async def title(self, chat_id: str) -> str: ...
    async def find_chats(self, name: str) -> list[tuple[str, str]]:
        """Dialogs whose title contains ``name`` (case-insensitive): (marked chat id, title)."""
        ...

    async def list_dialogs(self, query: str, limit: int) -> list[Dialog]:
        """At most ``limit`` dialogs (newest first) whose title contains ``query`` (empty: all)."""
        ...

    async def folders(self) -> list[Folder]:
        """The user's Telegram folders (F27); the archive and the default "all chats" are not."""
        ...

    async def send_text(self, chat_id: str, text: str, reply_to: int | None) -> int: ...
    async def send_link(self, chat_id: str, url: str, text: str | None) -> int: ...
    async def my_recent_texts(self, chat_id: str, limit: int, scan: int) -> list[str]:
        """The user's own latest plain texts in this one chat, newest first, at most ``limit``,
        looking at no more than ``scan`` latest messages. Never downloads media."""
        ...

    async def recent_messages(self, chat_id: str, limit: int) -> list[RecentMessage]:
        """The last ``limit`` messages of this one chat, oldest first: text and [voice] /
        [photo] marks only. Never downloads media."""
        ...

    async def messages_between(
        self, chat_id: str, first_id: int, last_id: int, limit: int
    ) -> list[RecentMessage]:
        """Messages of this one chat with ``first_id <= id <= last_id`` (both ends included),
        the newest ``limit`` of them, oldest first. Same text rules as ``recent_messages``."""
        ...

    async def download_photo(self, chat_id: str, msg_id: int, max_bytes: int) -> bytes:
        """The one photo of one message, into memory (never to disk): only for the explicit
        "Look at photo" action. Raises ``PhotoUnavailable``."""
        ...


def _peer(chat_id: str) -> int | str:
    try:
        return int(chat_id)
    except ValueError:
        return chat_id  # username


def chat_info_of(entity: Any) -> ChatInfo:
    """Telethon entity -> ChatInfo. ``Channel.megagroup`` is a group; only ``broadcast`` is a
    channel (note ``event.is_channel`` is True for supergroups too)."""
    names = [getattr(entity, "username", None)]
    names += [u.username for u in getattr(entity, "usernames", None) or []]
    is_self = bool(getattr(entity, "is_self", False))
    if isinstance(entity, types.User):
        if entity.id == TELEGRAM_SERVICE_USER_ID:
            kind = "service"
        else:
            kind = "bot" if entity.bot else "private"
    elif isinstance(entity, types.Channel):
        kind = "channel" if entity.broadcast else "group"
    else:
        kind = "group"
    return ChatInfo(
        kind, entity.id, utils.get_peer_id(entity), tuple(n for n in names if n), is_self
    )


class _Qr:
    def __init__(self, qr: Any, after_login: Callable[[], None]) -> None:
        self._qr, self._after = qr, after_login

    @property
    def url(self) -> str:
        return self._qr.url

    async def wait(self) -> None:
        try:
            await self._qr.wait()
            self._after()  # the session is saved now: re-check its permissions
        except errors.SessionPasswordNeededError:
            raise PasswordNeeded from None

    async def recreate(self) -> None:
        await self._qr.recreate()


class TelethonClient:
    def __init__(self, settings: Settings) -> None:
        path = self._path = settings.telegram_session_path
        lock_session(path)
        # flood_sleep_threshold=0: Telethon would otherwise sleep through any FloodWait up to 60 s
        # by itself, hiding it from tg_floodwait_max_seconds (telegrambaseclient.py, default 60).
        self._c = TelegramClient(
            str(path),
            int(settings.telegram_api_id),
            settings.telegram_api_hash.get_secret_value(),
            flood_sleep_threshold=0,
        )
        # INV-8: Telethon parses markdown by default (**a** -> a, a link's __ vanish); what went
        # out must be byte for byte what the glasses showed, so no parsing in any send_*.
        self._c.parse_mode = None  # pyright: ignore[reportAttributeAccessIssue]

    async def connect(self) -> None:
        await self._c.connect()
        lock_session(self._path)

    async def disconnect(self) -> None:
        await self._c.disconnect()  # pyright: ignore[reportGeneralTypeIssues]

    async def log_out(self) -> None:
        await self._c.log_out()  # pyright: ignore[reportGeneralTypeIssues]

    async def is_authorized(self) -> bool:
        ok = await self._c.is_user_authorized()
        lock_session(self._path)
        return ok

    async def my_id(self) -> int:
        me: Any = await self._c.get_me()
        return int(me.id)

    async def my_profile(self) -> tuple[str | None, tuple[str, ...]]:
        me: Any = await self._c.get_me()
        names = tuple(n for n in (me.first_name, me.last_name) if n)
        return me.username or None, names

    async def my_lang(self) -> str | None:
        me: Any = await self._c.get_me()
        return getattr(me, "lang_code", None) or None

    async def qr_login(self) -> QrSession:
        return _Qr(await self._c.qr_login(), lambda: lock_session(self._path))

    async def sign_in_password(self, password: str) -> None:
        try:
            await self._c.sign_in(password=password)
            lock_session(self._path)
        except errors.PasswordHashInvalidError:
            raise WrongPassword from None

    async def send_code(self, phone: str) -> str:
        try:
            return (await self._c.send_code_request(phone)).phone_code_hash
        except (errors.PhoneNumberInvalidError, errors.PhoneNumberBannedError):
            raise BadPhone from None
        except errors.FloodWaitError as e:
            raise TgFloodWait(e.seconds) from None

    async def sign_in_code(self, phone: str, code: str, code_hash: str) -> None:
        try:
            await self._c.sign_in(phone, code, phone_code_hash=code_hash)
            lock_session(self._path)
        except errors.SessionPasswordNeededError:
            raise PasswordNeeded from None
        except (errors.PhoneCodeInvalidError, errors.PhoneCodeEmptyError):
            raise WrongCode from None
        except errors.PhoneCodeExpiredError:
            raise CodeExpired from None
        except errors.FloodWaitError as e:
            raise TgFloodWait(e.seconds) from None

    def on_message(self, handler: Callable[[IncomingMessage], Awaitable[None]]) -> None:
        self._subscribe(handler, events.NewMessage(incoming=True))

    def on_outgoing(self, handler: Callable[[IncomingMessage], Awaitable[None]]) -> None:
        self._subscribe(handler, events.NewMessage(outgoing=True))

    def _subscribe(
        self, handler: Callable[[IncomingMessage], Awaitable[None]], builder: Any
    ) -> None:
        async def cb(event: Any) -> None:
            chat = await event.get_chat()
            if chat is None:
                return
            sender = await event.get_sender()
            msg = event.message
            peer = utils.get_peer_id(chat)

            async def members() -> int | None:
                n = getattr(chat, "participants_count", None)
                if n is None and getattr(chat, "megagroup", False):  # an update carries no count
                    full: Any = await self._c(functions.channels.GetFullChannelRequest(chat))
                    n = getattr(full.full_chat, "participants_count", None)
                return int(n) if n is not None else None

            async def reply_sender() -> str | None:
                if not msg.is_reply:
                    return None
                r = await msg.get_reply_message()
                return str(r.sender_id) if r is not None and r.sender_id is not None else None

            await handler(
                IncomingMessage(
                    chat=chat_info_of(chat),
                    chat_title=utils.get_display_name(chat),
                    sender_name=utils.get_display_name(sender or chat),
                    msg_id=msg.id,
                    text=msg.raw_text or "",
                    voice_seconds=(msg.file.duration or 0) if msg.voice else None,
                    voice_bytes=(msg.file.size or 0) if msg.voice else 0,
                    photo=bool(msg.photo),
                    service=msg.action is not None,
                    is_archived=lambda: self.is_archived(str(peer)),
                    download_voice=lambda: msg.download_media(file=bytes),
                    sender_id=str(event.sender_id or ""),
                    member_count=members,
                    reply_sender_id=reply_sender,
                )
            )

        self._c.add_event_handler(cb, builder)

    def on_typing(self, handler: Callable[[str], Awaitable[None]]) -> None:
        async def cb(event: Any) -> None:
            if event.typing or event.recording:  # `chat_id` is the marked id, as in chat_info_of
                await handler(str(event.chat_id))

        self._c.add_event_handler(cb, events.UserUpdate())

    async def chat_info(self, chat_id: str) -> ChatInfo:
        return chat_info_of(await self._c.get_entity(_peer(chat_id)))

    async def is_archived(self, chat_id: str) -> bool:
        peer = types.InputDialogPeer(await self._c.get_input_entity(_peer(chat_id)))
        res = await self._c(functions.messages.GetPeerDialogsRequest([peer]))
        return bool(res.dialogs) and res.dialogs[0].folder_id == ARCHIVE_FOLDER_ID

    async def read_outbox_max_id(self, chat_id: str) -> int:
        peer = types.InputDialogPeer(await self._c.get_input_entity(_peer(chat_id)))
        res = await self._c(functions.messages.GetPeerDialogsRequest([peer]))
        return int(res.dialogs[0].read_outbox_max_id) if res.dialogs else 0

    async def title(self, chat_id: str) -> str:
        return utils.get_display_name(await self._c.get_entity(_peer(chat_id)))

    async def find_chats(self, name: str) -> list[tuple[str, str]]:
        want = name.strip().lower()
        out: list[tuple[str, str]] = []
        if not want:
            return out
        async for d in self._c.iter_dialogs(limit=DIALOGS_SCAN):
            if want in (d.name or "").lower():
                out.append((str(utils.get_peer_id(d.entity)), d.name))
        return out

    async def list_dialogs(self, query: str, limit: int) -> list[Dialog]:
        want = query.strip().lower()
        out: list[Dialog] = []
        async for d in self._c.iter_dialogs(limit=limit):  # ponytail: search sees only `limit`
            if want in (d.name or "").lower():
                i = chat_info_of(d.entity)
                out.append(Dialog(str(i.marked_id), d.name, i.kind, i.usernames))
        return out

    async def folders(self) -> list[Folder]:
        got = await self._c(functions.messages.GetDialogFiltersRequest())
        out: list[Folder] = []
        for f in getattr(got, "filters", got):
            if not isinstance(f, types.DialogFilter | types.DialogFilterChatlist):
                continue  # DialogFilterDefault: "all chats"
            title = getattr(f.title, "text", f.title)
            ids = frozenset(str(utils.get_peer_id(p)) for p in [*f.pinned_peers, *f.include_peers])
            kinds: set[ChatKind] = set()
            # ponytail: Telegram's contacts / non-contacts both count as "private"
            if getattr(f, "contacts", None) or getattr(f, "non_contacts", None):
                kinds.add("private")
            if getattr(f, "groups", None):
                kinds.add("group")
            excl = frozenset(
                str(utils.get_peer_id(p)) for p in getattr(f, "exclude_peers", None) or []
            )
            out.append(Folder(f.id, str(title), ids, frozenset(kinds), excl))
        return out

    async def send_text(self, chat_id: str, text: str, reply_to: int | None) -> int:
        try:
            return (await self._c.send_message(_peer(chat_id), text, reply_to=reply_to)).id  # pyright: ignore[reportArgumentType]
        except errors.FloodWaitError as e:
            raise TgFloodWait(e.seconds) from None

    async def send_link(self, chat_id: str, url: str, text: str | None) -> int:
        try:
            body = link_body(text, url)
            return (await self._c.send_message(_peer(chat_id), body, link_preview=True)).id
        except errors.FloodWaitError as e:
            raise TgFloodWait(e.seconds) from None

    async def my_recent_texts(self, chat_id: str, limit: int, scan: int) -> list[str]:
        # Telethon (client/messages.py, _MessagesIter): in a private chat Telegram ignores
        # ``from_user``, so Telethon filters on the client and keeps paging until ``limit`` own
        # messages are found, which can walk the whole history. So: plain history with a hard
        # cap of ``scan`` messages (one server request ``limit=scan``), own ones kept here.
        out: list[str] = []
        async for m in self._c.iter_messages(_peer(chat_id), limit=scan):
            # media (even with a caption) and service messages are skipped; a link preview is
            # not media for this purpose, the typed text is still the user's own
            if not m.out or m.action is not None:
                continue
            if m.media and not isinstance(m.media, types.MessageMediaWebPage):
                continue
            if m.raw_text:
                out.append(m.raw_text)
                if len(out) >= limit:
                    break
        return out

    async def download_photo(self, chat_id: str, msg_id: int, max_bytes: int) -> bytes:
        m: Any = await self._c.get_messages(_peer(chat_id), ids=msg_id)
        if m is None or not m.photo or (m.file.size or 0) > max_bytes:
            raise PhotoUnavailable
        data = await m.download_media(file=bytes)
        if not isinstance(data, bytes) or len(data) > max_bytes:
            raise PhotoUnavailable
        return data

    async def recent_messages(self, chat_id: str, limit: int) -> list[RecentMessage]:
        return await self._read(chat_id, limit)

    async def messages_between(
        self, chat_id: str, first_id: int, last_id: int, limit: int
    ) -> list[RecentMessage]:
        # Telethon's min_id / max_id are exclusive: widen by one to keep both ends
        return await self._read(chat_id, limit, first_id - 1, last_id + 1)

    async def _read(
        self, chat_id: str, limit: int, min_id: int = 0, max_id: int = 0
    ) -> list[RecentMessage]:
        out: list[RecentMessage] = []
        async for m in self._c.iter_messages(
            _peer(chat_id), limit=limit, min_id=min_id, max_id=max_id
        ):
            if m.action is not None:
                continue
            text = m.raw_text or ""
            if m.voice:
                text = f"{VOICE_MARK} {text}".strip()
            elif m.photo:
                text = f"{PHOTO_MARK} {text}".strip()
            if not text:
                continue  # sticker, file without caption, ...
            name = utils.get_display_name(m.sender) if m.sender else ""
            out.append(RecentMessage(name, text, bool(m.out), m.id, m.date))
        return out[::-1]
