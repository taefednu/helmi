#!/usr/bin/env python3
"""Helmi sprite pipeline.
Source: assets/characters/src/<key>[.<frame>].txt — 32 lines x 32 chars, each char is a level 0-f (16 greys), '.' = 0.
Output: assets/characters/out/<key>.<frame>.<variant>.<size>.png  (variant: bright|dim, size: 32|64|96|128)
        assets/characters/out/contact-sheet.png  (everything on black, for review)
Nearest-neighbour only. No smoothing, no anti-aliasing.
Usage: python3 tools/sprites/render.py [--src DIR] [--out DIR]
"""
import argparse, pathlib, sys
from PIL import Image, ImageDraw

SIZES = (32, 64, 96, 128)
DIM = 0.45            # dim variant = level * DIM
GREEN = (61, 255, 106) # preview tint only; the glasses get greyscale levels

def parse(path):
    rows = [r.rstrip('\n') for r in path.read_text().splitlines() if r.strip() and not r.startswith('#')]
    if len(rows) != 32 or any(len(r) != 32 for r in rows):
        sys.exit(f"{path}: need 32x32, got {len(rows)} rows / widths {sorted({len(r) for r in rows})}")
    return [[0 if c == '.' else int(c, 16) for c in r] for r in rows]

def to_img(grid, k=1.0):
    im = Image.new('L', (32, 32))
    im.putdata([round(min(15, v * k) * 17) for row in grid for v in row])
    return im

def tint(im):
    return Image.merge('RGB', [im.point(lambda p, c=c: p * c // 255) for c in GREEN])

def main():
    ap = argparse.ArgumentParser()
    root = pathlib.Path(__file__).resolve().parents[2]
    ap.add_argument('--src', default=root / 'assets/characters/src')
    ap.add_argument('--out', default=root / 'assets/characters/out')
    a = ap.parse_args(); src, out = pathlib.Path(a.src), pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    tiles = []
    for f in sorted(src.glob('*.txt')):
        parts = f.stem.split('.'); key = parts[0]; frame = parts[1] if len(parts) > 1 else 'idle'
        g = parse(f)
        for variant, k in (('bright', 1.0), ('dim', DIM)):
            base = to_img(g, k)
            for s in SIZES:
                base.resize((s, s), Image.NEAREST).save(out / f'{key}.{frame}.{variant}.{s}.png')
            tiles.append((f'{key}.{frame}.{variant}', tint(base.resize((128, 128), Image.NEAREST))))
    if not tiles: sys.exit('no sources')
    cols = 4; W, H = 150, 160
    sheet = Image.new('RGB', (cols * W, ((len(tiles) + cols - 1) // cols) * H)); d = ImageDraw.Draw(sheet)
    for i, (name, im) in enumerate(tiles):
        x, y = (i % cols) * W + 11, (i // cols) * H + 6
        sheet.paste(im, (x, y)); d.text((x, y + 134), name, fill=(176, 255, 194))
    sheet.save(out / 'contact-sheet.png'); print(f'{len(tiles)} tiles -> {out}')

if __name__ == '__main__':
    main()
