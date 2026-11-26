"""Phone (Mini App / web) session auth for the ``/m/api`` routes."""


async def require_phone() -> None:
    """TODO(P0): replaced by the real phone session check. Until then it lets everything in, so
    ``/m/api`` must not be exposed beyond the laptop."""
