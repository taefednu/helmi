"""F25-3: the tokens a user's model calls spend per local day, and the daily limit.

Every model call of a Hub goes through ``MeteredClient``: over the limit the call is not made
(``AgentError('resting')``, the card fails the usual way) and the hub reports ``resting`` until
the next local day. Numbers only: tokens per user and day, never a text.
"""

from collections.abc import Awaitable, Callable
from datetime import date, datetime
from typing import Any

from nod.agent.claude import ModelClient
from nod.agent.runtime import AgentError
from nod.db import UserDb


class Spend:
    def __init__(
        self,
        db: UserDb,
        now: Callable[[], datetime],
        limit: int,
        on_rest: Callable[[], Awaitable[None]],
        total: Callable[[], Awaitable[int]] | None = None,
        total_limit: int = 0,
    ) -> None:
        self._db, self._now, self.limit, self._on_rest = db, now, limit, on_rest
        self._total, self._total_limit = total, total_limit  # all users together, per day
        self._told: date | None = None  # the day the user was told "resting" (once a day)

    def _day(self) -> str:
        return self._now().date().isoformat()

    async def used(self) -> int:
        async with self._db.execute(
            "SELECT tokens FROM spend WHERE user_id=? AND day=?", (self._db.uid, self._day())
        ) as cur:
            row = await cur.fetchone()
        return 0 if row is None else int(row["tokens"])

    async def exceeded(self) -> bool:
        if self._total is not None and self._total_limit > 0:
            if await self._total() >= self._total_limit:
                return True
        return self.limit > 0 and await self.used() >= self.limit

    async def add(self, tokens: int) -> None:
        await self._db.execute(
            "INSERT INTO spend (user_id, day, tokens) VALUES (?,?,?) "
            "ON CONFLICT(user_id, day) DO UPDATE SET tokens=tokens+excluded.tokens",
            (self._db.uid, self._day(), tokens),
        )
        await self._db.commit()

    async def rest_once(self) -> None:
        today = self._now().date()
        if self._told != today:
            self._told = today
            await self._on_rest()


class _Messages:
    def __init__(self, inner: ModelClient, spend: Spend) -> None:
        self._inner, self._spend = inner, spend

    async def create(self, **kwargs: Any) -> Any:
        if await self._spend.exceeded():
            await self._spend.rest_once()
            raise AgentError("resting")
        msg = await self._inner.messages.create(**kwargs)
        u = msg.usage
        await self._spend.add(u.input_tokens + u.output_tokens)
        if await self._spend.exceeded():
            await self._spend.rest_once()
        return msg


class MeteredClient:
    """A ``ModelClient`` that counts this user's tokens and refuses over the limit."""

    def __init__(self, inner: ModelClient, spend: Spend) -> None:
        self.messages = _Messages(inner, spend)
