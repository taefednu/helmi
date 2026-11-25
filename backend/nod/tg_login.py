"""Fallback sign-in by phone code: ``uv run python -m nod.tg_login``.

Interactive: the human types the phone number, the code and (if set) the cloud password. Nothing is
logged. The session goes to TELEGRAM_SESSION_PATH, readable by the owner only.
"""

import asyncio

from telethon import TelegramClient  # pyright: ignore[reportMissingTypeStubs]

from nod.adapters.tg_client import lock_session
from nod.settings import get_settings


async def main() -> None:
    s = get_settings()
    if not s.telegram_api_id or not s.telegram_api_hash.get_secret_value():
        raise SystemExit("Telegram is not configured: set TELEGRAM_API_ID and TELEGRAM_API_HASH.")
    lock_session(s.telegram_session_path)
    client = TelegramClient(
        str(s.telegram_session_path), int(s.telegram_api_id), s.telegram_api_hash.get_secret_value()
    )
    await client.start()  # pyright: ignore[reportGeneralTypeIssues]  # asks for phone, code and password on the console
    lock_session(s.telegram_session_path)
    await client.disconnect()  # pyright: ignore[reportGeneralTypeIssues]
    print("Signed in. You can start the backend now.")


if __name__ == "__main__":
    asyncio.run(main())
