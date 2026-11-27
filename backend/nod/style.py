"""Style samples (spec.md section 6, agent.md "Стиль пользователя"): the user's own latest texts
in the ONE chat a reply is being prepared for. Read on demand, kept in memory, never stored.

Logs: chat id and a count only, never a text.
"""

import logging

from nod.adapters.tg_client import TgClient
from nod.chat_policy import allowed
from nod.chat_rules import ChatRules
from nod.settings import Settings

log = logging.getLogger(__name__)


def _norm(s: str) -> str:
    return s.strip().lstrip("@").lower()


async def style_samples(
    client: TgClient, chat_id: str, settings: Settings, rules: ChatRules | None = None
) -> list[str]:
    # Blocklist by the raw id/username first: a blocked chat costs no request to Telegram at all.
    if _norm(chat_id) in {_norm(e) for e in settings.chat_blocklist}:
        return []
    info = await client.chat_info(chat_id)  # entity lookup only, no history
    if rules is not None:  # F27: the modes and folders, the same gate as reading messages
        ok = await rules.permits(info, lambda: client.is_archived(chat_id))
    else:
        ok = await allowed(info, settings, lambda: client.is_archived(chat_id))
    if not ok:
        return []
    texts = await client.my_recent_texts(
        chat_id, settings.style_max_messages, settings.style_scan_messages
    )
    log.info("style samples: chat %s, %d texts", chat_id, len(texts))
    return texts
