"""Pydantic models mirroring docs/product/api-contract.md (v1); sync with glasses types.ts."""

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationInfo, field_validator

CardStatus = Literal[
    "thinking", "pending", "approved", "executing", "done", "failed", "skipped", "expired"
]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


# ── actions ──────────────────────────────────────────────────────────────────
class TgSendMessage(_Model):
    kind: Literal["tg.send_message"]
    chat_id: str
    chat_title: str
    text: str
    reply_to: int | None = None


class TgSendLink(_Model):
    kind: Literal["tg.send_link"]
    chat_id: str
    chat_title: str
    url: str
    text: str | None = None


class CalCreateEvent(_Model):
    kind: Literal["cal.create_event"]
    title: str
    start: datetime
    end: datetime
    attendees: list[str] | None = None


class GmailSend(_Model):
    """A reply to one email. Only ids and the user's own text: the recipient, subject and thread
    come from that mail when the executor sends, so a draft cannot change them (INV-5, INV-8)."""

    kind: Literal["gmail.send"]
    message_id: str
    to_name: str  # who it goes to, as the card shows it
    to_email: str  # the only address the reply is sent to: the sender of that mail
    text: str


class ReminderCreate(_Model):  # stretch
    kind: Literal["reminder.create"]
    text: str
    at: datetime


Action = Annotated[
    TgSendMessage | TgSendLink | CalCreateEvent | GmailSend | ReminderCreate,
    Field(discriminator="kind"),
]


# ── entities ─────────────────────────────────────────────────────────────────
GLASSES_REPLY_MAX = (
    100  # 3 lines of the glasses column (34 each): a longer reply is flagged ``long``
)
PREVIEW_MAX = 4096  # Telegram limit; a longer reply is rejected, never cut (spec-v2 §0.3)


def utf16_len(text: str) -> int:
    """Length in UTF-16 units: what zod `.max()` counts in the glasses (emoji = 2)."""
    return len(text.encode("utf-16-le")) // 2


def link_body(text: str | None, url: str) -> str:
    """What Telegram gets for a shared link: the one place that decides it, so the preview the user
    approves, the send and the receipt agree byte for byte (INV-8)."""
    return f"{text}\n{url}" if text else url


class Card(_Model):
    id: str  # ulid
    version: int = Field(ge=1)
    status: CardStatus
    created_at: datetime
    pending_at: datetime | None = None
    source: Literal["incoming", "command", "proactive", "catch_up"]
    from_: str = Field(alias="from", max_length=24)
    gist: str = Field(max_length=90)
    proposal: str = Field(max_length=40)
    preview: str
    actions: list[Action]
    queue_pos: int | None = None
    queue_total: int | None = None
    undo_ms: int | None = Field(default=None, ge=0)  # approved only: ms left in the undo window
    has_photo: bool | None = None  # present (true) only while "Look at photo" can work; not stored
    has_voice: bool | None = None  # present (true) when the series had a voice message; not stored
    parts: int = Field(default=1, ge=1)  # messages in the card's series; Split needs >= 2
    incoming: str | None = None  # raw text of the series for the glasses; memory + WS only (INV-5)
    agent_id: str | None = None  # whose draft: None = 'inbox', 'errands' or a custom agent id
    # F33, memory + WS only like ``incoming`` (the translation is the correspondent's text)
    translation: str | None = None  # the incoming text in ui_lang; only when need_translation
    reply_translation: str | None = None  # the draft in ui_lang, shown, never sent (INV-8)
    thread_lang: str | None = None  # language code of the chat, when known
    long: bool | None = None  # true (WS and REST only): the reply is over 3 glasses lines

    @field_validator("preview")
    @classmethod
    def _preview_fits(cls, v: str) -> str:
        if utf16_len(v) > PREVIEW_MAX:
            raise ValueError(f"preview is over {PREVIEW_MAX} UTF-16 units")
        return v


