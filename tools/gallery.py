"""Gallery of every glasses screen (mock previews) in ru and en: one HTML and one PNG contact sheet.

Run (outside the sandbox: vite and the simulator need ports and a display):
  uv run --directory tools python gallery.py
Per language one vite dev server (the language is VITE_NOD_LANG, there is no &lang= query);
the simulator has no navigation, so it is restarted per frame (as in sim_flow.py).
Output: docs/screens/gallery.html, gallery.png, img/<lang>-<name>.png. Exit 1 = a frame was
empty or the console had errors/warnings. Product code is not touched.
"""

import html
import os
import shutil
import sys
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from e2e_replay import spawn, wait_http
from sim_flow import Flow, console_problems, simulator
from sim_smoke import stop

ROOT = Path(__file__).resolve().parent.parent
GLASSES = ROOT / "glasses"
OUT = ROOT / "docs" / "screens"
REFS = ROOT / "docs" / "product" / "refs"
LANGS = {"ru": 5181, "en": 5182}
SIM_PORT = 9951
SCALE = 0.75  # contact sheet frame scale: 432x216

# preview -> S code of glasses-ux-v3.md / glasses-ux-v2.md ("" = not sure, the caption is the name)
# no preview gives a clean S2' of the Postman (people opens the card + a menu): the reference is tied to agent_card
CODES = {
    "listening": "S10", "thinking": "S9", "pairing": "S20", "failed": "S16", "done": "S3",
    "sending": "S5", "offline": "S16", "incoming": "S1'", "undoing": "S5", "catch_up": "S15",
    "home": "S1'", "home_more": "S1'", "agent_card": "S2' (Сводчик)", "more": "S1'", "receipt": "S8",
    "undone": "S5", "errands": "S6'", "clients": "S6'", "pitcher": "S6'", "agent_empty": "S6'",
    "inbox_empty": "S6'", "people": "S4", "item_needs_you": "S7'", "item_waiting": "S7'",
    "item_done": "S7'", "item_failed": "S7'", "item_listening": "S10", "agent_thinking": "S9",
    "agent_slow": "S9", "digest_compact": "S6'", "pitch_prompter": "S14",
    "pitch_prompter_next": "S14", "new_agent": "S11'", "new_agent_no_trial": "S11'",
    "remembered": "S12", "lang_en": "S1'", "lang_ru": "S1'",
}  # fmt: skip
# extra frames: (name, query) on top of the previews; S11' as 4 images
EXTRA = {"new_agent_img": ("new_agent", "&s11=img")}
CODES["new_agent_img"] = "S11'"
# reference: (name, lang) -> file in docs/product/refs ; hire-image-mode.png appears later
REF_FOR = {
    ("agent_card", "ru"): "v4/card.png",  # reference of S2' (Postman); the closest preview is the Digest card
    ("home", "ru"): "v4/home.png",
    ("item_needs_you", "ru"): "v4/item.png",
    ("inbox_empty", "ru"): "v4/inbox_empty.png",
    ("done", "ru"): "v4/done.png",
    ("new_agent_img", "ru"): "v4/s11-ref.png",  # reference of S11'
    ("new_agent", "ru"): "hire-image-mode.png",
}


def preview_names() -> list[str]:
    src = (GLASSES / "src" / "config.ts").read_text(encoding="utf-8")
    block = src.split("PREVIEW_SCREENS = [", 1)[1].split("] as const", 1)[0]
    names = [
        ln.strip().strip(",").strip("'") for ln in block.splitlines() if ln.strip().startswith("'")
    ]
    missing = [n for n in names if n not in CODES]
    if missing:
        print(f"NOTE no S code for {missing}: caption is the name only")
    return names


def shoot(exe: str, lang: str, names: list[tuple[str, str, str]]) -> list[str]:
    """One vite per language, a simulator per frame. Returns problems."""
    port = LANGS[lang]
    env = {**os.environ, "VITE_NOD_LANG": lang, "VITE_NOD_MODE": "mock"}
    vite = spawn(["pnpm", "exec", "vite", "--port", str(port), "--strictPort"], env, GLASSES)
    bad: list[str] = []
    try:
        if not wait_http(f"http://localhost:{port}", 60):
            return [f"vite {lang} did not start"]
        for key, preview, extra in names:
            url = f"http://localhost:{port}/?preview={preview}{extra}"
            with simulator(exe, url, SIM_PORT, 40) as (_, f):
                if f is None:
                    bad.append(f"{lang}-{key}: simulator not ready")
                    continue
                assert isinstance(f, Flow)
                time.sleep(1.0)  # let the screen settle (animations never go quiet)
                im, _ = f.shot()
                black = Image.new("RGBA", im.size, (0, 0, 0, 255))
                black.alpha_composite(im)
                black.convert("RGB").save(OUT / "img" / f"{lang}-{key}.png")
                if not any(im.getchannel("A").tobytes()):
                    bad.append(f"{lang}-{key}: empty frame")
                bad += [f"{lang}-{key}: {p}" for p in console_problems(f, {})]
            print(f"shot {lang}-{key}", flush=True)
    finally:
        stop(vite)
    return bad


