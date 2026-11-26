"""CP2 gate review fixes for errands / gateway / executor (red-first, one test per finding)."""

import asyncio
from datetime import timedelta
from typing import Any

from tests.test_agent_support import reply, use
from tests.test_errands import ROUTE, T0, first_message, make, nudge_script  # noqa: F401


async def test_reword_without_draft_returns_card_to_pending(make: Any) -> None:  # noqa: F811
    env = await make(*first_message(), reply(use("finish", "f", gist="nothing", proposal="ok")))
    await env.errands.start(ROUTE)
    it = await env.item()
    await env.errands.reword(it.id, "never mind")
    card = await env.hub.queue.get(it.card_id or "")
    assert card is not None and card.status == "pending"


async def test_nudge_card_makes_item_needs_you_and_recurs_after_skip(make: Any) -> None:  # noqa: F811
    env = await make(*nudge_script(2))
    notified: list[str] = []

    async def spy(item: Any) -> None:
        notified.append(item.id)

    env.hub.notify_item = spy
    (e,) = await env.waiting(1, T0)
    env.clock.t = T0 + timedelta(hours=25)
    await env.hub.tick()
    await asyncio.gather(*list(env.hub._tasks))  # pyright: ignore[reportPrivateUsage]
    it = await env.item()
    assert it.state == "needs_you" and notified == [e.item_id]
    assert [t.needs_you for t in await env.hub.agent_tiles() if t.id == "errands"] == [1]
    card = await env.hub.queue.get(it.card_id or "")
    assert card is not None
    await env.hub.decide(card.id, "skip", card.version)
    assert (await env.item()).state == "waiting"
    env.clock.t += timedelta(hours=25)
    assert [
        x.item_id for x in await env.errands.store.silent_since(env.clock.t - timedelta(hours=24))
    ] == [e.item_id]
