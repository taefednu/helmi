"""E2E-15: the whole onboarding, then the first minute on the fixture «yesterday». No browser:
the HTML of each step (its «next» link) and the REST of the page."""

import re
from pathlib import Path
from typing import Literal

import pytest

from nod.phone_text import TEXT
from tests.test_first_minute import U, world
from tests.test_phone_pages import phone, set_tg


# tz: E2E-15
@pytest.mark.parametrize("lang", ["en", "ru"])
async def test_onboarding_walk_and_first_minute(tmp_path: Path, lang: Literal["en", "ru"]) -> None:
    x = TEXT[lang]
    c = phone(tmp_path, ui_lang=lang)
    set_tg(c, "connected")  # step 1 offers «Next» only when Telegram is connected
    try:
        path, seen = "/m/onboarding/1", list[int]()
        while path != "/m":  # follow the forward link of each step: 1 -> ... -> 6 -> home
            html = c.get(path).text
            n = int(path.rsplit("/", 1)[1])
            seen.append(n)
            assert x[f"onb{n}_h"] in html
            fwd = [h for h in re.findall(r'href="(/m[^"#?]*)', html) if h.endswith(f"/{n + 1}")]
            path = fwd[0] if fwd else "/m"
            if n == 4:  # the factory step has «Skip» to 5 as well as «Create»
                assert "/m/onboarding/5" in html
            if n == 6:
                path = "/m"
            assert len(seen) <= 6
    finally:
        c.__exit__(None, None, None)
    assert seen == [1, 2, 3, 4, 5, 6]

    api, hub, _ = await world(lang)
    d = (await api.get(U)).json()
    assert (d["total"], d["not_needed"], d["would_answer"], d["promises"]) == (7, 4, 3, 1)
    keys = [s["key"] for s in d["suggestions"]][:2]  # the page switches the first two on
    made = (await api.post(U + "/agents", json={"keys": keys})).json()
    assert made["created"] == keys and len(hub.pushed) == 1