def ref_path(ref: str) -> Path:
    """hire-image-mode.png is two halves: the reference is the left 576x288, the right one (the
    288x144 tile scheme) is stale. The crop goes to img/ so the html can point at it."""
    if ref != "hire-image-mode.png":
        return REFS / ref
    out = OUT / "img" / f"ref-{ref}"
    Image.open(REFS / ref).crop((0, 0, 576, 288)).save(out)
    return out


def caption(key: str, preview: str) -> str:
    code = CODES.get(key, "")
    return f"{code} · {key}" if code else key


def write_html(keys: list[str]) -> None:
    rows = []
    for k in keys:
        cells = []
        for lang in LANGS:
            cells.append(f'<img src="img/{lang}-{k}.png" alt="{lang} {k}">')
        ref = REF_FOR.get((k, "ru"))
        cells.append(
            f'<img src="img/{ref_path(ref).name}">' if ref and (REFS / ref).exists() else ""
        )
        tds = "".join(
            f"<td>{c}<div>{html.escape(n)}</div></td>"
            for c, n in zip(cells, [*LANGS, "ref"], strict=True)
        )
        rows.append(f"<tr><th>{html.escape(caption(k, k))}</th>{tds}</tr>")
    (OUT / "gallery.html").write_text(
        "<!doctype html><meta charset=utf-8><title>Helmi glasses screens</title>"
        "<style>body{background:#111;color:#ccc;font:14px monospace}img{width:576px;"
        "image-rendering:pixelated;display:block}td,th{padding:6px;vertical-align:top}"
        "th{text-align:left;width:14em}td div{color:#777}</style>"
        f"<h1>Helmi glasses screens ({time.strftime('%Y-%m-%d %H:%M')})</h1>"
        f"<table>{''.join(rows)}</table>",
        encoding="utf-8",
    )


def write_sheet(keys: list[str]) -> None:
    w, h = int(576 * SCALE), int(288 * SCALE)
    cols = [*LANGS, "ref"]
    pad, lab = 8, 22
    sheet = Image.new("RGB", (len(cols) * (w + pad) + pad, len(keys) * (h + lab + pad) + pad),
                      (17, 17, 17))  # fmt: skip
    d = ImageDraw.Draw(sheet)
    font = ImageFont.load_default(size=14)
    for r, k in enumerate(keys):
        y = pad + r * (h + lab + pad)
        for c, col in enumerate(cols):
            x = pad + c * (w + pad)
            path = OUT / "img" / f"{col}-{k}.png"
            if col == "ref":
                ref = REF_FOR.get((k, "ru"))
                path = ref_path(ref) if ref and (REFS / ref).exists() else path
            if path.exists():
                d.text((x, y), f"{caption(k, k)} · {col}", fill=(200, 200, 200), font=font)
                im = Image.open(path).convert("RGB").resize((w, h), Image.Resampling.LANCZOS)
                sheet.paste(im, (x, y + lab))
    sheet.save(OUT / "gallery.png", optimize=True)


def main() -> int:
    t0 = time.monotonic()
    exe = shutil.which("evenhub-simulator")
    if exe is None:
        print("FAIL evenhub-simulator not found on PATH")
        return 1
    (OUT / "img").mkdir(parents=True, exist_ok=True)
    for old in (OUT / "img").glob("*.png"):
        old.unlink()
    previews = preview_names()
    frames = [(p, p, "") for p in previews] + [(k, p, q) for k, (p, q) in EXTRA.items()]
    keys = [k for k, _, _ in frames]
    bad: list[str] = []
    for lang in LANGS:
        bad += shoot(exe, lang, frames)
    write_html(keys)
    write_sheet(keys)
    for b in bad:
        print("FAIL", b)
    n = len(list((OUT / "img").glob("*.png")))
    size = (OUT / "gallery.png").stat().st_size / 1e6
    print(
        f"{n} frames, gallery.png {size:.1f} MB, {time.monotonic() - t0:.0f} s, "
        f"{'FAILED' if bad else 'ok'}"
    )
    return int(bool(bad))


if __name__ == "__main__":
    sys.exit(main())