ItemState = Literal["needs_you", "working", "waiting", "done", "failed"]
IconKey = Literal[
    "inbox", "errands", "clients", "pitcher", "digest", "post", "calendar", "star", "generic"
]


ITEM_TITLE_MAX, ITEM_LINE_MAX, ITEM_WITH_MAX, ITEM_ACT_MAX = (
    46,
    46,
    20,
    24,
)  # UTF-16 units, as zod counts


class Item(_Model):
    """An agent's errand (screens S6/S7). Only agent phrases: ``was``/``now`` are never raw
    text of a correspondent (INV-5)."""

    id: str  # ulid
    agent_id: str
    title: str
    with_: str | None = Field(default=None, alias="with")
    line: str
    state: ItemState
    was: str
    now: str
    ask: str | None = None
    act: str | None = None  # short verb label of the S7 menu item ("Offer 16:30"), <= 24
    card_id: str | None = None
    receipt_id: str | None = None
    updated_at: datetime
    # F23: the item came down a chain of agents; step counts the agents so far (Inbox = 1)
    chain_id: str | None = None
    chain_step: int | None = None
    handed_from_agent: str | None = None

    @field_validator("title", "line", "with_", "act")
    @classmethod
    def _fits(cls, v: str | None, info: ValidationInfo) -> str | None:
        n = {
            "title": ITEM_TITLE_MAX,
            "line": ITEM_LINE_MAX,
            "with_": ITEM_WITH_MAX,
            "act": ITEM_ACT_MAX,
        }[str(info.field_name)]
        if v is not None and utf16_len(v) > n:
            raise ValueError(f"{info.field_name} is over {n} UTF-16 units")
        return v


class AgentTile(_Model):
    id: str
    name: str = Field(max_length=20)
    icon_key: IconKey
    line: str = Field(max_length=46)
    needs_you: int = Field(ge=0)
    paused: Literal[True] | None = None
    display_mode: Literal["cards", "compact", "prompter"] = "cards"  # F14, v2 CP4
    character: str | None = None  # hero key from persona (characters.md §3); None = by agent type
    # persona.avatar as is (F31b): a hero or a built face (``parts``) for the glasses to draw
    avatar: dict[str, Any] | None = None


class Receipt(_Model):
    """What went out: the user's own outgoing text, not a correspondent's (INV-5 untouched)."""

    id: str
    card_id: str
    kind: Literal["tg.message", "cal.event", "mail.message"]
    target: str = Field(max_length=24)
    at: datetime
    text: str
    ref: str
    read: bool | None = None

    @field_validator("text")
    @classmethod
    def _text_fits(cls, v: str) -> str:
        if utf16_len(v) > PREVIEW_MAX:
            raise ValueError(f"text is over {PREVIEW_MAX} UTF-16 units")
        return v


class AgentStep(_Model):
    card_id: str
    text: str = Field(max_length=32)


class Integrations(_Model):
    telegram: Literal["ok", "down"]
    calendar: Literal["ok", "down"]
    stt: Literal["ok", "down"]
    ai: Literal["ok", "down"]  # the agent engine (Anthropic key); down = no cards from messages


class Status(_Model):
    agent: Literal["live", "paused", "resting"]  # resting: the daily spend limit (F25-3)
    mode: Literal["mock", "live", "replay"]
    waiting: int
    done_today: int
    incoming: int  # series being collected or worked on (IDLE counter, decisions 25.11)
    incoming_from: str | None = None  # sender when exactly one series is still open, else absent
    hidden_today: int = 0  # F2-11: series hidden by triage today, a number only (INV-5)
    integrations: Integrations
    lang: Literal["en", "ru"] = "en"  # F21-1: interface language (phone settings), glasses follow


# ── WS payloads ──────────────────────────────────────────────────────────────
class Empty(_Model):
    pass


class RecentResult(_Model):
    """A card that finished (done/failed) within NOD_RECENT_RESULT_MINUTES; sent in hello."""

    card_id: str
    ok: bool
    summary: list[str]  # ok: lines for the DONE screen; failed: []
    error: str = Field(max_length=80)  # failed: short reason; ok: ''
    version: int = Field(ge=1)  # the card's current version: a retry decision carries it
    retry: Literal[True] | None = None  # failed and retryable (see card.failed.retry)


