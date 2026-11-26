# ruff: noqa: RUF001  # Cyrillic in the self-test
"""F33 parity: every locale dictionary (module-level dict keyed {"en", "ru"}: PHRASES, phone_text
TEXT, the module `_T`, `_COPY`, `_SEND_*` ...) has the same keys in both languages, no empty
texts, and the same `{placeholders}` (a missing one breaks `.format` in one language only)."""

import importlib
import re
from pathlib import Path
from typing import Any, cast

import pytest

NOD = Path(__file__).resolve().parent.parent / "nod"
HOLE = re.compile(r"\{(\w*)\}")
# ru drops {n} on purpose: a name needs a Russian case ending, so the text says "им" ("them").
# Extra format arguments are harmless, so only this one path may differ.
PLACEHOLDER_EXCEPTIONS = {"errands._T.sent_now"}


def _locale_dicts() -> list[tuple[str, dict[str, Any]]]:
    found: list[tuple[str, dict[str, Any]]] = []
    for p in sorted(NOD.glob("*.py")):
        mod = importlib.import_module(f"nod.{p.stem}")
        for name, v in vars(mod).items():
            if isinstance(v, dict) and set(cast("dict[Any, Any]", v)) == {"en", "ru"}:
                found.append((f"{p.stem}.{name}", cast("dict[str, Any]", v)))
    return found


def _diff(path: str, en: Any, ru: Any) -> list[str]:
    if isinstance(en, dict) and isinstance(ru, dict):
        d_en, d_ru = cast("dict[Any, Any]", en), cast("dict[Any, Any]", ru)
        bad = [f"{path}: key {k!r} only in en" for k in sorted(d_en.keys() - d_ru.keys(), key=str)]
        bad += [f"{path}: key {k!r} only in ru" for k in sorted(d_ru.keys() - d_en.keys(), key=str)]
        for k in d_en.keys() & d_ru.keys():
            bad += _diff(f"{path}.{k}", d_en[k], d_ru[k])
        return bad
    if isinstance(en, tuple | list) and isinstance(ru, tuple | list):
        s_en, s_ru = list(cast("list[Any]", en)), list(cast("list[Any]", ru))
        if len(s_en) != len(s_ru):
            return [f"{path}: {len(s_en)} items in en, {len(s_ru)} in ru"]
        return [
            m
            for i, (a, b) in enumerate(zip(s_en, s_ru, strict=True))
            for m in _diff(f"{path}[{i}]", a, b)
        ]
    if isinstance(en, str) and isinstance(ru, str):
        if not en.strip() or not ru.strip():
            return [f"{path}: empty text"]
        if path not in PLACEHOLDER_EXCEPTIONS and sorted(HOLE.findall(en)) != sorted(
            HOLE.findall(ru)
        ):
            return [f"{path}: placeholders differ: {HOLE.findall(en)} vs {HOLE.findall(ru)}"]
        return []
    a, b = type(cast("object", en)), type(cast("object", ru))
    return [] if a is b else [f"{path}: {a.__name__} vs {b.__name__}"]


def test_known_dictionaries_are_found() -> None:
    names = {n for n, _ in _locale_dicts()}
    assert {"phrases.PHRASES", "phone_text.TEXT", "executor._SEND_FAILED"} <= names


@pytest.mark.parametrize("name,d", _locale_dicts(), ids=lambda x: x if isinstance(x, str) else "")
def test_ru_en_parity(name: str, d: dict[str, Any]) -> None:
    assert not _diff(name, d["en"], d["ru"])


@pytest.mark.parametrize("lang", ["en", "ru"])
def test_pages_render_in_each_language(lang: str) -> None:
    from nod.gateway import pair_page_html
    from nod.google_auth import done_page
    from nod.tg_web import tg_page

    for html in (pair_page_html(lang), tg_page(lang), done_page(lang)):
        assert f'<html lang="{lang}"' in html and "{@" not in html
    assert ("Код неверный" in pair_page_html(lang)) == (lang == "ru")
    assert ("\\u041a\\u043e\\u0434" in tg_page(lang)) == (lang == "ru")  # JSON-escaped ru texts


def test_parity_catches_gaps() -> None:
    assert _diff("x", {"a": "hi {n}"}, {"a": "привет"})
    assert _diff("x", {"a": "hi"}, {})
    assert _diff("x", {"a": "hi"}, {"a": " "})
    assert _diff("x", ("a", "b"), ("а",))
