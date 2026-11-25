# ruff: noqa: RUF001  # Cyrillic test inputs are the point
from nod import display as d


def test_gist_long_russian_paragraph_cuts_at_first_sentence() -> None:
    text = "Привет, Илиан! Можешь завтра прислать отчёт по продажам за квартал, а ещё договор. " * 3
    assert d.gist(text) == "Привет, Илиан!…"


def test_gist_long_without_sentence_end_is_hard_cut() -> None:
    out = d.gist("слово " * 40)
    assert len(out) == d.GIST_MAX and out.endswith("…")


def test_gist_many_lines_first_line_and_ellipsis() -> None:
    assert d.gist("первая\nвторая\nтретья\nчетвёртая") == "первая…"


def test_gist_two_short_lines_kept() -> None:
    assert d.gist("первая\n\nвторая") == "первая\nвторая"


def test_gist_two_lines_over_budget() -> None:
    a = "а" * 60
    assert d.gist(f"{a}\n{a}") == a + "…"


def test_links_of_all_kinds() -> None:
    s = "see https://a.io/x?y=1, www.b.org/p t.me/chan/5 example.com/path and site.uz."
    assert d.gist(s) == "see [link], [link] [link] [link] and [link]."


def test_not_a_link() -> None:
    assert d.gist("Hi.There, 3.14 and file.txt") == "Hi.There, 3.14 and file.txt"


def test_preview_keeps_links_but_cleans_the_rest() -> None:
    out = d.preview("go https://a.io/x 🙌 o\u02bbz")
    assert out == "go https://a.io/x o'z"


def test_uzbek_modifier_apostrophe() -> None:
    for f in (d.from_, d.gist, d.proposal, d.preview):
        assert f("o\u02bbzbek g\u02bboya") == "o'zbek g'oya"


def test_emoji_only_is_placeholder() -> None:
    for f in (d.from_, d.gist, d.proposal, d.preview):
        assert f("🙌🔥") == "(emoji)"
        assert f("👨‍👩‍👧 🇺🇿 ✓ ✕") == "(emoji)"


def test_mixed_emoji_text() -> None:
    assert d.gist("Спасибо 🙌 большое 👨‍👩‍👧 !") == "Спасибо большое !"
    assert d.gist("ok ✓ done 👍🏽 🇺🇿") == "ok done"


def test_glasses_font_symbols_survive() -> None:
    assert d.gist("▶ Tap ★") == "▶ Tap ★"


def test_empty_and_blank() -> None:
    for f in (d.from_, d.gist, d.proposal, d.preview):
        assert f("") == "" and f("  \n ") == ""


def test_from_cut_by_graphemes_not_codepoints() -> None:
    # combining marks must not be split from their base; the code points fit the limit too
    out = d.from_("e\u0301" * 30)
    assert out == "e\u0301" * 11 + "…"
    assert len(out) <= d.FROM_MAX


def test_from_fits_the_card_schema_in_code_points() -> None:
    name = "प्रियंका शर्मा कृष्णमूर्ति श्रीनिवासन"  # 22 graphemes, 37 code points
    out = d.from_(name)
    assert len(d.graphemes(out)) <= d.FROM_MAX and len(out) <= d.FROM_MAX
    assert out.endswith("…") and name.startswith(out[:-1])
    for f, n in ((d.proposal, d.PROPOSAL_MAX), (d.preview, d.PREVIEW_MAX)):
        assert len(f(name * 8)) <= n
    assert len(d.gist(name * 4)) <= d.GIST_MAX


def test_proposal_and_preview_limits() -> None:
    assert len(d.proposal("x" * 100)) == d.PROPOSAL_MAX
    assert len(d.preview("y " * 200)) <= d.PREVIEW_MAX
    assert d.preview("y" * 200).endswith("…")


def test_from_and_proposal_replace_links() -> None:
    assert d.from_("t.me/foo") == "[link]"
    assert d.proposal("open https://x.io/a") == "open [link]"