class HelloPayload(_Model):
    status: Status
    queue: list[Card]
    recent: list[RecentResult]
    now: datetime  # server clock; the replay client runs its clock from it
    agents: list[AgentTile] = Field(default_factory=lambda: [])
    items: list[Item] = Field(default_factory=lambda: [])  # open + done today


class CardThinkingPayload(_Model):
    card_id: str
    from_: str = Field(alias="from")


class CardDonePayload(_Model):
    card_id: str
    summary: list[str]
    receipt_id: str | None = None


class AgentsPayload(_Model):
    agents: list[AgentTile]


class GroupDigestPayload(_Model):
    """F28: one line about a group; the summary is the agent's own words."""

    chat_id: str
    title: str
    line: str
    mentions: int = Field(ge=0)


class CardFailedPayload(_Model):
    card_id: str
    error: str = Field(max_length=80)
    retry: Literal[True] | None = None


ErrorCode = Literal[
    "stale_card",
    "unknown_card",
    "unknown_item",
    "unknown_agent",
    "unknown_draft",
    "trial_required",
    "bad_request",
    "unauthorized",
    "internal",
]


class ErrorPayload(_Model):
    code: ErrorCode
    message: str


class CardDecidePayload(_Model):
    card_id: str
    decision: Literal["approve", "skip", "undo", "split", "retry"]
    version: int = Field(ge=1)


class CardLookPayload(_Model):
    card_id: str
    version: int = Field(ge=1)


class ItemActPayload(_Model):
    item_id: str


class ItemDismissPayload(_Model):
    item_id: str


class ChatStopReadingPayload(_Model):
    card_id: str  # F27: «stop reading this chat» from the card menu on the glasses


class PrivacyChangedPayload(_Model):
    mode: Literal["all", "all_except", "only_selected", "helmi_folder"]


class AudioStartPayload(_Model):
    purpose: Literal["command", "edit", "agent"]
    card_id: str | None = None
    agent_id: str | None = None
    item_id: str | None = None
    context: str | None = (
        None  # v2 CP4: purpose=command: "home" (create agent) or an agent id (edit)
    )
    sample_rate: Literal[16000]


class ClientStatePayload(_Model):
    foreground: bool


class AgentSetPayload(_Model):
    state: Literal["live", "paused"]


class DraftAnswer(_Model):
    question: int
    option: int | None  # None = "skip": the default stays


class AgentCreatePayload(_Model):
    draft_id: str
    answers: list[DraftAnswer] = Field(default_factory=lambda: list[DraftAnswer]())


class AgentRollbackPayload(_Model):
    agent_id: str
    history_id: str


# ── WS envelopes {type, payload} ─────────────────────────────────────────────
class HelloEvent(_Model):
    type: Literal["hello"]
    payload: HelloPayload


class StatusEvent(_Model):
    type: Literal["status"]
    payload: Status


class CardThinkingEvent(_Model):
    type: Literal["card.thinking"]
    payload: CardThinkingPayload


class AgentStepEvent(_Model):
    type: Literal["agent.step"]
    payload: AgentStep


class CardNewEvent(_Model):
    type: Literal["card.new"]
    payload: Card


class CardUpdateEvent(_Model):
    type: Literal["card.update"]
    payload: Card


class CardDoneEvent(_Model):
    type: Literal["card.done"]
    payload: CardDonePayload


class CardFailedEvent(_Model):
    type: Literal["card.failed"]
    payload: CardFailedPayload


class GroupDigestEvent(_Model):
    type: Literal["group.digest"]
    payload: GroupDigestPayload


class AgentHandoffPayload(_Model):
    """F23: one agent handed a task to another (a toast on the glasses); ``line`` is the phrase."""

    chain_id: str
    from_: str = Field(alias="from")
    to: str
    item_id: str
    line: str = Field(max_length=46)


