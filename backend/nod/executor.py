"""The ONLY module allowed to write to the outside world, only for approved cards.

Logs carry card id, action kinds and durations only (never message text, titles or exception
messages: privacy rule, spec.md section 6).
"""

import logging
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal, NamedTuple
from zoneinfo import ZoneInfo

import httpx
from ulid import ULID

from nod import display
from nod.adapters.ports import CalendarPort, GmailPort, PortNotConnected, TelegramPort
from nod.display import graphemes
from nod.items import ReceiptStore
from nod.phrases import t
from nod.schemas import (
    PREVIEW_MAX,
    Action,
    Card,
    GmailSend,
    Receipt,
    TgSendLink,
    TgSendMessage,
    link_body,
    utf16_len,
)
from nod.settings import Settings, get_settings

log = logging.getLogger(__name__)

SUMMARY_LINES = 3
SUMMARY_WIDTH = 32  # graphemes
ERROR_MAX = 80  # card.failed error budget (v2 CP2)
TARGET_MAX = 24  # Receipt.target
CALENDAR_TARGET = "Google Calendar"
# F4-4: the card error when a send fails; {t} is the chat title, cut to fit ERROR_MAX
_SEND_FAILED = {
    "en": "Couldn't send to {t}. Retry?",
    "ru": "Не получилось отправить {t}. Повторить?",  # noqa: RUF001
}
# a timed-out send may have gone out: no «Retry?», the user checks Telegram
_SEND_UNSURE = {
    "en": "Not sure it reached {t}. Check Telegram.",
    "ru": "Не знаю, ушло ли {t}. Проверь в Telegram.",  # noqa: RUF001
}


@dataclass
class Ports:
    telegram: TelegramPort
    calendar: CalendarPort
    gmail: GmailPort | None = None  # None: not wired (mock without Gmail); a mail card then fails


@dataclass
class ExecResult:
    ok: bool
    summary: list[str] = field(default_factory=lambda: list[str]())  # ok: lines for the DONE screen
    error: str = ""  # failed: <= 80 chars, no message content
    partial: list[str] = field(
        default_factory=lambda: list[str]()
    )  # failed: kinds of actions already done
    receipt_id: str | None = None  # ok: the first receipt (the primary one)
    retry: bool = False  # failed: nothing went out and the cause may pass (not a policy refusal)


def _p(cfg: Settings, key: str, **kw: object) -> str:
    return t(cfg.ui_lang, key, **kw)


def _fit(s: str) -> str:
    s = " ".join(s.split())
    g = graphemes(s)
    return s if len(g) <= SUMMARY_WIDTH else "".join(g[: SUMMARY_WIDTH - 1]) + "…"


def _fmt_time(dt: datetime, cfg: Settings) -> str:
    return dt.astimezone(ZoneInfo(cfg.timezone)).strftime("%a %H:%M")


def _cut(s: str, n: int) -> str:
    return display.fit(s, n)


def _send_failed(cfg: Settings, title: str, unsure: bool = False) -> str:
    tpl = (_SEND_UNSURE if unsure else _SEND_FAILED)[cfg.ui_lang]
    return tpl.format(t=_cut(title, min(TARGET_MAX, ERROR_MAX - len(tpl.format(t="")))))


class _Fail(Exception):
    def __init__(self, error: str) -> None:
        self.error = error


class _Draft(NamedTuple):
    kind: Literal["tg.message", "cal.event", "mail.message"]
    target: str
    text: str
    ref: str


async def _run(action: Action, ports: Ports, key: str, cfg: Settings) -> tuple[str, _Draft | None]:
    """Executes one action: its summary line and the receipt data. Raises _Fail with a short
    error."""
    if action.kind == "reminder.create":
        raise _Fail(_p(cfg, "not_supported"))
    if action.kind == "cal.create_event":
        ref = await ports.calendar.create_event(
            action.title, action.start, action.end, action.attendees, key
        )
        return f"Event: {_fmt_time(action.start, cfg)}", _Draft(
            "cal.event", CALENDAR_TARGET, action.title, ref
        )
    if isinstance(action, GmailSend):
        if ports.gmail is None:
            raise PortNotConnected(_p(cfg, "gmail_off"))
        ref = await ports.gmail.send_reply(action.message_id, action.to_email, action.text)
        return _p(cfg, "sent_to", name=action.to_email), _Draft(
            "mail.message", action.to_email, action.text, ref
        )
    if action.kind == "tg.send_message":
        ref = str(await ports.telegram.send_message(action.chat_id, action.text, action.reply_to))
        return _p(cfg, "sent_to", name=action.chat_title), _Draft(
            "tg.message", action.chat_title, action.text, ref
        )
    ref = str(await ports.telegram.send_link(action.chat_id, action.url, action.text))
    body = link_body(action.text, action.url)  # as Telegram got it
    if utf16_len(body) > PREVIEW_MAX:  # sent already: the receipt must not vanish, so cut the text
        room = max(PREVIEW_MAX - utf16_len(action.url) - 1, 0) * 2
        head = (action.text or "").encode("utf-16-le")[:room].decode("utf-16-le", "ignore")
        body = f"{head}\n{action.url}"[:PREVIEW_MAX] if head else action.url[:PREVIEW_MAX]
    return _p(cfg, "link_sent_to", name=action.chat_title), _Draft(
        "tg.message", action.chat_title, body, ref
    )


