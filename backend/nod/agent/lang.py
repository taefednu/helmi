"""Languages (F33, docs/product/i18n.md): who reads what, and the rules handed to the model.

The code decides, the model only executes: ``need_translation`` is computed here (rule 1),
the model gets the facts and never guesses a language. No network, no dependencies.
"""

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass

_NAMES = {"ru": "Russian", "en": "English", "uz": "Uzbek (Latin script)"}


@dataclass(frozen=True)
class LangCtx:
    ui_lang: str
    reader_langs: frozenset[str]
    thread_lang: str | None = None  # None: not detected yet, the draft follows the chat

    @classmethod
    def from_ui(cls, ui_lang: str) -> "LangCtx":
        """The pre-F33 behaviour: the user reads only the interface language, thread unknown."""
        return cls(ui_lang, frozenset({ui_lang}))

    @property
    def need_translation(self) -> bool:
        return self.thread_lang is not None and self.thread_lang not in self.reader_langs


def _name(code: str) -> str:
    return f"{_NAMES[code]} ({code})" if code in _NAMES else code


def input_lang(text: str, fallback: str) -> str:
    """The interface language a text asks for: Cyrillic -> ru, English words -> en, anything
    unclear (digits, Uzbek, other scripts) keeps ``fallback``."""
    found = detect_lang(text)
    return found if found in ("ru", "en") else fallback


def lang_rules(ctx: LangCtx) -> str:
    """The language block of a system prompt (i18n.md section 2, rules 1-3 and 7)."""
    thread = (
        _name(ctx.thread_lang) if ctx.thread_lang else "not detected: use the language of the chat"
    )
    readers = ", ".join(_name(c) for c in sorted(ctx.reader_langs)) or _name(ctx.ui_lang)
    lines = [
        "\n\nLanguages (decided by the code, never guess them):",
        f"- Interface language: {_name(ctx.ui_lang)} (ui_lang)",
        f"- reader_langs (the user reads these without translation): {readers}",
        f"- thread_lang: {thread}",
        f"- need_translation: {str(ctx.need_translation).lower()}",
        "- The text of a reply to the other person (propose_reply, propose_message) is always in "
        "thread_lang, whatever language these instructions or the user's own notes are in.",
        "- gist, proposal, questions and every phrase of yours for the user are in ui_lang. Quotes "
        "and names of the other person stay as they wrote them: never translate them.",
    ]
    if ctx.need_translation:
        lines.append(
            "- Translation is needed: in finish also pass translation (the incoming messages "
            "translated into ui_lang) and reply_translation (your reply text translated into "
            "ui_lang). The reply itself stays in thread_lang."
        )
    return "\n".join(lines)


# Uzbek o' g' come with ascii, modifier-letter and right-quote apostrophes: unify them
_APOS_FIX = str.maketrans("\u02bb\u02bc\u2019", "'''")
_WORD = re.compile(r"[^\W\d_]+(?:['`][^\W\d_]+)?")
_EN = frozenset(
    "the a an and or is are was were be to of in on at for with you your i me my we it this that "
    "have has not do does can will would hello hi thanks thank please yes no ok okay what when "
    "where how who tomorrow today meet call send".split()
)
_UZ = frozenset(
    "salom rahmat yaxshi qalaysiz qalay men sen siz bor yoq emas va bilan uchun bu u nima qachon "
    "qayerda xayr ha yo'q kerak kunduz ertaga bugun menga senga ishlar".split()
)
_UZ_MARK = re.compile(r"[oOgG]['`]")
# (script, first, last) code point ranges for the non-Latin alphabets we name
_SCRIPTS = (
    ("ru", 0x0400, 0x04FF),
    ("ja", 0x3040, 0x30FF),
    ("zh", 0x4E00, 0x9FFF),
    ("ko", 0xAC00, 0xD7AF),
    ("ar", 0x0600, 0x06FF),
    ("he", 0x0590, 0x05FF),
    ("el", 0x0370, 0x03FF),
)


def _script(ch: str) -> str | None:
    cp = ord(ch)
    if cp < 0x0250:
        return "latin"
    return next((code for code, lo, hi in _SCRIPTS if lo <= cp <= hi), None)


def detect_lang(text: str) -> str | None:
    """Cheap guess: ru / en / uz (Latin) / ja zh ko ar he el by alphabet, None for digits, emoji
    and anything unclear. The majority of letters wins in mixed text.
    ponytail: Latin is told apart by stop-words only (en vs uz); French, German etc. give None.
    Upgrade to a real detector only if it measurably misses."""
    scripts = Counter(_script(ch) for ch in text if ch.isalpha())
    scripts.pop(None, None)
    if not scripts:
        return None
    script = scripts.most_common(1)[0][0]
    if script != "latin":
        return script
    text = text.translate(_APOS_FIX)
    words = [w.lower() for w in _WORD.findall(text)]
    uz = sum(w in _UZ for w in words) + len(_UZ_MARK.findall(text))
    en = sum(w in _EN for w in words)
    if uz == en == 0:
        return None
    return "uz" if uz > en else "en"


def reader_langs_default(ui_lang: str, own_texts: Iterable[str]) -> frozenset[str]:
    """Rule: ``{ui_lang}`` plus the languages of the user's own outgoing messages (7 days)."""
    return frozenset({ui_lang, *(c for t in own_texts if (c := detect_lang(t)))})
