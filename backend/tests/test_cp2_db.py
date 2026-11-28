"""CP2 C1: the new tables exist with exactly the contract columns."""

import asyncio

from nod.db import open_db


def test_items_table_holds_only_agent_phrases() -> None:
    """INV-5: ``was``/``now``/``line``/``ask`` are the agent's own phrases (written by the agent
    runtime from its output), never a correspondent's raw message. The table has no column
    for raw text, so a leak would need a schema change that fails here first."""

    async def cols() -> dict[str, set[str]]:
        db = await open_db(":memory:")
        out: dict[str, set[str]] = {}
        for t in ("items", "receipts"):
            async with db.execute(f"PRAGMA table_info({t})") as cur:
                out[t] = {r["name"] for r in await cur.fetchall()}
        await db.close()
        return out

    got = asyncio.run(cols())
    assert got["items"] == {
        "user_id", "id", "agent_id", "title", "with_", "line", "state", "was", "now", "ask", "act",
        "card_id", "receipt_id", "updated_at", "born_at", "chain_id", "chain_step",
        "handed_from_agent",
    }  # fmt: skip
    assert got["receipts"] == {
        "user_id", "id", "card_id", "kind", "target", "at", "text", "ref", "read"
    }  # fmt: skip
