#!/usr/bin/env python3
"""Helmi sprite pipeline.

Heroes:  assets/characters/src/<key>[.<frame>].txt - 32 lines x 32 chars, level 0-f, '.' = 0. frame defaults to idle.
Parts:   assets/characters/parts/<layer>/<key>.txt - same, but '.' is transparent. Index: assets/characters/parts.json.
Output:  assets/characters/out/<key>.<frame>.<bright|dim>.<32|64|96|128>.png   (git-ignored, except the sheets)
         assets/characters/out/contact-sheet.png   heroes, every frame + dim + one-level silhouettes (review)
         assets/characters/out/parts-sheet.png     10 random assemblies from parts.json
         glasses/src/assets/characters/<key>.<frame>.<bright|dim>.<64|96|128>.png   for the glasses
Glasses format: 8-bit greyscale PNG (mode L, level n -> n*17), exactly the container size, black = off.
  The host converts it to 4-bit grey itself (sdk-reference / glasses-ui: "SDK converts common formats internally",
  ImageRawDataUpdate.imageData accepts number[] | base64 | Uint8Array | ArrayBuffer); same format as glasses/src/assets/icons.
Glyphs:  assets/characters/glyphs/<name>.<20|32>.txt - own N x N grid, drawn per size (no resampling).
         -> glasses/src/assets/glyphs/<name>-<20|32>-<bright|dim>.png, mode L, same naming as glasses/src/assets/icons.
Nearest-neighbour only. Usage: python3 tools/sprites/render.py [--seed N]
"""
import argparse, json, pathlib, random, sys
from PIL import Image, ImageDraw

SIZES = (32, 64, 96, 128)
GLASSES_SIZES = (64, 96, 128)
DIM = 0.45             # dim variant = level * DIM
GREEN = (61, 255, 106) # preview tint only; the glasses get greyscale levels
ROOT = pathlib.Path(__file__).resolve().parents[2]

def parse(path, transparent=False, n=32):
    rows = [r.rstrip('\n') for r in path.read_text().splitlines() if r.strip() and not r.startswith('#')]
    if len(rows) != n or any(len(r) != n for r in rows):
        sys.exit(f"{path}: need {n}x{n}, got {len(rows)} rows / widths {sorted({len(r) for r in rows})}")
    return [[(None if transparent else 0) if c == '.' else int(c, 16) for c in r] for r in rows]

def to_img(grid, k=1.0):
    im = Image.new('L', (len(grid), len(grid)))
    im.putdata([round(min(15, (v or 0) * k) * 17) for row in grid for v in row])
    return im

