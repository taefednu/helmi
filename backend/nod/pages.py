"""Shared look of the local pages (/pair, /telegram): the glasses display, green on black.
No external fonts, images or scripts; the QR keeps its white field so phones can scan it."""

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
""".strip()


def page_head(title: str) -> str:
    """Document start up to and including the logo; the page appends its body and ``</html>``."""
    return (
        '<!doctype html>\n<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width">'
        f'<title>{title}</title><link rel="icon" href="{FAVICON}">'
        f"<style>{PAGE_CSS}</style></head><body><header>HELMI <span>●</span></header>\n"
    )
