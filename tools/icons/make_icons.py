"""Рисует 9 иконок Nod (64 и 20 px, bright/dim) и контактный лист. Запуск:
uv run --directory tools python icons/make_icons.py
Чёрный фон = выключен. Вектор в сетке 24x24, рендер 8x, сжатие LANCZOS: вывод детерминирован.
"""

import itertools
import math
from collections.abc import Callable
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "glasses/src/assets/icons"
SHEET = ROOT / "glasses/e2e/__screens__/icons-sheet.png"
SIZES = (64, 20)
LEVELS = {"bright": 255, "dim": 115}  # dim ≈ 45 %
SS = 8  # суперсэмплинг
W = 2.6  # толщина штриха в сетке 24 (≈2.2 px при 20 px)

Pt = tuple[float, float]


class Pen:
    def __init__(self, size: int) -> None:
        self.k = size * SS / 24
        self.im = Image.new("L", (size * SS, size * SS), 0)
        self.d = ImageDraw.Draw(self.im)

    def _p(self, p: Pt) -> Pt:
        return (p[0] * self.k, p[1] * self.k)

    def dot(self, c: Pt, r: float) -> None:
        x, y = self._p(c)
        r *= self.k
        self.d.ellipse((x - r, y - r, x + r, y + r), fill=255)

    def line(self, pts: list[Pt], w: float = W, closed: bool = False) -> None:
        seq = [*pts, pts[0]] if closed else pts
        for a, b in itertools.pairwise(seq):
            self.d.line((*self._p(a), *self._p(b)), fill=255, width=round(w * self.k))
        for p in seq:
            self.dot(p, w / 2)

    def ring(self, c: Pt, r: float, w: float = W) -> None:
        x, y = self._p(c)
        R = r * self.k
        self.d.ellipse((x - R, y - R, x + R, y + R), outline=255, width=round(w * self.k))

    def fill(self, pts: list[Pt]) -> None:
        self.d.polygon([self._p(p) for p in pts], fill=255)

    def done(self, size: int) -> Image.Image:
        return self.im.resize((size, size), Image.Resampling.LANCZOS)


def inbox(p: Pen) -> None:
    p.line([(3, 13), (6.5, 4.5), (17.5, 4.5), (21, 13)])
    p.line([(3, 13), (3, 20), (21, 20), (21, 13), (15.5, 13), (14, 16)])
    p.line([(14, 16), (10, 16), (8.5, 13), (3, 13)])


def errands(p: Pen) -> None:
    p.line([(3.5, 6), (5.5, 8), (9, 4)])
    p.line([(3.5, 15), (5.5, 17), (9, 13)])
    p.line([(13, 6.5), (21, 6.5)])
    p.line([(13, 15.5), (21, 15.5)])


def clients(p: Pen) -> None:
    p.ring((8.5, 8), 3.4)
    p.line([(2.5, 20), (2.5, 17), (5, 14.5), (12, 14.5), (14.5, 17), (14.5, 20)])
    p.ring((16.5, 6.5), 2.8)
    p.line([(17, 12), (19.5, 13), (21.5, 15.5), (21.5, 19)])


def pitcher(p: Pen) -> None:
    p.line([(4, 4.5), (20, 4.5), (20, 15), (11, 15), (6.5, 20), (6.5, 15), (4, 15)], closed=True)
    p.line([(8.5, 9.8), (15.5, 9.8)])


def digest(p: Pen) -> None:
    for y in (5, 12, 19):
        p.line([(3.5, y), (20.5, y)])


def post(p: Pen) -> None:
    p.line([(2.5, 11), (21.5, 3), (15, 21), (11.5, 14), (2.5, 11)])
    p.line([(11.5, 14), (21.5, 3)])


def calendar(p: Pen) -> None:
    p.line([(3, 6), (21, 6), (21, 21), (3, 21)], closed=True)
    p.line([(3, 11), (21, 11)])
    p.line([(8, 2.5), (8, 7)])
    p.line([(16, 2.5), (16, 7)])
    for x, y in ((8, 15), (16, 15)):
        p.dot((x, y), 1.4)


def star(p: Pen) -> None:
    pts = []
    for i in range(10):
        r = 10.5 if i % 2 == 0 else 4.8
        a = -math.pi / 2 + i * math.pi / 5
        pts.append((12 + r * math.cos(a), 12.8 + r * math.sin(a)))
    p.fill(pts)
    p.line(pts, w=1.6, closed=True)


def generic(p: Pen) -> None:
    p.ring((12, 12), 8.6)
    p.dot((12, 12), 2.6)


ICONS: dict[str, Callable[[Pen], None]] = {
    "inbox": inbox, "errands": errands, "clients": clients, "pitcher": pitcher,
    "digest": digest, "post": post, "calendar": calendar, "star": star, "generic": generic,
}  # fmt: skip


def render(name: str, size: int) -> Image.Image:
    pen = Pen(size)
    ICONS[name](pen)
    return pen.done(size)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name in ICONS:
        for size in SIZES:
            base = render(name, size)
            for bright, level in LEVELS.items():
                img = base.point(lambda v, lv=level: round(v * lv / 255))
                img.save(OUT / f"{name}-{size}-{bright}.png", optimize=False)
    # контактный лист: ряд = размер, три строки: серый x3, зелёный x3 (bright/dim)
    cell, pad = 64 * 3, 16
    names = list(ICONS)
    rows = [(s, b) for s in SIZES for b in LEVELS]
    sheet = Image.new("RGB", (pad + len(names) * (cell + pad), pad + len(rows) * 2 * (cell + pad)))
    for r, (size, bright) in enumerate(rows):
        for i, name in enumerate(names):
            im = Image.open(OUT / f"{name}-{size}-{bright}.png").convert("L")
            im = im.resize((size * 3, size * 3), Image.Resampling.NEAREST)
            grey = Image.merge("RGB", (im, im, im))
            green = Image.merge("RGB", (im.point(lambda v: 0), im, im.point(lambda v: v // 3)))
            x = pad + i * (cell + pad)
            y = pad + r * 2 * (cell + pad)
            sheet.paste(grey, (x, y))
            sheet.paste(green, (x, y + cell + pad))
    SHEET.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(SHEET, optimize=False)


if __name__ == "__main__":
    main()
