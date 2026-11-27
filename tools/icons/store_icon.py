"""Иконка стора Even Hub: генерация и проверка.
Правила: everything-evenhub, cli-reference, Icon rules.

uv run --directory tools python icons/store_icon.py --check \
    ../assets/store/icon-24.png
uv run --directory tools python icons/store_icon.py --check ../assets/store/icon-24.png
uv run --directory tools python icons/store_icon.py --listing \
    ../docs/submission/store-listing.md

PNG <= 1 МБ; ровно 24x24; пиксель прозрачный или непрозрачный #F4F4F4; горящие пиксели
блоками 2x2 по растру. Знак: буква H из блоков 2x2 (сетка 12x12).
"""

import re
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "assets/store"
INK = (0xF4, 0xF4, 0xF4, 0xFF)
SIZE = 24
MAX_BYTES = 1_000_000
TAGLINE_MAX, DESC_MAX = 50, 2000

# 12x12 ячеек по 2x2 пикселя: две стойки и перекладина.
GLYPH = [
    "............",
    ".##......##.",
    ".##......##.",
    ".##......##.",
    ".##......##.",
    ".##########.",
    ".##########.",
    ".##......##.",
    ".##......##.",
    ".##......##.",
    ".##......##.",
    "............",
]


def render() -> Image.Image:
    im = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    for cy, row in enumerate(GLYPH):
        for cx, ch in enumerate(row):
            if ch == "#":
                for dy in (0, 1):
                    for dx in (0, 1):
                        im.putpixel((cx * 2 + dx, cy * 2 + dy), INK)
    return im


def check(path: Path) -> list[str]:
    """Пустой список: иконка годна. Иначе причина и координата."""
    if path.stat().st_size > MAX_BYTES:
        return [f"file is {path.stat().st_size} bytes, max {MAX_BYTES}"]
    im = Image.open(path)
    if im.format != "PNG":
        return [f"format is {im.format}, must be PNG"]
    if im.size != (SIZE, SIZE):
        return [f"size is {im.size[0]}x{im.size[1]}, must be {SIZE}x{SIZE}"]
    px = im.convert("RGBA").load()
    assert px is not None
    for y in range(SIZE):
        for x in range(SIZE):
            r, g, b, a = px[x, y]
            if a == 0:
                continue
            if (r, g, b, a) != INK:
                return [
                    f"icon pixel ({x}, {y}) is #{r:02X}{g:02X}{b:02X} alpha {a}; "
                    "every visible pixel must be opaque #F4F4F4"
                ]
    lit = [[px[x, y][3] != 0 for x in range(SIZE)] for y in range(SIZE)]
    used = [[False] * SIZE for _ in range(SIZE)]
    for y in range(SIZE):
        for x in range(SIZE):
            if not lit[y][x] or used[y][x]:
                continue
            ok = x < SIZE - 1 and y < SIZE - 1
            ok = ok and lit[y][x + 1] and lit[y + 1][x] and lit[y + 1][x + 1]
            if not ok or used[y][x + 1] or used[y + 1][x] or used[y + 1][x + 1]:
                return [f"icon pixel ({x}, {y}) is not part of a raster-aligned 2x2 block"]
            for dy in (0, 1):
                for dx in (0, 1):
                    used[y + dy][x + dx] = True
    return []


def listing(path: Path) -> list[str]:
    """Длины tagline и описания из store-listing.md."""
    text = path.read_text(encoding="utf-8")
    tag = re.search(r"^Tagline:\s*(.+)$", text, re.M)
    desc = re.search(r"^## Description \(en\)\n+```\n(.*?)\n```", text, re.M | re.S)
    if not tag or not desc:
        return ["listing: no Tagline line or no code block under Description (en)"]
    t, d = tag.group(1).strip(), desc.group(1)
    print(f"tagline {len(t)}/{TAGLINE_MAX}, description {len(d)}/{DESC_MAX}")
    errs = []
    if not 1 <= len(t) <= TAGLINE_MAX:
        errs.append(f"tagline {len(t)} chars, allowed 1..{TAGLINE_MAX}")
    if not 1 <= len(d) <= DESC_MAX:
        errs.append(f"description {len(d)} chars, allowed 1..{DESC_MAX}")
    return errs


def main(argv: list[str]) -> int:
    if len(argv) == 3 and argv[1] in ("--check", "--listing"):
        errs = check(Path(argv[2])) if argv[1] == "--check" else listing(Path(argv[2]))
        for e in errs:
            print(e, file=sys.stderr)
        print("FAIL" if errs else "OK")
        return 1 if errs else 0
    OUT.mkdir(parents=True, exist_ok=True)
    im = render()
    im.save(OUT / "icon-24.png")
    # превью только для глаз: 24 -> 240, ближайший сосед, на тёмном фоне очков
    big = im.resize((SIZE * 10, SIZE * 10), Image.NEAREST)
    bg = Image.new("RGBA", big.size, (0, 0, 0, 255))
    bg.alpha_composite(big)
    bg.convert("RGB").save(OUT / "icon-preview.png")
    print(f"wrote {OUT}/icon-24.png, icon-preview.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
