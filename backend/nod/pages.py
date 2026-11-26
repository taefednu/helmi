"""Shared look of the local pages (/pair, /telegram): the glasses display, green on black.
No external fonts, images or scripts; the QR keeps its white field so phones can scan it."""

import re

FAVICON = (
    "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 16'%3E"
    "%3Crect width='16' height='16' fill='%23000'/%3E"
    "%3Ccircle cx='8' cy='8' r='4' fill='%230f0'/%3E"
    "%3C/svg%3E"
)

PAGE_CSS = """
body{background:#000;color:#0f0;font:1.1rem/1.5 ui-monospace,Menlo,Consolas,monospace;
max-width:26rem;margin:3rem auto;padding:0 1rem}
header{font-size:1.6rem;font-weight:bold;letter-spacing:.2em;margin-bottom:2rem}
ol{padding-left:1.4rem}li{margin-bottom:.4rem}
.big{font-size:2rem;font-weight:bold;margin:2rem 0}
.dim{color:#090}
a{color:#0f0}
input{background:#000;color:#0f0;border:1px solid #0f0;font:inherit;font-size:1.4rem;
padding:.3rem .5rem;width:100%;box-sizing:border-box;margin:.4rem 0}
button{background:#000;color:#0f0;border:1px solid #0f0;font:inherit;padding:.4rem 1.2rem;
margin-top:.4rem;cursor:pointer}
button:hover{background:#0f0;color:#000}
#qr svg{display:block;width:300px;height:300px;margin:1rem 0;background:#fff}
[hidden]{display:none}
.drop{border:2px dashed #333;border-radius:12px;padding:1rem;margin:.6rem 0;text-align:center}
.drop.over{border-color:#2bc952}
.grow{flex:1;color:#eee}.glyph{color:#2bc952}.pre{white-space:pre-wrap;overflow-wrap:anywhere}
textarea,input[type=text],select{background:#1c1c1c;color:#eee;border:1px solid #333;
border-radius:12px;padding:.7rem 1rem;font:inherit;width:100%;box-sizing:border-box;margin:.4rem 0}
.bubble{border-radius:16px;padding:.7rem 1rem;margin:.5rem 0;max-width:85%;overflow-wrap:anywhere}
.bot{background:#1c1c1c}.me{background:#14391f;margin-left:auto}
button.ghost{background:#1c1c1c;color:#2bc952;border:1px solid #333}
button.small{width:auto;padding:.3rem .8rem}
button.danger{background:#c0392b;color:#fff}
button:disabled{opacity:.5}
.segs{display:flex;gap:.4rem}.segs .seg{flex:1;min-width:0;margin:0;background:#1c1c1c;color:#eee}
.segs .seg.on{background:#2bc952;color:#000}
.preview{background:#000;border:1px solid #2bc952;border-radius:8px;color:#2bc952;
aspect-ratio:2/1;padding:.8rem;margin:.6rem 0;font-family:monospace}
ul.plain{list-style:none;padding:0;margin:0}
.toast{position:fixed;left:1rem;right:1rem;bottom:1rem;background:#2bc952;color:#000;
border-radius:12px;padding:.8rem 1rem;text-align:center;font-weight:600}
""".strip()


def fill(template: str, text: dict[str, str]) -> str:
    """Replaces ``{@key}`` markers with the page texts of one language (the page code itself
    has braces, so ``str.format`` is not an option)."""
    return re.sub(r"\{@(\w+)\}", lambda m: text[m[1]], template)


def page_head(title: str, lang: str) -> str:
    """Document start up to and including the logo; the page appends its body and ``</html>``."""
    return (
        f'<!doctype html>\n<html lang="{lang}"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width">'
        f'<title>{title}</title><link rel="icon" href="{FAVICON}">'
        f"<style>{PAGE_CSS}</style></head><body><header>HELMI <span>●</span></header>\n"
    )


PHONE_CSS = """
body{background:#000;color:#eee;font:16px/1.5 system-ui,-apple-system,Segoe UI,sans-serif;
max-width:30rem;margin:0 auto;padding:1rem}
h1{font-size:1.5rem;margin:.5rem 0 1rem}h2{font-size:1rem;color:#999;margin:1.5rem 0 .5rem}
a{color:#2bc952;text-decoration:none}
.card{background:#1c1c1c;border-radius:12px;padding:.9rem 1rem;margin:.6rem 0;display:block;
color:#eee}
.row{display:flex;justify-content:space-between;align-items:center;gap:1rem}
.dim{color:#888}.grey{color:#777}.ok{color:#2bc952}
button{background:#2bc952;color:#000;border:0;border-radius:12px;padding:.7rem 1.2rem;
font:inherit;font-weight:600;width:100%;margin:.4rem 0}
input[type=search],input[type=password]{background:#1c1c1c;color:#eee;border:1px solid #333;
border-radius:12px;padding:.7rem 1rem;font:inherit;width:100%;box-sizing:border-box;margin:.4rem 0}
input[type=checkbox]{width:1.4rem;height:1.4rem;accent-color:#2bc952}
input[type=checkbox]:not(:checked){appearance:none;border:2px solid #555;border-radius:6px;
background:#1c1c1c}
nav{display:flex;flex-wrap:wrap;gap:.4rem 1rem;margin-top:2rem}
summary{cursor:pointer;list-style:none}
#qr svg{display:block;width:260px;height:260px;margin:1rem 0;background:#fff}
[hidden]{display:none}
.drop{border:2px dashed #333;border-radius:12px;padding:1rem;margin:.6rem 0;text-align:center}
.drop.over{border-color:#2bc952}
.grow{flex:1;color:#eee}.glyph{color:#2bc952}.pre{white-space:pre-wrap;overflow-wrap:anywhere}
textarea,input[type=text],select{background:#1c1c1c;color:#eee;border:1px solid #333;
border-radius:12px;padding:.7rem 1rem;font:inherit;width:100%;box-sizing:border-box;margin:.4rem 0}
.bubble{border-radius:16px;padding:.7rem 1rem;margin:.5rem 0;max-width:85%;overflow-wrap:anywhere}
.bot{background:#1c1c1c}.me{background:#14391f;margin-left:auto}
button.ghost{background:#1c1c1c;color:#2bc952;border:1px solid #333}
button.small{width:auto;padding:.3rem .8rem}
button.danger{background:#c0392b;color:#fff}
button:disabled{opacity:.5}
.segs{display:flex;gap:.4rem}.segs .seg{flex:1;min-width:0;margin:0;background:#1c1c1c;color:#eee}
.segs .seg.on{background:#2bc952;color:#000}
.preview{background:#000;border:1px solid #2bc952;border-radius:8px;color:#2bc952;
aspect-ratio:2/1;padding:.8rem;margin:.6rem 0;font-family:monospace}
ul.plain{list-style:none;padding:0;margin:0}
.toast{position:fixed;left:1rem;right:1rem;bottom:1rem;background:#2bc952;color:#000;
border-radius:12px;padding:.8rem 1rem;text-align:center;font-weight:600}
""".strip()


def phone_head(title: str, lang: str) -> str:
    """Start of a phone page (dark, accent green); the page appends its body and ``</html>``."""
    return (
        f'<!doctype html>\n<html lang="{lang}"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>{title}</title><link rel="icon" href="{FAVICON}">'
        f"<style>{PHONE_CSS}</style></head><body>\n"
    )