def tint(im):
    return Image.merge('RGB', [im.point(lambda p, c=c: p * c // 255) for c in GREEN])

def up(im, s):
    return im.resize((s, s), Image.NEAREST)

def silhouette(grid):
    return [[8 if v else 0 for v in row] for row in grid]

def compose(parts, layers, index, base):
    """Stack parts {layer: key} in `layers` order; '.' is transparent. Returns a 32x32 grid."""
    grid = [[0] * 32 for _ in range(32)]
    for layer in layers:
        key = parts.get(layer)
        if key is None: continue
        g = parse(base / index[layer][key]['file'], transparent=True)
        for y in range(32):
            for x in range(32):
                if g[y][x] is not None: grid[y][x] = g[y][x]
    return grid

def sheet(tiles, cols, cell, bg=(0, 0, 0)):
    """tiles: [(label, RGB image)]; cell = (w, h); image drawn top-left with 6px pad, label below."""
    W, H = cell
    out = Image.new('RGB', (cols * W, ((len(tiles) + cols - 1) // cols) * H), bg); d = ImageDraw.Draw(out)
    for i, (name, im) in enumerate(tiles):
        x, y = (i % cols) * W + 6, (i // cols) * H + 4
        out.paste(im, (x, y)); d.text((x, y + im.height + 2), name, fill=(176, 255, 194))
    return out

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--src', default=ROOT / 'assets/characters/src')
    ap.add_argument('--out', default=ROOT / 'assets/characters/out')
    ap.add_argument('--glasses', default=ROOT / 'glasses/src/assets/characters')
    ap.add_argument('--seed', type=int, default=7)
    a = ap.parse_args(); src, out, gl = pathlib.Path(a.src), pathlib.Path(a.out), pathlib.Path(a.glasses)
    out.mkdir(parents=True, exist_ok=True); gl.mkdir(parents=True, exist_ok=True)

    heroes = {}  # key -> {frame: grid}
    for f in sorted(src.glob('*.txt')):
        p = f.stem.split('.'); heroes.setdefault(p[0], {})[p[1] if len(p) > 1 else 'idle'] = parse(f)
    if not heroes: sys.exit('no sources')
    for key, frames in heroes.items():
        if 'idle' not in frames: sys.exit(f'{key}: idle frame is required')
    if 'sleep' not in heroes.get('postman', {}): sys.exit('postman.sleep is required (S21)')

    rows = []
    for key, frames in heroes.items():
        row = []
        for frame, g in frames.items():
            for variant, k in (('bright', 1.0), ('dim', DIM)):
                base = to_img(g, k)
                for s in SIZES: up(base, s).save(out / f'{key}.{frame}.{variant}.{s}.png')
                for s in GLASSES_SIZES: up(base, s).save(gl / f'{key}.{frame}.{variant}.{s}.png')
            row.append((f'{key}.{frame}', tint(up(to_img(g), 96))))
        row.append((f'{key} dim', tint(up(to_img(frames['idle'], DIM), 96))))
        row.append((f'{key} 64', tint(up(to_img(frames['idle']), 64))))
        row.append((f'{key} sil', tint(up(to_img(silhouette(frames['idle'])), 64))))
        rows.append(row)
    cols = max(len(r) for r in rows)
    flat = []
    for r in rows: flat += r + [('', Image.new('RGB', (1, 1)))] * (cols - len(r))
    sheet(flat, cols, (106, 118)).save(out / 'contact-sheet.png')

    glyph_dir, glyph_out = ROOT / 'assets/characters/glyphs', ROOT / 'glasses/src/assets/glyphs'
    if glyph_dir.exists():
        glyph_out.mkdir(parents=True, exist_ok=True); tiles = []
        for f in sorted(glyph_dir.glob('*.txt')):
            name, n = f.stem.rsplit('.', 1); g = parse(f, n=int(n))
            for variant, k in (('bright', 1.0), ('dim', DIM)):
                to_img(g, k).save(glyph_out / f'{name}-{n}-{variant}.png')
            for k in (1.0, DIM):
                tiles.append((f'{name} {n}' + (' dim' if k < 1 else ''), tint(up(to_img(g, k), int(n) * 4))))
        if tiles: sheet(tiles, 4, (140, 150)).save(out / 'glyphs-sheet.png')

    pj = ROOT / 'assets/characters/parts.json'
    if pj.exists():
        meta = json.loads(pj.read_text()); layers, index = meta['layers'], meta['parts']
        for layer in layers:
            if not index.get(layer): sys.exit(f'parts.json: layer {layer} is empty')
        rnd = random.Random(a.seed); tiles = []
        for i in range(10):
            parts = {l: rnd.choice(sorted(index[l])) for l in layers}
            g = compose(parts, layers, index, ROOT / 'assets/characters')
            tiles.append((' '.join(parts[l] for l in layers[:2]) + '\n' + ' '.join(parts[l] for l in layers[2:]),
                          tint(up(to_img(g), 96))))
        sheet(tiles, 5, (130, 136)).save(out / 'parts-sheet.png')
        default = {'head': 'round', 'mouth': 'smile', 'eyes': 'dots'}  # catalog: each part on a plain build
        cat = [(f'{l}.{k}', tint(up(to_img(compose({**default, l: k}, layers, index, ROOT / 'assets/characters')), 64)))
               for l in layers for k in sorted(index[l])]
        sheet(cat, 10, (76, 82)).save(out / 'parts-catalog.png')
    print(f'{sum(len(f) for f in heroes.values())} frames, {len(heroes)} heroes -> {out}, {gl}')

if __name__ == '__main__':
    main()
