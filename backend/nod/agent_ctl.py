"""Agents by words (F11, F12): what the glasses voice and the phone page ask the Hub to do.

Draft a spec from a phrase, create the agent, edit it by a spoken remark (history + the pending
card is redrafted), roll back. The model only writes the spec text; nothing here sends anything.
"""

from collections import OrderedDict
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Literal

from ulid import ULID

from nod.adapters.tg_client import Dialog
from nod.agent.runtime import AgentError
from nod.agent.spec import (
    UNDERSTOOD_MAX,
    AgentDraft,
    AgentSpec,
    Builder,
    apply_answers,
    scope_line,
)
from nod.agents import AgentDetail, Source
from nod.display import fit
from nod.schemas import DraftAnswer

if TYPE_CHECKING:
    from nod.gateway import Hub

DRAFTS_KEEP = 8  # drafts waiting for a tap on the glasses (memory only)


class AgentCtl:
    def __init__(self, hub: "Hub") -> None:
        self.hub = hub
        self.builder: Builder | None = None  # None: no Anthropic key
        self._drafts = OrderedDict[str, AgentDraft]()
        self.dialogs: Callable[[str, int], Awaitable[list[Dialog]]] | None = None  # live only

    async def resolve(self, spec: AgentSpec) -> tuple[AgentSpec, list[str]]:
        """Chat names of a ``chats`` scope -> chat ids by an EXACT, unique title among the
        private chats and groups of the user's Telegram. Names that cannot be resolved stay as
        names (a group still matches by title, a private chat never does) and are returned."""
        sc = spec.scope
        if sc.kind != "chats" or not sc.chat_names:
            return spec, []
        ids, unresolved = list(sc.chat_ids), list[str]()
        for name in sc.chat_names:
            found: list[Dialog] = []
            try:
                if self.dialogs:
                    found = await self.dialogs(name, self.hub.settings.phone_dialogs_max)
            except Exception:  # Telegram down or flood-waiting: the names stay unresolved
                pass
            same = [
                d for d in found
                if d.kind in ("private", "group") and d.title.casefold() == name.casefold()
            ]  # fmt: skip
            if len(same) == 1:
                ids.append(same[0].chat_id)
            else:
                unresolved.append(name)
        scope = sc.model_copy(update={"chat_ids": list(dict.fromkeys(ids))})
        return spec.model_copy(update={"scope": scope}), unresolved

    async def draft(self, text: str) -> AgentDraft:
        """AgentError: no model, or the model's answer does not fit the schema. Chat names are
        resolved here; a name that is not found changes the «where» line and counts as assumed."""
        if self.builder is None:
            raise AgentError("ai_off")
        d = await self.builder.draft(text)
        spec, unresolved = await self.resolve(d.spec)
        if not unresolved:
            return d.model_copy(update={"spec": spec})
        where = scope_line(self.hub.settings.ui_lang, spec.scope, unresolved)
        return d.model_copy(
            update={
                "spec": spec,
                "understood": d.understood.model_copy(update={"where": fit(where, UNDERSTOOD_MAX)}),
                "assumed": list(dict.fromkeys([*d.assumed, "scope"])),
            }
        )

    async def on_command(self, text: str, context: str) -> None:
        """A spoken command with a screen context: ``home`` creates, an agent id edits."""
        if context == "home":
            draft = await self.draft(text)
            draft_id = str(ULID())
            self._drafts[draft_id] = draft
            while len(self._drafts) > DRAFTS_KEEP:
                self._drafts.popitem(last=False)
            body = draft.model_dump(
                mode="json", exclude_none=True
            )  # optional means absent on the wire
            await self.hub.publish("agent.draft", {"draft_id": draft_id, **body})
        else:
            await self.edit(context, text, "glasses")

    async def create(self, spec: AgentSpec, via: Literal["voice", "phone"]) -> AgentDetail:
        """ValueError: the name is taken or the instruction is empty."""
        spec, _ = await self.resolve(spec)
        agent = await self.hub.book.create(spec, via, self.hub.now())
        await self.hub.push_agents()
        return agent

    async def create_from_draft(
        self, draft_id: str, answers: list[DraftAnswer]
    ) -> AgentDetail | None:
        """None: no such draft (forgotten after a restart or by newer ones)."""
        draft = self._drafts.get(draft_id)
        if draft is None:
            return None
        spec, _ = await self.resolve(
            apply_answers(draft, [(a.question, a.option) for a in answers])
        )
        # ValueError (name taken): the draft stays for a retry
        agent = await self.hub.book.create(spec, "voice", self.hub.now())
        del self._drafts[draft_id]
        await self.hub.publish("agent.created", {"agent_id": agent.id})
        await self.hub.push_agents()  # the new tile right after
        return agent

    async def edit(self, agent_id: str, utterance: str, source: Source) -> str | None:
        """Rewrite the agent by the remark, log it, redraft its pending card. Returns the history
        id; None: no such agent. AgentError: no model or a bad answer (nothing changes)."""
        agent = await self.hub.book.get(agent_id)
        if agent is None:
            return None
        if self.builder is None:
            raise AgentError("ai_off")
        out = await self.builder.edit(agent.spec.instruction, agent.spec.rules, utterance)
        hid = await self.hub.book.set_text(
            agent_id, out.new_instruction, out.new_rules, out.toast, source, self.hub.now()
        )
        await self.changed(agent_id, hid, out.toast)
        return hid

    async def rollback(self, agent_id: str, history_id: str, source: Source) -> str | None:
        hid = await self.hub.book.rollback(agent_id, history_id, source, self.hub.now())
        if hid is not None:
            agent = await self.hub.book.get(agent_id)
            assert agent is not None
            await self.changed(
                agent_id, hid, agent.history[0].summary if source == "glasses" else None
            )
        return hid

    async def changed(self, agent_id: str, history_id: str | None, toast: str | None) -> None:
        """After new text: tell the glasses at once, then redraft the pending card in the
        background (same id, INV-8; ``card.update`` shows it) so a slow model cannot time the
        edit out."""
        if toast is not None:
            await self.hub.publish(
                "agent.edited", {"agent_id": agent_id, "history_id": history_id, "toast": toast}
            )
        if self.hub.redraft is not None:
            self.hub.spawn(self._redraft(self.hub.redraft, agent_id))

    @staticmethod
    async def _redraft(run: Callable[[str], Awaitable[str | None]], agent_id: str) -> None:
        await run(agent_id)
