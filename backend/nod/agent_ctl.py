"""Agents by words (F11, F12): what the glasses voice and the phone page ask the Hub to do.

Draft a spec from a phrase, create the agent, edit it by a spoken remark (history + the pending
card is redrafted), roll back. The model only writes the spec text; nothing here sends anything.
"""

from collections import OrderedDict
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any, Literal

from ulid import ULID

from nod.adapters.tg_client import Dialog
from nod.agent.factory import FactoryDraft, finish, start
from nod.agent.lang import input_lang
from nod.agent.runtime import AgentError
from nod.agent.spec import (
    UNDERSTOOD_MAX,
    AgentDraft,
    AgentSpec,
    Builder,
    Scope,
    scope_line,
)
from nod.agent.triage import VoiceRoute
from nod.agents import AgentDetail, Source
from nod.display import fit
from nod.schemas import DraftAnswer
from nod.trial import trial_for

if TYPE_CHECKING:
    from nod.gateway import Hub

DRAFTS_KEEP = 8  # drafts waiting for a tap on the glasses (memory only)


class AgentCtl:
    def __init__(self, hub: "Hub") -> None:
        self.hub = hub
        self.builder: Builder | None = None  # None: no Anthropic key
        self._drafts = OrderedDict[str, FactoryDraft]()
        self.route: Callable[[str], Awaitable[VoiceRoute]] | None = None  # live only
        self.dialogs: Callable[[str, int], Awaitable[list[Dialog]]] | None = None  # live only
        # F30-4: nobody is hired without a trial run. What was tried: a spec's JSON (the phone
        # asks per spec) and a draft id (the glasses ask per draft). ponytail: memory only, a
        # restart asks for the trial again
        self.trialed = set[str]()

    async def resolve(self, spec: AgentSpec) -> tuple[AgentSpec, list[str]]:
        """Chat names of a ``chats`` scope -> chat ids. A GROUP by its exact, unique title; a
        PRIVATE chat only by an exact ``@username`` (a display name is anyone's to choose: a
        stranger can call himself «Мама»). A resolved chat is matched by its id ONLY: its name
        leaves ``chat_names`` (the match keys) and a «Title (@user)» goes to ``chat_labels``
        (display, never matched, never read here). Unresolved names stay as typed and are
        returned (a group still matches by title at routing, a private chat never does)."""
        sc = spec.scope
        if sc.kind != "chats" or not sc.chat_names:
            return spec, []
        if len(sc.chat_names) == 1:  # «в папке Клиенты»: a name that is a folder title of the user
            want_f = sc.chat_names[0].strip().casefold()
            for f in await self.hub.rules.folder_list() or []:
                if f.title.casefold() == want_f:
                    scope = Scope(kind="folder", folder_id=f.id, folder_title=f.title)
                    return spec.model_copy(update={"scope": scope}), []
        ids, labels = list(sc.chat_ids), list(sc.chat_labels)
        names, unresolved = list[str](), list[str]()
        for name in sc.chat_names:
            by_user = name.strip().startswith("@")
            want = name.strip().removeprefix("@").casefold()
            found: list[Dialog] = []
            try:
                if self.dialogs:
                    query = "" if by_user else name
                    found = await self.dialogs(query, self.hub.settings.phone_dialogs_max)
            except Exception:  # Telegram down or flood-waiting: the names stay unresolved
                pass
            if by_user:
                same = [
                    d for d in found
                    if d.kind == "private" and want in {u.casefold() for u in d.usernames}
                ]  # fmt: skip
            else:
                same = [d for d in found if d.kind == "group" and d.title.casefold() == want]
            if len(same) == 1:
                d = same[0]
                ids.append(d.chat_id)
                labels.append(f"{d.title} (@{d.usernames[0]})" if d.usernames else d.title)
            else:
                unresolved.append(name)
                names.append(name)
        scope = sc.model_copy(
            update={
                "chat_ids": list(dict.fromkeys(ids)),
                "chat_names": list(dict.fromkeys(names)),
                "chat_labels": list(dict.fromkeys(labels)),
            }
        )
        return spec.model_copy(update={"scope": scope}), unresolved

    async def draft(self, text: str) -> AgentDraft:
        """AgentError: no model, or the model's answer does not fit the schema. Chat names are
        resolved here; a name that is not found changes the «where» line and counts as assumed."""
        if self.builder is None:
            raise AgentError("ai_off")
        d = await self.builder.draft(text)
        spec, unresolved = await self.resolve(d.spec)
        if spec.scope.kind not in ("chats", "folder"):
            return d.model_copy(update={"spec": spec})
        where = scope_line(input_lang(text, self.hub.settings.ui_lang), spec.scope, unresolved)
        return d.model_copy(
            update={
                "spec": spec,
                "understood": d.understood.model_copy(update={"where": fit(where, UNDERSTOOD_MAX)}),
                "assumed": list(dict.fromkeys([*d.assumed, *(["scope"] if unresolved else [])])),
            }
        )

    def was_tried(self, spec: AgentSpec) -> bool:
        return spec.model_dump_json() in self.trialed

    async def factory_draft(
        self, text: str
    ) -> tuple[FactoryDraft, dict[str, Any] | None, str | None]:
        """F30 on the glasses: the planned questions (up to 5), the persona, and the trial run on
        the recent messages. No trial (Telegram off or the model failed): ``None`` and the reason
        ``telegram_off`` / ``empty`` (no message in 7 days) / ``model``; the draft is still shown
        but cannot be hired.
        AgentError: no model, or a bad answer."""
        if self.builder is None:
            raise AgentError("ai_off")
        heroes, faces = await self.hub.book.taken()
        lang = input_lang(text, self.hub.settings.ui_lang)
        d = await start(self.builder, text, heroes, faces, lang)
        spec, unresolved = await self.resolve(d.spec)
        if spec.scope.kind in ("chats", "folder"):
            where = scope_line(lang, spec.scope, unresolved)
            d = d.model_copy(
                update={
                    "understood": d.understood.model_copy(
                        update={"where": fit(where, UNDERSTOOD_MAX)}
                    ),
                    "assumed": list(
                        dict.fromkeys([*d.assumed, *(["scope"] if unresolved else [])])
                    ),
                }
            )
        d = d.model_copy(update={"spec": spec})
        res, err = await self.try_out(spec)
        return d, res, err

    async def try_out(self, spec: AgentSpec) -> tuple[dict[str, Any] | None, str | None]:
        """The trial run of a spec: the result, or ``None`` and why (see ``factory_draft``)."""
        try:
            return (await trial_for(self.hub, spec)).model_dump(mode="json"), None
        except AgentError as e:
            return None, e.code if e.code in ("telegram_off", "empty") else "model"

    async def offer(
        self,
        draft: FactoryDraft,
        res: dict[str, Any] | None,
        trial_error: str | None,
        origin: Literal["import"] | None = None,
    ) -> str:
        """Keep the draft and show it on the glasses (``agent.draft``); a hire is possible only
        with a trial run. Returns the draft id."""
        draft_id = str(ULID())
        self._drafts[draft_id] = draft
        if res:
            self.trialed.add(draft_id)
        while len(self._drafts) > DRAFTS_KEEP:
            self.trialed.discard(self._drafts.popitem(last=False)[0])
        body = draft.model_dump(mode="json", exclude_none=True)  # optional means absent on the wire
        trial = (
            {"trial": {"count": res["count"], "scanned": res["scanned"]}}  # numbers only (INV-5)
            if res
            else {"trial_error": trial_error}
        )
        extra = {"origin": origin} if origin else {}
        await self.hub.publish("agent.draft", {"draft_id": draft_id, **body, **trial, **extra})
        return draft_id

    async def _not_an_agent(self, text: str) -> bool:
        """The hold on the home screen: «make an agent that…» is a draft; an errand («agree with
        Alina on Saturday») and any other command go the ordinary way. No router, or it cannot
        tell: a draft (shown, nothing is created until the tap)."""
        if self.route is None or self.hub.ingest is None:
            return False
        try:
            return (await self.route(text)).kind != "agent"
        except AgentError:
            return False

    async def on_command(self, text: str, context: str) -> None:
        """A spoken command with a screen context: ``home`` creates, an agent id edits."""
        if context == "home":
            if await self._not_an_agent(text):  # an errand or a plain command: the usual path
                assert self.hub.ingest is not None
                await self.hub.ingest.command(text)
                return
            draft, res, trial_error = await self.factory_draft(text)
            await self.offer(draft, res, trial_error)
        else:
            await self.edit(context, text, "glasses")

    async def _consent(self, spec: AgentSpec) -> None:
        """A folder zone: hiring the agent is also the consent to read the folder (29.11)."""
        sc = spec.scope
        if sc.kind == "folder" and sc.folder_id is not None:
            await self.hub.rules.allow_folder(sc.folder_id, sc.folder_title)

    async def create(self, spec: AgentSpec, via: Literal["voice", "phone"]) -> AgentDetail:
        """ValueError: the name is taken or the instruction is empty."""
        spec, _ = await self.resolve(spec)
        await self._consent(spec)
        agent = await self.hub.book.create(spec, via, self.hub.now())
        await self.hub.push_agents()
        return agent

    async def create_from_draft(
        self, draft_id: str, answers: list[DraftAnswer]
    ) -> AgentDetail | None:
        """None: no such draft (forgotten after a restart or by newer ones). AgentError
        ``trial_required``: the draft came without a trial run (F30-4); it stays, shown only."""
        draft = self._drafts.get(draft_id)
        if draft is None:
            return None
        if draft_id not in self.trialed:
            raise AgentError("trial_required")
        picked: list[int | None] = [None] * len(draft.questions)
        for a in answers:
            if 0 <= a.question < len(picked):
                picked[a.question] = a.option
        final = finish(self.hub.settings.ui_lang, draft, picked).spec
        spec, _ = await self.resolve(final)
        if final != draft.spec:  # the answers changed the spec: the trial of the draft is stale
            res, _ = await self.try_out(spec)
            if res is None:
                raise AgentError("trial_required")
        # ValueError (name taken): the draft stays for a retry
        await self._consent(spec)
        agent = await self.hub.book.create(spec, "voice", self.hub.now(), draft.persona)
        del self._drafts[draft_id]
        self.trialed.discard(draft_id)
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
