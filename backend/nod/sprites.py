"""A built persona face as a PNG for the glasses (characters.md section 7): the parts of
assets/characters/parts.json stacked in layer order, the same greyscale as the hero PNGs
(mode L, level n -> n*17, nearest-neighbour). The composition mirrors tools/sprites/render.py;
only keys of the parts file are accepted, so a request never names a path."""

import io
import json
from functools import cache
from pathlib import Path
from typing import Any

from PIL import Image

from nod.agent.spec import LAYERS

ROOT = Path(__file__).resolve().parents[2] / "assets" / "characters"
SIZES = (64, 96, 128)
DIM = 0.45  # as tools/sprites/render.py: the dim variant is level * DIM


@cache
def _index() -> dict[str, dict[str, str]]:
    """layer -> key -> file of parts.json ({} when the file is not there)."""
    try:
        raw = json.loads((ROOT / "parts.json").read_text(encoding="utf-8"))["parts"]
    except (OSError, KeyError, ValueError):
        return {}
    return {layer: {k: v["file"] for k, v in raw.get(layer, {}).items()} for layer in LAYERS}


@cache
def _grid(file: str) -> list[list[int | None]]:
    rows = [
        r for r in (ROOT / file).read_text(encoding="utf-8").splitlines()
        if r.strip() and not r.startswith("#")
    ]  # fmt: skip
    return [[None if c == "." else int(c, 16) for c in r[:32]] for r in rows[:32]]


def parse_parts(raw: str) -> dict[str, str] | None:
    """``{"head": "round", ...}`` or the keys in layer order, comma separated. None: not a full
    set of keys of parts.json."""
    got: dict[str, Any]
    try:
        got = (
            json.loads(raw)
            if raw.lstrip().startswith("{")
            else dict(zip(LAYERS, raw.split(","), strict=True))
        )
    except ValueError:
        return None
    index = _index()
    ok = (
        isinstance(got, dict)  # pyright: ignore[reportUnnecessaryIsInstance]
        and set(got) == set(LAYERS) and index
        and all(isinstance(v, str) and v in index[k] for k, v in got.items())
    )  # fmt: skip
    return {k: got[k] for k in LAYERS} if ok else None


def render(parts: dict[str, str], size: int, bright: bool = True) -> bytes:
    """PNG bytes; ``parts`` is checked by ``parse_parts``, ``size`` is one of SIZES."""
    grid = [[0] * 32 for _ in range(32)]
    for layer in LAYERS:
        for y, row in enumerate(_grid(_index()[layer][parts[layer]])):
            for x, v in enumerate(row):
                if v is not None:
                    grid[y][x] = v
    k = 1.0 if bright else DIM
    im = Image.frombytes("L", (32, 32), bytes(round(min(15, v * k) * 17) for r in grid for v in r))
    out = io.BytesIO()
    im.resize((size, size), Image.Resampling.NEAREST).save(  # pyright: ignore
        out, "PNG"
    )
    return out.getvalue()
