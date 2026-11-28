"""Replay mode: no models. A recorded scenario (``tools/replay/*.jsonl``) is played back through
the same Hub calls the real agent will use. Format: ``tools/replay/README.md``.

Logs carry record kinds and ids only, never message text.
"""

import asyncio
import json
import logging
import time
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError, model_validator
from ulid import ULID

from nod.agent.factory import SLOT_ORDER, FactoryDraft
from nod.agent.runtime import AgentError
from nod.agent.spec import (
    SLOT_FIELDS,
    AgentDraft,
    Builder,
    EditOut,
    FactoryOption,
    FactoryQuestion,
    FactoryRaw,
    PersonaHint,
    _DoesOut,  # pyright: ignore[reportPrivateUsage]
)
from nod.agents import AgentDetail
from nod.executor import ExecResult
from nod.gateway import Clock, Hub
from nod.ingest import Purpose
from nod.schemas import Action, Card, DraftAnswer, Item, ItemState
from nod.trial import TrialResult

log = logging.getLogger(__name__)


class ScenarioError(ValueError):
    """Bad scenario file; the message starts with ``<file>:<line>``."""


class _Rec(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class CardSpec(_Rec):
    from_: str = Field(alias="from")
    gist: str
    proposal: str
    preview: str
    actions: list[Action]
    id: str | None = None  # seed cards only: a fixed id so an item can point at the card
    agent_id: str | None = None  # 'errands' for errand cards (no second bot message for them)
    incoming: str | None = None  # series text for the glasses; kept in memory only (INV-5)

    def build(self, card_id: str, now: datetime, source: Literal["incoming", "command"]) -> Card:
        return Card.model_validate(
            {
                "id": card_id, "version": 1, "status": "pending", "created_at": now,
                "source": source, **self.model_dump(by_alias=True, exclude={"id", "incoming"}),
            }
        )  # fmt: skip

    @model_validator(mode="after")
    def _budgets(self) -> Self:
        self.build("x", datetime.min, "incoming")  # length budgets live in Card only
        return self


class EditSpec(_Rec):
    gist: str | None = None
    proposal: str | None = None
    preview: str | None = None
    actions: list[Action] | None = None


class DoneSpec(_Rec):
    line: str  # item.line / item.now once the card has been executed
    now: str


class ItemSpec(_Rec):
    id: str
    agent_id: str
    title: str
    with_: str | None = Field(None, alias="with")
    line: str
    state: ItemState
    was: str
    now: str
    ask: str | None = None
    act: str | None = None
    card_id: str | None = None
    on_done: DoneSpec | None = None  # replay only: how the item ends when its card is sent

    def build(self, now: datetime) -> Item:
        return Item.model_validate(
            {**self.model_dump(by_alias=True, exclude={"on_done"}), "updated_at": now}
        )


class Meta(_Rec):
    t: Literal["meta"]
    now: datetime  # with offset; becomes the app clock

    @model_validator(mode="after")
    def _aware(self) -> Self:
        if self.now.tzinfo is None:
            raise ValueError("meta.now needs a UTC offset")
        return self


class _Playable(_Rec):
    steps: list[Annotated[str, Field(max_length=32)]] = []  # agent.step texts
    delay_ms: int = Field(0, ge=0)  # pause before each step and before the card(s)


class Incoming(_Playable):
    t: Literal["incoming"]
    chat: str | None = None  # None = any chat
    match: str | None = None  # substring of text (or of voice_fixture), case-insensitive
    text: str | None = None  # what play.py sends to /api/dev/inject: exactly one of text/fixture
    voice_fixture: str | None = None
    writing_ms: int = Field(0, ge=0)  # series still being typed: Status.incoming=1 + incoming_from
    card: CardSpec

    @model_validator(mode="after")
    def _one_source(self) -> Self:
        if (self.text is None) == (self.voice_fixture is None):
            raise ValueError("give exactly one of text, voice_fixture")
        return self


class Command(_Playable):
    t: Literal["command"]
    match: str | None = None
    cards: list[CardSpec] = Field(min_length=1)


class Voice(_Playable):
    t: Literal["voice"]
    purpose: Purpose
    cards: list[CardSpec] = []  # purpose=command
    edit: EditSpec | None = None  # purpose=edit

    @model_validator(mode="after")
    def _shape(self) -> Self:
        if (self.purpose == "command") != bool(self.cards) or (self.purpose == "edit") != bool(
            self.edit
        ):
            raise ValueError("voice command needs cards, voice edit needs edit (and not both)")
        return self


class Seed(_Rec):
    """State that exists before the first client connects: items and their pending cards."""

    t: Literal["seed"]
    items: list[ItemSpec] = []
    cards: list[CardSpec] = Field([])

    @model_validator(mode="after")
    def _ids(self) -> Self:
        if any(c.id is None for c in self.cards):
            raise ValueError("seed cards need an id")
        for c in self.cards:
            c.build(c.id or "", datetime.min, "command")
        for i in self.items:
            i.build(datetime.min)
        return self


class Files(_Rec):
    """Files already in the knowledge base («Files» of Helmi Memory) before the first client."""

    t: Literal["files"]
    names: list[str] = Field(min_length=1)


class Created(_Rec):
    """What exists under a new agent once it is created (their agent_id is set then)."""

    items: list[ItemSpec] = []
    cards: list[CardSpec] = []

    @model_validator(mode="after")
    def _ids(self) -> Self:
        if any(c.id is None for c in self.cards):
            raise ValueError("created cards need an id")
        return self


class AgentDraftRec(_Rec):
    """Hold on the home screen: ``say`` is what STT would return (PCM is ignored)."""

    t: Literal["agent_draft"]
    say: str
    draft: AgentDraft
    created: Created = Created()
    trial: TrialResult | None = None  # the recorded trial run (replay has no Telegram to run it)
    persona: PersonaHint | None = None  # the recorded character (no model to choose one)


class AgentEditRec(_Rec):
    """Hold inside an agent: the recorded rewrite and the same card drafted again (INV-8)."""

    t: Literal["agent_edit"]
    say: str
    edit: EditOut
    card: EditSpec

    @model_validator(mode="after")
    def _card(self) -> Self:
        if self.card.preview is None or not self.card.actions:
            raise ValueError("card needs preview and actions")
        return self


Rec = Incoming | Command | Voice | Seed | Files | AgentDraftRec | AgentEditRec
Record = Annotated[Rec, Field(discriminator="t")]
_record = TypeAdapter[Rec](Record)


class Scenario:
    def __init__(self, meta: Meta, records: list[Rec]) -> None:
        self.meta, self.records = meta, records

    def clock(self) -> Clock:
        """meta.now plus monotonic time elapsed since this call."""
        t0 = time.monotonic()
        return lambda: self.meta.now + timedelta(seconds=time.monotonic() - t0)


def load_scenario(path: Path) -> Scenario:
    meta: Meta | None = None
    records: list[Rec] = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as e:
        raise ScenarioError(f"{path}: cannot read ({type(e).__name__})") from None
    for n, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            data: Any = json.loads(line)
            if meta is None:
                meta = Meta.model_validate(data)
            else:
                records.append(_record.validate_python(data))
        except (json.JSONDecodeError, ValidationError) as e:
            raise ScenarioError(f"{path}:{n}: {_why(e)}") from None
    if meta is None:
        raise ScenarioError(f"{path}:1: first line must be the meta record")
    return Scenario(meta, records)


def _why(e: Exception) -> str:
    if isinstance(e, ValidationError):  # location + message only, input values stay out
        return "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors())
    return f"invalid JSON ({e})"


class _ReplayBuilder(Builder):
    """No model: the recorded draft / rewrite answers (the same seam as the live Builder)."""

    def __init__(self, ing: "ReplayIngest") -> None:
        super().__init__(None, "replay")  # pyright: ignore[reportArgumentType]
        self._ing = ing

    async def draft(self, text: str) -> AgentDraft:
        rec = self._ing.take_say(AgentDraftRec, text)
        self._ing.made[rec.draft.spec.name] = rec
        self._ing.last_draft = rec
        return rec.draft

    async def factory(self, text: str, part_keys: dict[str, list[str]]) -> FactoryRaw:
        """The recorded (pre-F30) draft as the factory's raw answer: its i-th question takes the
        i-th slot, every slot open, the persona is the recorded hint (the code builds it)."""
        d = await self.draft(text)
        rec = self._ing.last_draft
        qs = [
            FactoryQuestion(
                slot=SLOT_ORDER[i], text=q.text,
                options=[FactoryOption(**o.model_dump(exclude_none=True)) for o in q.options],
            )
            for i, q in enumerate(d.questions)
        ]  # fmt: skip
        return FactoryRaw(
            spec=d.spec, understood=_DoesOut(does=d.understood.does),
            assumed=[a for f in SLOT_FIELDS.values() for a in f],
            complexity="complex" if len(qs) > 1 else "simple", questions=qs,
            persona=(rec.persona if rec else None) or PersonaHint(),
        )  # fmt: skip

    async def edit(self, instruction: str, rules: list[str], utterance: str) -> EditOut:
        rec = self._ing.take_say(AgentEditRec, utterance)
        self._ing.redo = rec.card
        return rec.edit


class ReplayIngest:
    """Ingest that answers with the next unused matching scenario record.

    ``scale`` multiplies every delay (0 in tests).
    """

    def __init__(self, hub: Hub, scenario: Scenario, scale: float = 1.0) -> None:
        self.hub, self.scale = hub, scale
        self._records = scenario.records
        self._text: dict[str, str] = {}  # card id -> series text (memory only)
        self._on_done: dict[str, DoneSpec] = {}  # item id -> its ending
        hub.incoming_text = self._text.get
        hub.executed = self._executed
        self._used: set[int] = set()
        self._open: tuple[int, str | None] = (0, None)  # open series, like live's counter
        hub.incoming = lambda: self._open
        self.made: dict[str, AgentDraftRec] = {}  # agent name -> its recorded draft
        self.last_draft: AgentDraftRec | None = None  # the record the last factory draft came from
        self.redo: EditSpec | None = None  # the card text for the edit just applied
        if any(isinstance(r, AgentDraftRec | AgentEditRec) for r in self._records):
            self._wire_agents()

    def _wire_agents(self) -> None:
        hub = self.hub
        hub.ctl.builder = _ReplayBuilder(self)
        hub.transcribe = self._transcribe
        hub.redraft = self._redraft
        made = hub.ctl.create_from_draft

        async def create(draft_id: str, answers: list[DraftAnswer]) -> AgentDetail | None:
            agent = await made(draft_id, answers)
            if agent is not None:
                await self._populate(agent)
            return agent

        hub.ctl.create_from_draft = create
        drafted = hub.ctl.factory_draft

        async def factory_draft(
            text: str,
        ) -> tuple[FactoryDraft, dict[str, Any] | None, str | None]:
            # No Telegram in replay: the recorded trial stands for the run, so the glasses can hire
            # (F30-4 on the demo path). A record without one stays unhireable, like live.
            d, res, err = await drafted(text)
            rec = self.last_draft
            if res is None and rec is not None and rec.trial is not None:
                return d, rec.trial.model_dump(mode="json"), None
            return d, res, err

        hub.ctl.factory_draft = factory_draft

    def take_say[R: AgentDraftRec | AgentEditRec](self, kind: type[R], text: str) -> R:
        for i, r in enumerate(self._records):
            if i not in self._used and isinstance(r, kind) and r.say.lower() in text.lower():
                self._used.add(i)
                return r
        raise AgentError("no_record")

    async def _transcribe(self, pcm: bytes) -> str:
        """The next unused spoken agent command, whatever the PCM holds."""
        for i, r in enumerate(self._records):
            if i not in self._used and isinstance(r, AgentDraftRec | AgentEditRec):
                return r.say
        return ""

    async def _populate(self, agent: AgentDetail) -> None:
        """The items and cards recorded under the new agent (an incoming message already there)."""
        rec = self.made.get(agent.spec.name)
        if rec is None:
            return
        now = self.hub.now()
        for c in rec.created.cards:
            cid = c.id or ""
            card = await self.hub.queue.create(
                c.build(cid, now, "incoming").model_copy(update={"agent_id": agent.id}), now
            )
            if c.incoming:
                self._text[cid] = c.incoming
            await self.hub.card_new(card)
        for i in rec.created.items:
            if i.on_done:
                self._on_done[i.id] = i.on_done
            await self.hub.item_put(i.build(now).model_copy(update={"agent_id": agent.id}))

    async def _redraft(self, agent_id: str) -> str | None:
        """The agent's pending card, same id, new text from the recorded edit."""
        redo, self.redo = self.redo, None
        mine = [
            c for c in await self.hub.queue.active()
            if c.status == "pending" and c.agent_id == agent_id
        ]  # fmt: skip
        if redo is None or not mine:
            return None
        card = mine[-1]
        begun = await self.hub.queue.begin_edit(card.id, card.version)
        if begun is None:
            return None
        await self.hub.card_update(begun)
        new = await self.hub.queue.set_pending(
            card.id, self.hub.now(), **{k: v for k, v in redo if v is not None}
        )
        if new is None:
            return None
        await self.hub.card_update(new)
        return card.id

    def _take[R: Incoming | Command | Voice](
        self, kind: type[R], ok: Callable[[R], bool]
    ) -> R | None:
        for i, r in enumerate(self._records):
            if i not in self._used and isinstance(r, kind) and ok(r):
                self._used.add(i)
                return r
        log.info("replay: no unused %s record matches", kind.__name__)
        return None

    async def _wait(self, rec: _Playable) -> None:
        await asyncio.sleep(rec.delay_ms / 1000 * self.scale)

    async def _think(self, rec: _Playable, card_id: str, from_: str) -> None:
        await self.hub.card_thinking(card_id, from_)
        for s in rec.steps:
            await self._wait(rec)
            await self.hub.agent_step(card_id, s)
        await self._wait(rec)

    async def seed(self) -> None:
        """Items and pending cards of every ``seed`` record, before the first client."""
        for r in self._records:
            if isinstance(r, Files):  # FakeDrive in replay: the phone's P6 lists real rows
                assert self.hub.memory is not None  # set by the app before the ingest
                for name in r.names:
                    await self.hub.memory.add_file(name, "application/pdf", b"%PDF-1.4 demo")
            if not isinstance(r, Seed):
                continue
            now = self.hub.now()
            for c in r.cards:
                cid = c.id or ""
                await self.hub.queue.create(c.build(cid, now, "command"), now)
                if c.incoming:
                    self._text[cid] = c.incoming
            for i in r.items:
                await self.hub.items.upsert(i.build(now))
                if i.on_done:
                    self._on_done[i.id] = i.on_done

    async def _executed(self, card_id: str, res: ExecResult) -> None:
        """What Errands does in live: the item behind the card ends with the receipt."""
        item = await self.hub.items.by_card(card_id)
        if item is None:
            return
        end = self._on_done.get(item.id)
        if res.ok and end is not None:
            upd = {
                "state": "done",
                "line": end.line,
                "now": end.now,
                "ask": None,
                "act": None,
                "card_id": None,
            }
            upd["receipt_id"] = res.receipt_id
        else:
            upd = {
                "state": "failed",
                "line": res.error[:46],
                "now": res.error,
                "ask": None,
                "act": None,
            }
        await self.hub.item_put(item.model_copy(update={**upd, "updated_at": self.hub.now()}))

    async def _publish(self, specs: list[CardSpec], ids: list[str], source: Any) -> None:
        for spec, cid in zip(specs, ids, strict=True):
            now = self.hub.now()
            card = await self.hub.queue.create(spec.build(cid, now, source), now)
            if spec.incoming:
                self._text[cid] = spec.incoming
            await self.hub.card_new(card)

    async def inject(self, chat: str, text: str | None, voice_fixture: str | None) -> None:
        hay = (text or voice_fixture or "").lower()
        rec = self._take(
            Incoming,
            lambda r: r.chat in (None, chat) and (r.match is None or r.match.lower() in hay),
        )
        if rec is None:
            return
        cid = str(ULID())
        self._open = (1, rec.card.from_[:24])
        await self.hub.push_status()
        await asyncio.sleep(rec.writing_ms / 1000 * self.scale)
        self._open = (1, None)  # series closed: in triage/agent, no name
        await self.hub.push_status()
        try:
            await self._think(rec, cid, rec.card.from_)
            await self._publish([rec.card], [cid], "incoming")
        finally:
            self._open = (0, None)
            await self.hub.push_status()

    async def _command(self, rec: Command | Voice) -> None:
        ids = [str(ULID()) for _ in rec.cards]
        await self._think(rec, ids[0], rec.cards[0].from_)
        await self._publish(rec.cards, ids, "command")

    async def command(self, text: str) -> None:
        low = text.lower()
        rec = self._take(Command, lambda r: r.match is None or r.match.lower() in low)
        if rec is not None:
            await self._command(rec)

    async def voice(self, purpose: Purpose, card_id: str | None, pcm: bytes) -> None:
        rec = self._take(Voice, lambda r: r.purpose == purpose)  # PCM ignored
        if purpose == "command":
            if rec is not None:
                await self._command(rec)
            return
        if card_id is None:
            return
        if rec is None or rec.edit is None:  # gateway already moved the card to thinking
            if card := await self.hub.queue.cancel_edit(card_id, self.hub.now()):
                await self.hub.card_update(card)
            return
        for s in rec.steps:
            await self._wait(rec)
            await self.hub.agent_step(card_id, s)
        await self._wait(rec)
        card = await self.hub.queue.set_pending(
            card_id, self.hub.now(), **{k: v for k, v in rec.edit if v is not None}
        )
        if card is not None:
            await self.hub.card_update(card)

    async def cancel_voice(self, purpose: Purpose, card_id: str | None) -> None:
        pass  # nothing is held between audio.start and audio.end


class ReplayOutbox:
    """The bot in replay: messages are kept here, never sent. The log has ids only (no text)."""

    def __init__(self) -> None:
        self.sent: list[str] = []

    async def send(self, text: str) -> int | None:
        self.sent.append(text)
        log.info("notify: message %d (%d chars)", len(self.sent), len(text))
        return len(self.sent)

    async def edit(self, message_id: int, text: str) -> bool:
        self.sent[message_id - 1] = text
        log.info("notify: message %d edited", message_id)
        return True
