"""README visuals: banner, framed glasses frames, agent avatars, hero GIF -> docs/readme/.

Offline, no simulator: the glasses frames are the EN mock previews that gallery.py already shot
(docs/screens/img/en-*.png). Run: tools/.venv/bin/python tools/readme_frames.py
"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
SHOTS = ROOT / "docs" / "screens"
SPRITES = ROOT / "assets" / "characters" / "out"
OUT = ROOT / "docs" / "readme"
GREEN = (0x3D, 0xFF, 0x8A)
MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"

E2E = "../../glasses/e2e/__screens__/after3/"  # e2e_replay.py in the simulator, replay mode
# README file -> source under docs/screens (EN only; names are seed fixtures: Sam, Alina, Dilshod)
GLASSES = {
    "create_prompt": "img/en-listening.png",
    "trial_run": "img/en-new_agent.png",
    "hire": "img/en-new_agent.png",
    "agent_saved": "img/en-remembered.png",
    "home": "img/en-home.png",
    "home_with_clients": E2E + "en_card_0.png",
    "inbox_card": E2E + "en_card_1_click.png",
    "errand_card": E2E + "en_item_needs_you_0.png",
    "done": "img/en-done.png",
    "digest": "img/en-agent_card.png",
    "thinking": "img/en-agent_thinking.png",
    "pitcher": "img/en-pitch_prompter.png",
    "paused": "img/en-catch_up.png",
    "try_replay": E2E + "en_hoff_0.png",
    "run_pair": "img/en-pairing.png",
}
# phone pages: no frame, cut to one 844 px screen (the long pages repeat the tab bar)
PHONE = {
    "question": "redesign-29-after-en-new1-question.png",
    "memory": "audit-29-phone-en-p6-memory.png",
    "run_telegram": "phone-in-plugin-1-telegram.png",
    "run_google": "phone-in-plugin-3-google.png",
    "run_onboarding": "audit-29-phone-en-onb5.png",
    "run_agent_page": "audit-29-phone-en-p3-agent-errands.png",
}
# sprites as named in glasses/src/ui/characters.ts; Promises has no hero yet: secretary (notebook)
AVATARS = ["postman", "negotiator", "seller", "owl", "secretary", "rookie"]
# hero GIF: home -> card -> tap: sending with 5 s undo -> done
GIF = [("home_with_clients", 1500), ("inbox_card", 2600), ("sending", 2200), ("done", 1700)]

# 5x7 pixel glyphs for the wordmark
GLYPHS = {
    "H": ["10001", "10001", "10001", "11111", "10001", "10001", "10001"],
    "E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
    "L": ["10000", "10000", "10000", "10000", "10000", "10000", "11111"],
    "M": ["10001", "11011", "10101", "10101", "10001", "10001", "10001"],
    "I": ["11111", "00100", "00100", "00100", "00100", "00100", "11111"],
}


def frame(im: Image.Image, pad: int = 24) -> Image.Image:
    """Black canvas, thin green border with a soft glow, `pad` px around the shot."""
    black = Image.new("RGBA", im.size, (0, 0, 0, 255))
    black.alpha_composite(im.convert("RGBA"))  # e2e shots are RGBA with an empty background
    im = black.convert("RGB")
    w, h = im.width + 2 * pad, im.height + 2 * pad
    line = Image.new("L", (w, h), 0)
    ImageDraw.Draw(line).rounded_rectangle((pad // 2, pad // 2, w - 1 - pad // 2,
                                            h - 1 - pad // 2), radius=10, outline=255, width=2)  # fmt: skip
    glow = line.filter(ImageFilter.GaussianBlur(6)).point(lambda v: min(255, v * 2))
    out = Image.new("RGB", (w, h), (0, 0, 0))
    out.paste(Image.new("RGB", (w, h), GREEN), mask=glow.point(lambda v: v * 45 // 100))
    out.paste(Image.new("RGB", (w, h), GREEN), mask=line)
    out.paste(im, (pad, pad))
    return out


def tint(path: Path) -> Image.Image:
    """Grey sprite (L, black = empty) -> green on black."""
    lum = Image.open(path).convert("L").point(lambda v: min(255, v * 3 // 2))  # mid greys read dim
    out = Image.new("RGB", lum.size, (0, 0, 0))
    out.paste(Image.new("RGB", lum.size, GREEN), mask=lum)
    return out


def banner() -> Image.Image:
    b = Image.new("RGB", (1280, 400), (0, 0, 0))
    d = ImageDraw.Draw(b)
    cell, x0, y0 = 16, 80, 92
    for i, ch in enumerate("HELMI"):
        for r, row in enumerate(GLYPHS[ch]):
            for c, bit in enumerate(row):
                if bit == "1":
                    x, y = x0 + (i * 6 + c) * cell, y0 + r * cell
                    d.rectangle((x, y, x + cell - 3, y + cell - 3), fill=GREEN)
    f = ImageFont.truetype(MONO, 24)
    d.text((x0, 238), "AI agents for Telegram.", font=f, fill=GREEN)
    d.text((x0, 272), "You approve on Even G2.", font=f, fill=(0x1F, 0x80, 0x45))
    # glasses: two rounded lenses, a bridge, temples
    gx, gy, lw, lh = 690, 70, 210, 92
    for x in (gx, gx + lw + 70):
        d.rounded_rectangle((x, gy, x + lw, gy + lh), radius=34, outline=GREEN, width=4)
    d.arc((gx + lw, gy + 6, gx + lw + 70, gy + 56), 200, 340, fill=GREEN, width=4)
    d.line((gx - 50, gy + 14, gx, gy + 14), fill=GREEN, width=4)
    d.line((gx + 2 * lw + 70, gy + 14, gx + 2 * lw + 120, gy + 14), fill=GREEN, width=4)
    d.text((gx + 26, gy + 30), "Send ▸", font=ImageFont.truetype(MONO, 22), fill=GREEN)
    for i, name in enumerate(["postman", "negotiator", "owl", "scout", "secretary"]):
        b.paste(tint(SPRITES / f"{name}.idle.bright.96.png"), (650 + i * 112, 220))
    return b


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    banner().save(OUT / "banner.png", optimize=True)
    for name, src in GLASSES.items():
        frame(Image.open(SHOTS / src)).save(OUT / f"{name}.png", optimize=True)
    for name, src in PHONE.items():
        im = Image.open(SHOTS / src).convert("RGB")
        im.crop((0, 0, im.width, min(im.height, 844))).save(OUT / f"{name}.png", optimize=True)
    for sprite in AVATARS:
        tint(SPRITES / f"{sprite}.idle.bright.64.png").save(OUT / f"avatar_{sprite}.png")
    shots = {**GLASSES, "sending": "img/en-sending.png"}
    gif = []
    for name, _ in GIF:
        canvas = Image.new("RGB", (720, 360), (0, 0, 0))
        canvas.paste(frame(Image.open(SHOTS / shots[name])), (48, 12))
        gif.append(canvas.quantize(64, dither=Image.Dither.NONE))
    gif[0].save(OUT / "hero.gif", save_all=True, append_images=gif[1:],
                duration=[ms for _, ms in GIF], loop=0, optimize=True)  # fmt: skip


if __name__ == "__main__":
    main()
