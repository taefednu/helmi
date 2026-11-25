"""The ONLY module allowed to write to the outside world, only for approved cards.

Logs carry card id, action kinds and durations only (never message text, titles or exception
messages: privacy rule, spec.md section 6).
"""

import logging
import time
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime
from zoneinfo import ZoneInfo

from nod.adapters.ports import CalendarPort, TelegramPort
from nod.schemas import Action, Card, TgSendLink, TgSendMessage
from nod.settings import get_settings

log = logging.getLogger(__name__)

SUMMARY_LINES = 3
SUMMARY_WIDTH = 32  # graphemes
ERROR_MAX = 40


@dataclass
class Ports:
    telegram: TelegramPort
    calendar: CalendarPort


@dataclass
class ExecResult:
    ok: bool
    summary: list[str] = field(default_factory=lambda: list[str]())  # ok: lines for the DONE screen
    error: str = ""  # failed: <= 40 chars, no message content
    partial: list[str] = field(
        default_factory=lambda: list[str]()
    )  # failed: kinds of actions already done


def _graphemes(s: str) -> list[str]:
    # ponytail: stdlib approximation of UAX #29 (marks, ZWJ, variation selectors, skin tones,
    # flag pairs); swap for the `regex` package (\X) if it ever mis-cuts.
    out: list[str] = []
    join = False
    for ch in s:
        o = ord(ch)
        extends = (
            unicodedata.category(ch) in ("Mn", "Me", "Mc")
            or 0x1F3FB <= o <= 0x1F3FF
            or o in (0x200D, 0xFE0F)
        )
        flag = 0x1F1E6 <= o <= 0x1F1FF
        if out and (
            extends or join or (flag and len(out[-1]) == 1 and 0x1F1E6 <= ord(out[-1]) <= 0x1F1FF)
        ):
            out[-1] += ch
        else:
            out.append(ch)
        join = o == 0x200D
    return out


def _fit(s: str) -> str:
    s = " ".join(s.split())
    g = _graphemes(s)
    return s if len(g) <= SUMMARY_WIDTH else "".join(g[: SUMMARY_WIDTH - 1]) + "…"


def _fmt_time(dt: datetime) -> str:
    return dt.astimezone(ZoneInfo(get_settings().timezone)).strftime("%a %H:%M")


class _Fail(Exception):
    def __init__(self, error: str) -> None:
        self.error = error


async def _run(action: Action, ports: Ports) -> str:
    """Executes one action, returns its summary line. Raises _Fail with a short error."""
    if action.kind == "reminder.create":
        raise _Fail("Not supported")
    if action.kind == "cal.create_event":
        await ports.calendar.create_event(action.title, action.start, action.end, action.attendees)
        return f"Event: {_fmt_time(action.start)}"
    if action.kind == "tg.send_message":
        await ports.telegram.send_message(action.chat_id, action.text, action.reply_to)
        return f"Sent to {action.chat_title}"
    await ports.telegram.send_link(action.chat_id, action.url, action.text)
    return f"Link sent to {action.chat_title}"


async def execute(card: Card, ports: Ports) -> ExecResult:
    if card.status != "approved":
        log.warning("card %s refused: status %s", card.id, card.status)
        return ExecResult(ok=False, error="Not approved")
    for a in card.actions:  # policy for ALL chats before the first send: no half-sent cards
        if not isinstance(a, TgSendMessage | TgSendLink):
            continue
        try:
            ok = await ports.telegram.is_chat_allowed(a.chat_id)
        except Exception as e:  # e.g. Telegram not connected: fail closed, nothing sent
            log.warning("card %s refused: chat check failed (%s)", card.id, type(e).__name__)
            return ExecResult(ok=False, error="Telegram unavailable")
        if not ok:
            log.warning("card %s refused: chat not allowed for %s", card.id, a.kind)
            return ExecResult(ok=False, error="Chat not allowed")
    lines: list[str] = []
    done: list[str] = []
    for action in card.actions:
        t0 = time.monotonic()
        try:
            lines.append(_fit(await _run(action, ports)))
        except _Fail as e:
            err = e.error
        except Exception as e:  # any port failure; no retry (sends not idempotent)
            err = "Calendar failed" if action.kind == "cal.create_event" else "Send failed"
            log.error("card %s %s failed: %s", card.id, action.kind, type(e).__name__)
        else:
            done.append(action.kind)
            log.info(
                "card %s %s ok in %.0f ms", card.id, action.kind, (time.monotonic() - t0) * 1e3
            )
            continue
        log.warning("card %s stopped at %s, done=%s", card.id, action.kind, done)
        if done:
            err = f"Sent part; {err[:1].lower()}{err[1:]}"
        return ExecResult(ok=False, error=err[:ERROR_MAX], partial=done)
    return ExecResult(ok=True, summary=lines[:SUMMARY_LINES])
