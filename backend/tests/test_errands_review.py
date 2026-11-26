"""CP2 gate review fixes for errands / gateway / executor (red-first, one test per finding)."""

from typing import Any

from tests.test_agent_support import reply, use
from tests.test_errands import ROUTE, first_message, make  # noqa: F401


async def test_reword_without_draft_returns_card_to_pending(make: Any) -> None:  # noqa: F811
    env = await make(*first_message(), reply(use("finish", "f", gist="nothing", proposal="ok")))
    await env.errands.start(ROUTE)
    it = await env.item()
    await env.errands.reword(it.id, "never mind")
    card = await env.hub.queue.get(it.card_id or "")
    assert card is not None and card.status == "pending"
