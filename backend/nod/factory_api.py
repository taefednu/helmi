"""Phone REST of the agent factory (F30): ``/m/api/agents/factory/*``. Stateless: the page holds
the draft and the answers, so a restart loses nothing. Include it in the phone router:
``r.include_router(build_factory_router(hub_of))``."""

from collections.abc import Callable
from typing import TYPE_CHECKING

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from nod.agent.factory import FactoryDraft, Finished, Persona, finish, reroll, start
from nod.agent.runtime import AgentError
from nod.agent.spec import CUSTOM_ICONS, AgentSpec
from nod.agents import AgentDetail
from nod.phone import require_signed_in
from nod.trial import TrialResult, trial_for

if TYPE_CHECKING:
    from nod.gateway import Hub


class StartBody(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class FinishBody(BaseModel):
    draft: FactoryDraft
    answers: list[int | None] = Field(default_factory=lambda: list[int | None](), max_length=5)


class TrialBody(BaseModel):
    spec: AgentSpec


class PersonaBody(BaseModel):
    persona: Persona


class CreateBody(BaseModel):
    spec: AgentSpec
    persona: Persona


def build_factory_router(hub_of: "Callable[[Request], Hub]") -> APIRouter:
    r = APIRouter(prefix="/agents/factory")
    signed_in = Depends(require_signed_in)  # the model is called: a signed-in user only

    def ai(hub: "Hub") -> "Hub":
        if hub.ctl.builder is None:
            raise HTTPException(503, "ai_off")
        return hub

    @r.post("/start", response_model_exclude_none=True, dependencies=[signed_in])
    async def begin(body: StartBody, request: Request) -> FactoryDraft:
        hub = ai(hub_of(request))
        assert hub.ctl.builder is not None
        heroes, faces = await hub.book.taken()
        try:
            return await start(hub.ctl.builder, body.text, heroes, faces, hub.settings.ui_lang)
        except AgentError as e:
            raise HTTPException(
                503 if e.code == "ai_off" else 502, e.code if e.code == "ai_off" else "ai_error"
            ) from None

    @r.post("/finish", response_model_exclude_none=True)
    async def done(body: FinishBody, request: Request) -> Finished:
        hub = hub_of(request)
        return finish(hub.settings.ui_lang, body.draft, body.answers)

    async def run_trial(hub: "Hub", spec: AgentSpec) -> TrialResult:
        try:
            res = await trial_for(hub, spec)
        except AgentError as e:
            if e.code in ("ai_off", "telegram_off"):
                raise HTTPException(503, e.code) from None
            if e.code == "empty":
                raise HTTPException(409, "empty") from None
            raise HTTPException(502, "ai_error") from None
        hub.ctl.trialed.add(spec.model_dump_json())
        return res

    @r.post("/trial", dependencies=[signed_in])
    async def try_out(body: TrialBody, request: Request) -> TrialResult:
        return await run_trial(hub_of(request), body.spec)

    @r.post("/persona")
    async def another(body: PersonaBody, request: Request) -> Persona:
        """«Другой»: the next free hero, then a new built face."""
        heroes, faces = await hub_of(request).book.taken()
        return reroll(body.persona, heroes, faces)

    @r.post("/create", status_code=201, dependencies=[signed_in])
    async def create(body: CreateBody, request: Request) -> AgentDetail:
        hub = hub_of(request)
        if body.spec.icon_key not in CUSTOM_ICONS:
            raise HTTPException(422, "bad_icon")
        if not hub.ctl.was_tried(body.spec):  # a field was edited after the run: run it again
            await run_trial(hub, body.spec)
        try:
            made = await hub.ctl.create(body.spec, "phone")
        except ValueError as e:
            raise HTTPException(409 if str(e) == "name is taken" else 422, str(e)) from None
        await hub.book.set_persona(made.id, body.persona)
        await hub.push_agents()
        got = await hub.book.get(made.id)
        assert got is not None
        return got

    return r
