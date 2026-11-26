"""INV-5 (26.11): texts of cards, receipts, errands and promises are deleted after 48 h."""

from collections.abc import Callable
from datetime import timedelta

from nod.items import ItemStore, ReceiptStore
from nod.schemas import Item, Receipt
from tests.test_gateway import Env
from tests.test_gateway import make_env as make_env  # fixture re-export

CANARY = "CANARY-9c41"


async def _dump(e: Env) -> str:
    db, out = e.hub.db, list[str]()
    async with db.execute("SELECT name FROM sqlite_master WHERE type='table'") as cur:
        names = [r["name"] for r in await cur.fetchall()]
    for n in names:
        async with db.execute(f"SELECT * FROM {n}") as cur:
            out += [str(tuple(r)) for r in await cur.fetchall()]
    return "\n".join(out)


def test_texts_deleted_after_48_hours(make_env: Callable[..., Env]) -> None:
    e = make_env()
    hub = e.hub

    async def seed() -> None:
        card = await e.add()  # a finished card with the canary in every text column
        await hub.db.execute(
            "UPDATE cards SET status='done', finished_at=?, gist=?, preview=?, actions=?, "
            "summary=? WHERE id=?",
            (e.clock().isoformat(), CANARY, CANARY, f'["{CANARY}"]', CANARY, card.id),
        )
        await ReceiptStore(hub.db).add(
            Receipt(id="r1", card_id=card.id, kind="tg.message", target="Amal",
                    at=e.clock(), text=CANARY, ref="1")
        )  # fmt: skip
        await ItemStore(hub.db).upsert(
            Item(id="i1", agent_id="errands", title="t", line="l", state="done", was=CANARY,
                 now=CANARY, updated_at=e.clock())
        )  # fmt: skip
        await hub.db.execute(
            "INSERT INTO promises (id, direction, chat_id, counterpart, what, keywords, due_at, "
            "state, source_msg_id) VALUES ('p1','mine','7','Amal',?, '[]', ?, 'done', 1)",
            (CANARY, e.clock().isoformat()),
        )
        await hub.db.commit()

    e.call(seed)
    e.clock.t += timedelta(hours=47)
    e.call(hub.expire_once)
    assert CANARY in e.call(lambda: _dump(e))
    e.clock.t += timedelta(hours=2)
    e.call(hub.expire_once)
    assert CANARY not in e.call(lambda: _dump(e))
