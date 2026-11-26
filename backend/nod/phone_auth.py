"""Phone (Mini App / web) session auth for the ``/m/api`` routes."""

from fastapi import HTTPException


async def require_phone() -> None:
    """TODO(P0): replaced by the real phone session check. Fails closed until then, so nothing
    under ``/m/api`` is reachable without it (tests override this dependency)."""
    raise HTTPException(403, "forbidden")
