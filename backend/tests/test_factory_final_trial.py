# ruff: noqa: RUF001  # Cyrillic phrases of the user
"""T05: the trial is of the FINAL spec (after the answers), a field edited after the run does
not block «Create», and a new instruction rebuilds the pending card."""

import json
from collections.abc import Callable
from typing import Any

from nod.agent.factory import start
from nod.schemas import DraftAnswer
from tests.test_agents_cp4 import _ask, _create, _login, _use  # pyright: ignore[reportPrivateUsage]
from tests.test_agents_cp4 import builder as cp4_builder
from tests.test_agents_cp4 import make_series as make_series  # fixture re-export
from tests.test_factory_v2 import builder, q, raw_json
from tests.test_factory_v2_api import U, world
from tests.test_series import Series


async def test_create_from_draft_runs_the_trial_again_on_the_spec_after_the_answers() -> None:
    _, hub = await world()
    d = await start(builder(raw_json("simple", [q("never", rule="не обещать скидки")])), "x")
    published: list[Any] = []

    async def publish(kind: str, body: dict[str, Any]) -> None:
        published.append(kind)

    hub.publish, hub.ctl.hub = publish, hub
    tried: list[Any] = []

    async def spy(spec: Any) -> Any:
        tried.append(spec)
        return {"count": 1, "scanned": 3, "examples": []}, None

    hub.ctl.try_out = spy
    draft_id = await hub.ctl.offer(d, {"count": 0, "scanned": 1}, None)  # the draft's own run
    made = await hub.ctl.create_from_draft(draft_id, [DraftAnswer(question=0, option=0)])
    assert made is not None
    assert len(tried) == 1 and "не обещать скидки" in tried[0].rules  # the final spec
    d2 = await start(builder(raw_json("simple", [q("never", rule="x")], name="Other")), "x")
    id2 = await hub.ctl.offer(d2, {"count": 0, "scanned": 1}, None)
    await hub.ctl.create_from_draft(id2, [])  # no answers: the spec is the draft's, no new run
    assert len(tried) == 1


async def test_create_after_a_field_edit_reruns_the_trial_instead_of_409() -> None:
    c, hub = await world()
    hub.ctl.builder = builder(*[json.dumps({"hits": [0]})] * 3)
    spec = json.loads(raw_json())["spec"]
    persona = {"avatar": {"kind": "hero", "key": "owl"}, "temper": "business"}
    assert (await c.post(U + "trial", json={"spec": spec})).status_code == 200
    edited = spec | {"instruction": "Отвечай коротко."}  # edited on the phone after the run
    made = await c.post(U + "create", json={"spec": edited, "persona": persona})
    assert made.status_code == 201 and made.json()["spec"]["instruction"] == "Отвечай коротко."


def test_a_phone_instruction_edit_rebuilds_the_pending_card(
    make_series: Callable[..., Series],
) -> None:
    s = make_series()
    _login(s)
    aid = ""
    rec = _use(s, cp4_builder()[0], lambda: aid)
    aid = _create(s)
    _ask(s)
    assert len(s.queue()) == 1
    runs = len(rec.systems)
    r = s.client.patch(f"/m/api/agents/{aid}", json={"instruction": "Отвечай сухо."})
    assert r.status_code == 200
    s.client.patch(f"/m/api/agents/{aid}", json={"paused": False})  # no text change: no redraft
    assert len(rec.systems) == runs + 1 and "Отвечай сухо." in rec.systems[-1]
    assert len(s.queue()) == 1 and s.tg.sent == []  # INV-8: the same card, nothing is sent (INV-1)