class AgentHandoffEvent(_Model):
    type: Literal["agent.handoff"]
    payload: AgentHandoffPayload


class AgentsEvent(_Model):
    type: Literal["agents"]
    payload: AgentsPayload


class ItemUpsertEvent(_Model):
    type: Literal["item.upsert"]
    payload: Item


class ErrorEvent(_Model):
    type: Literal["error"]
    payload: ErrorPayload


class PongEvent(_Model):
    type: Literal["pong"]
    payload: Empty


class CardDecideEvent(_Model):
    type: Literal["card.decide"]
    payload: CardDecidePayload


class CardLookEvent(_Model):
    type: Literal["card.look"]
    payload: CardLookPayload


class ItemActEvent(_Model):
    type: Literal["item.act"]
    payload: ItemActPayload


class ItemDismissEvent(_Model):
    type: Literal["item.dismiss"]
    payload: ItemDismissPayload


class ChatStopReadingEvent(_Model):
    type: Literal["chat.stop_reading"]
    payload: ChatStopReadingPayload


class PrivacyChangedEvent(_Model):
    type: Literal["privacy.changed"]
    payload: PrivacyChangedPayload


class AudioStartEvent(_Model):
    type: Literal["audio.start"]
    payload: AudioStartPayload


class AudioEndEvent(_Model):
    type: Literal["audio.end"]
    payload: Empty


class AudioCancelEvent(_Model):
    type: Literal["audio.cancel"]
    payload: Empty


class AgentSetEvent(_Model):
    type: Literal["agent.set"]
    payload: AgentSetPayload


class AgentCreateEvent(_Model):
    type: Literal["agent.create"]
    payload: AgentCreatePayload


class AgentRollbackEvent(_Model):
    type: Literal["agent.rollback"]
    payload: AgentRollbackPayload


class ClientStateEvent(_Model):
    type: Literal["client.state"]
    payload: ClientStatePayload


class QueueClearEvent(_Model):
    type: Literal["queue.clear"]
    payload: Empty


class PingEvent(_Model):
    type: Literal["ping"]
    payload: Empty


ServerEvent = Annotated[
    HelloEvent
    | StatusEvent
    | CardThinkingEvent
    | AgentStepEvent
    | CardNewEvent
    | CardUpdateEvent
    | CardDoneEvent
    | CardFailedEvent
    | AgentsEvent
    | AgentHandoffEvent
    | GroupDigestEvent
    | ItemUpsertEvent
    | PrivacyChangedEvent
    | ErrorEvent
    | PongEvent,
    Field(discriminator="type"),
]

ClientEvent = Annotated[
    CardDecideEvent
    | CardLookEvent
    | ItemActEvent
    | ItemDismissEvent
    | ChatStopReadingEvent
    | AudioStartEvent
    | AudioEndEvent
    | AudioCancelEvent
    | AgentSetEvent
    | AgentCreateEvent
    | AgentRollbackEvent
    | ClientStateEvent
    | QueueClearEvent
    | PingEvent,
    Field(discriminator="type"),
]

server_event_adapter: TypeAdapter[ServerEvent] = TypeAdapter(ServerEvent)
client_event_adapter: TypeAdapter[ClientEvent] = TypeAdapter(ClientEvent)


# ── REST bodies ──────────────────────────────────────────────────────────────
class PairStart(_Model):
    pair_id: str
    code: str = Field(pattern=r"^\d{6}$")


class PairConfirmRequest(_Model):
    code: str = Field(pattern=r"^\d{6}$")


class PairWaiting(_Model):
    status: Literal["waiting"]


class PairPaired(_Model):
    status: Literal["paired"]
    token: str


PairStatus = Annotated[PairWaiting | PairPaired, Field(discriminator="status")]
pair_status_adapter: TypeAdapter[PairStatus] = TypeAdapter(PairStatus)


class DecideRequest(_Model):
    version: int = Field(ge=1)
