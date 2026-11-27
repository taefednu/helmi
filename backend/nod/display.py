"""Card fields prepared for the glasses screen (glasses-ux.md §Бюджеты текста, spec.md §9 п.6).

Pure functions. The glasses re-apply the same rules (glasses/src/lib/budget.ts) as the last line;
`actions[].text` is never passed through here: it goes to Telegram as is.
"""

import re
import unicodedata

from nod.schemas import utf16_len

FROM_MAX, GIST_MAX, PROPOSAL_MAX = 24, 90, 40  # graphemes, glasses-ux.md
GIST_LINES = 2
EMOJI_ONLY = "(emoji)"  # same as copy.common.emojiOnly on the glasses
ELLIPSIS = "…"
LINK = "[link]"

# Mirror of MISSING in glasses/src/lib/budget.ts: emoji (ZWJ, tones, VS16, flags, keycaps, tags)
# and ✓ ✕. ▶ ◀ ★ are drawn by the glasses font, so they stay.
_MISSING = re.compile(
    r"[0-9#*]\ufe0f?\u20e3"
    r"|(?![\u25b6\u25c0\u2605])[\u00a9\u00ae\u203c\u2049\u2122\u2139\u2194-\u21aa\u231a-\u23ff\u24c2"
    r"\u25aa\u25ab\u25b6\u25c0\u25fb-\u25fe\u2600-\u27bf\u2934\u2935\u2b05-\u2b07\u2b1b\u2b1c"
    r"\u2b50\u2b55\u3030\u303d\u3297\u3299\U0001f000-\U0001faff]"
    r"|[\U0001f3fb-\U0001f3ff\U0001f1e6-\U0001f1ff\U000e0020-\U000e007f]|\u200d|\ufe0f|\u20e3"
)
_END = r"(?=[.,;:!?)\]»\"']*(?:\s|$))"  # trailing punctuation stays outside the link
_LINK = re.compile(
    r"(?:https?://|www\.|t\.me/)\S+?"
    + _END
    # bare domain: needs a path or a common TLD, so "Hi.There" is not a link
    + r"|\b(?:[a-z0-9-]+\.)+(?:[a-z]{2,24}/\S*?|(?:com|org|net|io|ru|uz|me|app|dev|ai|co|info)\b)"
    + _END,
    re.IGNORECASE,
)
_SENTENCE = re.compile(r"(?<=[.!?])\s+")


def graphemes(s: str) -> list[str]:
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


def _cut(s: str, n: int) -> str:
    """At most ``n`` graphemes AND ``n`` UTF-16 units (what zod counts on the glasses)."""
    g = graphemes(s)
    if len(g) <= n and utf16_len(s) <= n:
        return s
    out: list[str] = []
    cp = 0
    for x in g[: n - 1]:
        if cp + utf16_len(x) > n - 1:
            break
        out.append(x)
        cp += utf16_len(x)
    return "".join(out).rstrip() + ELLIPSIS


def _lines(s: str, links: bool) -> list[str]:
    """Non-empty lines with U+02BB→', links→[link], emoji removed; emoji-only text → (emoji)."""
    s = s.replace("\u02bb", "'")
    if links:
        s = _LINK.sub(LINK, s)
    out = [" ".join(_MISSING.sub("", ln).split()) for ln in s.splitlines()]
    out = [ln for ln in out if ln]
    if not out and s.strip():
        return [EMOJI_ONLY]
    return out


def _one(s: str, n: int, links: bool = True) -> str:
    return _cut(" ".join(_lines(s, links)), n)


def fit(s: str, n: int) -> str:
    """One line for a glasses field: emoji out, links short, <= ``n`` graphemes and UTF-16 units."""
    return _one(s, n)


def from_(s: str) -> str:
    return _one(s, FROM_MAX)


def proposal(s: str) -> str:
    return _one(s, PROPOSAL_MAX)


def gist(s: str) -> str:
    """<= 2 lines and <= GIST_MAX; longer: first line (or its first sentence) + «…»."""
    lines = _lines(s, True)
    if not lines:
        return ""
    text = "\n".join(lines[:GIST_LINES])
    if len(lines) <= GIST_LINES and len(graphemes(text)) <= GIST_MAX and len(text) <= GIST_MAX:
        return text
    head = _SENTENCE.split(lines[0], maxsplit=1)[0]
    return _cut(head + ELLIPSIS, GIST_MAX)