async def execute(
    card: Card,
    ports: Ports,
    receipts: ReceiptStore | None = None,
    now: datetime | None = None,
    settings: Settings | None = None,  # the card owner's (language, time zone); default: global
) -> ExecResult:
    cfg = settings or get_settings()
    if card.status != "approved":
        log.warning("card %s refused: status %s", card.id, card.status)
        return ExecResult(ok=False, error=_p(cfg, "not_approved"))
    for a in card.actions:  # policy for ALL chats before the first send: no half-sent cards
        if not isinstance(a, TgSendMessage | TgSendLink):
            continue
        try:
            ok = await ports.telegram.is_chat_allowed(a.chat_id)
        except Exception as e:  # e.g. Telegram not connected: fail closed, nothing sent
            log.warning("card %s refused: chat check failed (%s)", card.id, type(e).__name__)
            return ExecResult(ok=False, error=_p(cfg, "tg_unavailable"), retry=True)
        if not ok:
            log.warning("card %s refused: chat not allowed for %s", card.id, a.kind)
            return ExecResult(ok=False, error=_p(cfg, "chat_not_allowed"))
    lines: list[str] = []
    done: list[str] = []
    made: list[str] = []  # receipt ids
    for action in card.actions:
        t0 = time.monotonic()
        try:
            line, draft = await _run(action, ports, f"{card.id}:{len(lines)}", cfg)
            lines.append(_fit(line))
        except _Fail as e:
            err, retry = e.error, False  # policy: asking again cannot help
        except PortNotConnected as e:  # not linked yet: the reason is meant for the user
            err, retry = str(e), True
        except Exception as e:  # any port failure; no retry inside (sends not idempotent)
            err, retry = _p(cfg, "cal_failed"), True
            if isinstance(action, GmailSend):
                # a timeout or a 5xx on a send may have gone out: no retry, the user checks Gmail
                unsure = isinstance(e, TimeoutError | httpx.TransportError) or (
                    isinstance(e, httpx.HTTPStatusError) and e.response.status_code >= 500
                )
                err, retry = _p(cfg, "mail_unsure" if unsure else "mail_failed"), not unsure
            elif isinstance(action, TgSendMessage | TgSendLink):
                timed_out = isinstance(e, TimeoutError)  # it may have gone out: no retry
                err, retry = _send_failed(cfg, action.chat_title, timed_out), not timed_out
            log.error("card %s %s failed: %s", card.id, action.kind, type(e).__name__)
        else:
            done.append(action.kind)
            if receipts is not None and draft is not None:
                try:  # sent already: a lost receipt must not fail the card
                    t = draft.target
                    r = Receipt(
                        id=str(ULID()), card_id=card.id, kind=draft.kind,
                        at=now or datetime.now(UTC), text=draft.text, ref=draft.ref,
                        target=t if len(t) <= TARGET_MAX else t[: TARGET_MAX - 1] + "…",
                    )  # fmt: skip
                    await receipts.add(r)
                    made.append(r.id)
                except Exception as e:
                    log.error("card %s receipt not saved: %s", card.id, type(e).__name__)
            log.info(
                "card %s %s ok in %.0f ms", card.id, action.kind, (time.monotonic() - t0) * 1e3
            )
            continue
        log.warning("card %s stopped at %s, done=%s", card.id, action.kind, done)
        if done:  # part went out: asking again would send it twice
            err, retry = _p(cfg, "sent_part", err=f"{err[:1].lower()}{err[1:]}"), False
        return ExecResult(ok=False, error=err[:ERROR_MAX], partial=done, retry=retry)
    return ExecResult(ok=True, summary=lines[:SUMMARY_LINES], receipt_id=made[0] if made else None)
