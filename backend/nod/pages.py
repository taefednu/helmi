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
.drop.over{border-color:#3DDC6A}
.grow{flex:1;color:#eee}.glyph{color:#3DDC6A}.pre{white-space:pre-wrap;overflow-wrap:anywhere}
textarea,input[type=text],select{background:#1c1c1c;color:#eee;border:1px solid #333;
border-radius:12px;padding:.7rem 1rem;font:inherit;width:100%;box-sizing:border-box;margin:.4rem 0}
.bubble{border-radius:16px;padding:.7rem 1rem;margin:.5rem 0;max-width:85%;overflow-wrap:anywhere}
.bot{background:#1c1c1c}.me{background:#14391f;margin-left:auto}
button.ghost{background:#1c1c1c;color:#3DDC6A;border:1px solid #333}
button.small{width:auto;padding:.3rem .8rem}
button.danger{background:#c0392b;color:#fff}
button:disabled{opacity:.5}
.segs{display:flex;gap:.4rem}.segs .seg{flex:1;min-width:0;margin:0;background:#1c1c1c;color:#eee}
.segs .seg.on{background:#3DDC6A;color:#000}
.preview{background:#000;border:1px solid #3DDC6A;border-radius:8px;color:#3DDC6A;
aspect-ratio:2/1;padding:.8rem;margin:.6rem 0;font-family:monospace}
ul.plain{list-style:none;padding:0;margin:0}
.toast{position:fixed;left:1rem;right:1rem;bottom:1rem;background:#3DDC6A;color:#000;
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
body{background:#0B0D0C;color:#EDEFEE;font:16px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,
sans-serif;max-width:390px;margin:0 auto;padding:20px 20px 24px}
h1{font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;font-weight:800;
font-size:24px;margin:.5rem 0 1rem}
h2{font-size:12px;color:#9AA39E;letter-spacing:.05em;text-transform:uppercase;font-weight:500;
margin:1.5rem 0 .5rem}
a{color:#3DDC6A;text-decoration:none}
.card{background:#151917;border-radius:14px;padding:.9rem 1rem;margin:.6rem 0;display:block;
color:#EDEFEE}
.row{display:flex;justify-content:space-between;align-items:center;gap:1rem}
.nw{white-space:nowrap}.tree .row{padding:.3rem 0}
.dim{color:#9AA39E}.grey{color:#8B948F}.ok{color:#3DDC6A}
button{background:#3DDC6A;color:#06120A;border:0;border-radius:12px;padding:.7rem 1.2rem;
font:inherit;font-weight:700;width:100%;margin:.4rem 0}
input:not([type=checkbox]):not([type=file]),textarea,select{background:#151917;color:#EDEFEE;
border:1px solid #262B28;border-radius:12px;padding:.7rem 1rem;font:inherit;width:100%;
box-sizing:border-box;margin:.4rem 0;min-height:44px}
input[type=checkbox]{width:1.4rem;height:1.4rem;accent-color:#3DDC6A}
input[type=checkbox]:not(:checked){appearance:none;border:2px solid #3A403C;border-radius:6px;
background:#151917}
summary{cursor:pointer;list-style:none}
#qr svg{display:block;width:260px;height:260px;margin:1rem 0;background:#fff}
[hidden]{display:none!important}
.drop{border:2px dashed #262B28;border-radius:12px;padding:1rem;margin:.6rem 0;text-align:center}
.drop.over{border-color:#3DDC6A}
.grow{flex:1;color:#EDEFEE}.glyph{color:#3DDC6A}.pre{white-space:pre-wrap;overflow-wrap:anywhere}
.bubble{border-radius:16px;padding:.7rem 1rem;margin:.5rem 0;max-width:85%;overflow-wrap:anywhere}
.bot{background:#151917}.me{background:#0F2A18;margin-left:auto}
button.ghost{background:#151917;color:#3DDC6A;border:1px solid #262B28}
button.small{width:auto;padding:.3rem .8rem}
button.danger{background:#E5484D;color:#fff}
button:disabled{opacity:.5}
.segs{display:flex;gap:.4rem}
.segs .seg{flex:1;min-width:0;margin:0;padding:.7rem 0;font-size:11.5px;
background:#151917;color:#EDEFEE}
.segs .seg.on{background:#3DDC6A;color:#06120A}
.preview{background:#000;border:1px solid #1F5A33;border-radius:12px;color:#3DDC6A;
aspect-ratio:2/1;padding:12px 14px;margin:.6rem 0;font-family:ui-monospace,Menlo,Consolas,monospace;
font-size:13px;line-height:1.5}
ul.plain{list-style:none;padding:0;margin:0}
.toast{position:fixed;left:1rem;right:1rem;bottom:1rem;background:#3DDC6A;color:#06120A;
border-radius:12px;padding:.8rem 1rem;text-align:center;font-weight:600}
.ch{image-rendering:pixelated;flex-shrink:0;display:block}
.today{background:linear-gradient(180deg,#0F2A18,#0D1F14);border:1px solid #1F5A33;
border-radius:18px;padding:16px 18px;margin:14px 0}
.today b{font-weight:800;font-size:28px;color:#3DDC6A;margin-right:8px}
.today small{color:#A8C9B2;font-size:12px}
.tile{display:flex;gap:12px;align-items:center;padding:10px 14px}
#rl{display:flex;flex-wrap:wrap;gap:2px 14px}#rl .rl-h{flex-basis:100%}
#rl label{display:flex;align-items:center;gap:6px;white-space:nowrap;min-height:44px}
.tile.off{opacity:.7}.tile.off .ch{filter:grayscale(1)}
.hero{display:flex;gap:14px;align-items:center;margin:12px 0}
.hero h1{margin:0}.hero small{display:block;color:#9AA39E;font-size:13px;margin-top:2px}
.top{display:flex;justify-content:space-between;align-items:center}
.top a{font-size:15px}
.top a.share{background:#151917;border-radius:10px;padding:7px 11px;font-size:14px}
.back{display:inline-block;font-size:15px;margin:0 0 .5rem}
nav{position:fixed;left:50%;transform:translateX(-50%);bottom:0;width:100%;max-width:390px;
box-sizing:border-box;display:grid;grid-template-columns:repeat(4,minmax(0,1fr));background:#151917;
border-top:1px solid #262B28;padding:0 4px env(safe-area-inset-bottom);z-index:5}
nav a{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:3px;
min-height:56px;font-size:11.5px;color:#8B948F}
nav a svg{width:22px;height:22px;fill:none;stroke:currentColor;stroke-width:1.8;
stroke-linecap:round;stroke-linejoin:round}
nav a.on{color:#3DDC6A}
body:has(nav){padding-bottom:calc(76px + env(safe-area-inset-bottom))}
input.code{background:#0B0D0C;font-family:ui-monospace,Menlo,Consolas,monospace;font-size:24px;
letter-spacing:.3em;text-align:center}
.wz-bar{display:flex;gap:6px;margin-top:8px}.wz-bar i{flex:1;height:4px;border-radius:2px;
background:#262B28}.wz-bar i.on{background:#3DDC6A}
.wz-step{margin:18px 0 0;font-size:13px;color:#3DDC6A;font-weight:600;letter-spacing:.06em}
.wz h1{font-size:26px;line-height:1.2;margin:8px 0 0}
.wz-cap{margin:16px 0 6px;font-size:13px;color:#9AA39E}
.wz-opts{display:flex;flex-direction:column;gap:10px;margin-top:22px}
button.wz-opt{background:#151917;color:#EDEFEE;border:1.5px solid #262B28;text-align:left;
font-weight:500;font-size:15px;padding:14px 16px;margin:0}
button.wz-skip{background:none;color:#9AA39E;font-weight:500;font-size:14px;margin:10px 0 0}
button.wz-main{font-size:16px;padding:16px;margin-top:20px;border-radius:14px}
.wz-dock{position:sticky;bottom:calc(56px + env(safe-area-inset-bottom));background:#0B0D0C;
padding:6px 0 8px;z-index:4}.wz-dock button.wz-main{margin-top:0}
.wz-e{color:#E5484D;font-size:14px;margin:6px 0 0}
.wz-k{display:flex;justify-content:space-between;align-items:baseline;font-size:12px;
color:#9AA39E;letter-spacing:.05em;text-transform:uppercase}
.wz-k a{text-transform:none;letter-spacing:0;font-size:13px}
.wz-v{margin-top:4px;font-size:15px}
.wz-card{background:#151917;border-radius:14px;padding:12px 14px;margin:8px 0}
.wz-card.trial{border:1px solid #1F5A33;background:#0F1A13}
.wz-card p{margin:6px 0 0}
.wz-rows{padding:0}.wz-row{padding:12px 14px}.wz-row+.wz-row{border-top:1px solid #262B28}
.tag{background:#262B28;color:#9AA39E;border-radius:6px;padding:1px 6px;font-size:12px;
  font-weight:500;letter-spacing:0;text-transform:none}
.hm-top{display:flex;justify-content:space-between;align-items:center;margin:4px 0 0}
.hm-top b{font-weight:800;font-size:22px;letter-spacing:-.01em}
.hm-pill{background:#151917;border-radius:10px;padding:5px 9px;font-size:12px;color:#9AA39E;
margin-left:6px;display:inline-block}
.hm-dot{display:inline-block;width:8px;height:8px;border-radius:50%;background:#3DDC6A;
margin-left:8px}
.hm-new{display:block;text-align:center;border:1.5px dashed #2E5A3C;border-radius:14px;
padding:13px;font-weight:600;font-size:15px;margin:12px 0}
.tile{padding:8px 14px 8px 8px}.tile .ch{border-radius:12px}
input.pause,input[data-sec],input#pz{appearance:none;width:44px;height:26px;border-radius:13px;
background:#333836;border:0;position:relative;flex-shrink:0;margin:0}
input.pause:not(:checked),input[data-sec]:not(:checked),input#pz:not(:checked){border:0;
border-radius:13px;background:#333836}
input.pause::after,input[data-sec]::after,input#pz::after{content:"";position:absolute;top:3px;
left:3px;width:20px;height:20px;border-radius:50%;background:#fff;transition:left .15s}
input.pause:checked,input[data-sec]:checked,input#pz:checked{background:#3DDC6A}
input.pause:checked::after,input[data-sec]:checked::after,input#pz:checked::after{left:21px}
input[data-sec]:disabled{opacity:.4}
.hero .hm-dot{margin:0 6px 1px 0}.hm-dot.off{background:#8B948F;box-shadow:none}
.hero button#other{margin:8px 0 0}
.tile .tg{justify-content:flex-start;gap:14px;min-width:0}.tile .tg>span{min-width:0}
.tl{display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-size:13px}
.chip{background:#262B28;color:#9AA39E;border-radius:8px;padding:4px 8px;font-size:12px;
  font-weight:500;white-space:nowrap;flex-shrink:0}
.pv+.pv{margin-top:12px}.pv b{font-size:15px}
.pv p{margin:4px 0 0;font-size:14px;line-height:1.45;color:#9AA39E}
a.ag-r{color:#EDEFEE}button.out{background:none;color:#E5484D;border:1px solid #E5484D}
.tap{display:inline-block;padding:12px 8px;margin:-12px -8px}
.ag-g{display:flex;flex-direction:column;gap:1px;background:#0B0D0C;border-radius:14px;
overflow:hidden;margin:.6rem 0}
.ag-r{display:flex;justify-content:space-between;align-items:center;gap:1rem;background:#151917;
padding:11px 14px;font-size:14px;min-height:48px;box-sizing:border-box;margin:0}
.ag-f{background:#151917}.ag-f summary{display:flex;justify-content:space-between;
align-items:center;padding:12px 14px;font-size:14px;min-height:44px;box-sizing:border-box}
.ag-f summary::-webkit-details-marker{display:none}
.ag-chev{font-style:normal;margin-left:6px;display:inline-block;transition:transform .15s}
.ag-f[open] .ag-chev{transform:rotate(90deg)}
.ag-fb{padding:0 14px 8px}
.ag-it{display:flex;justify-content:space-between;align-items:center;gap:12px;padding:8px 0;
border-top:1px solid #262B28;font-size:14px;overflow-wrap:anywhere}
.ag-it button{white-space:nowrap}.preview{box-sizing:border-box}
.ag-add{display:flex;gap:8px;align-items:center}.ag-add button{width:auto;flex-shrink:0}
.ag-clamp{display:-webkit-box;-webkit-line-clamp:4;-webkit-box-orient:vertical;overflow:hidden}
#ibox p{margin:0;font-size:14px;line-height:1.5}
.ag-acts{display:flex;gap:18px;margin-top:8px}
button.lnk{background:none;color:#3DDC6A;width:auto;padding:0;margin:0;border-radius:0;
font-size:14px;font-weight:600;min-height:32px}
button.lnk.dim{color:#9AA39E;font-weight:500}
.ag-note{font-size:12px;margin:0 0 .4rem}
button.ag-del{background:none;color:#E5484D;border:1px solid #4A2326;margin-top:1.4rem}
.wz-look{display:flex;gap:12px;align-items:center}.wz-look .ch{border-radius:10px}
.back{padding:10px 16px 10px 0;margin:-10px 0 .25rem}
.top a.share{display:inline-flex;align-items:center;min-height:44px;box-sizing:border-box}
button.lnk{min-height:44px}.segs .seg{font-size:13px}
#files:not(:has(*)),#keys:not(:has(*)),#list:not(:has(*)),#read:not(:has(*)),#off:not(:has(*)){
color:#9AA39E;font-size:14px;padding:4px 0}
:root{--s1:#131715;--s2:#1A1F1C;--ln:rgba(237,239,238,.07);--ln2:rgba(237,239,238,.12);
--tx2:#9AA39E;--acc:#3DDC6A;--acc-bg:rgba(61,220,106,.09);--acc-ln:rgba(61,220,106,.3);
--hl:inset 0 1px 0 rgba(255,255,255,.035);--ease:cubic-bezier(.23,1,.32,1)}
body{-webkit-font-smoothing:antialiased;letter-spacing:-.006em;padding-top:24px}
h1{font-size:28px;line-height:1.12;letter-spacing:-.028em;text-wrap:balance}
h2{display:flex;align-items:center;gap:10px;font-size:11px;font-weight:650;letter-spacing:.13em;
color:#7F8883;margin:30px 0 10px}
h2::after{content:"";flex:1;height:1px;background:var(--ln)}
.card,.wz-card,.ag-g,.tile{background:var(--s1);border-radius:18px;box-shadow:var(--hl),
0 0 0 1px var(--ln)}
.ag-g{background:var(--ln);gap:1px}.ag-r,.ag-f{background:var(--s1)}
.wz-card.trial{background:#0E1A12;box-shadow:var(--hl),0 0 0 1px var(--acc-ln)}
.today{background:#0E1A12;border:0;box-shadow:var(--hl),0 0 0 1px var(--acc-ln);border-radius:20px;
padding:18px 20px}
.today b{font-size:44px;line-height:1;letter-spacing:-.04em;font-variant-numeric:tabular-nums;
margin-right:10px}
.today small{font-size:13px}
.today>small:first-child{font-size:11px;font-weight:650;letter-spacing:.13em;text-transform:uppercase;
color:#7FB792}
.today a{display:block;margin-top:14px;padding-top:12px;border-top:1px solid var(--acc-ln);
font-weight:600;font-size:15px}
.segs{background:var(--s1);box-shadow:0 0 0 1px var(--ln);border-radius:14px;padding:4px;gap:4px}
.segs .seg{background:none;color:var(--tx2);border-radius:10px;box-shadow:none;min-height:40px;
font-weight:500;padding:0 4px;transition:background-color .2s var(--ease),color .2s var(--ease)}
.segs .seg.on{background:#3DDC6A;color:#06120A;font-weight:650}
.hero .ch{border-radius:22px;box-shadow:0 0 0 1px var(--ln)}
.hero h1{font-size:32px;letter-spacing:-.035em}
.top a.share{background:var(--s1);box-shadow:0 0 0 1px var(--ln);border-radius:999px;
padding:7px 14px;font-weight:600}
.preview{background:#050706;border:0;box-shadow:inset 0 0 0 1px var(--acc-ln),
inset 0 12px 24px rgba(61,220,106,.04);border-radius:16px;padding:14px 16px}
.hm-top b{font-size:26px;letter-spacing:-.035em}
.hm-pill,.chip,.tag{background:var(--s1);box-shadow:0 0 0 1px var(--ln);border-radius:999px;
padding:5px 10px}
.tile{gap:14px;padding:8px 16px 8px 8px}.tile b{font-size:17px;letter-spacing:-.015em}
.tile .ch{box-shadow:0 0 0 1px var(--ln)}
.hm-new{border:0;background:var(--acc-bg);box-shadow:0 0 0 1px var(--acc-ln);border-radius:18px;
padding:15px;letter-spacing:-.01em}
nav{background:#0F1210;border-top:1px solid var(--ln)}
nav a{font-size:11px;gap:4px;letter-spacing:0}
nav a svg{padding:4px 18px;border-radius:999px;transition:background-color .2s var(--ease)}
nav a.on{font-weight:650}nav a.on svg{background:var(--acc-bg)}
button{border-radius:14px;letter-spacing:-.005em}
button:not([class]),button.wz-main{box-shadow:inset 0 1px 0 rgba(255,255,255,.28),
inset 0 -1px 0 rgba(0,0,0,.12)}
button.ghost{background:var(--s1);border:0;box-shadow:0 0 0 1px var(--ln2)}
button.wz-main{padding:17px}
button.wz-opt{display:flex;justify-content:space-between;align-items:center;gap:12px;
border-radius:16px;border:0;background:var(--s1);box-shadow:var(--hl),0 0 0 1px var(--ln2);
padding:16px 18px;transition:transform .16s var(--ease),box-shadow .2s,background-color .2s}
button.wz-opt::after{content:"\\203A";color:var(--tx2);font-size:20px;line-height:1}
button.wz-opt:active{background:var(--acc-bg);box-shadow:0 0 0 1px var(--acc-ln)}
.wz-bar i,.o-bar i{height:3px}
.wz-step{font-size:11px;letter-spacing:.14em;text-transform:uppercase}
.wz h1{font-size:28px;letter-spacing:-.028em}
.wz-k{font-size:11px;letter-spacing:.12em;font-weight:600}
.wz-dock{background:#0B0D0C;box-shadow:0 -1px 0 var(--ln);padding-top:10px}
input:not([type=checkbox]):not([type=file]),textarea,select{background:var(--s1);border:0;
box-shadow:0 0 0 1px var(--ln2);border-radius:14px;transition:box-shadow .2s,background-color .2s}
input:not([type=checkbox]):not([type=file]):focus,textarea:focus,select:focus{outline:0;
background:var(--s2);box-shadow:0 0 0 1.5px var(--acc)}
input.pause::after,input[data-sec]::after,input#pz::after{transition:transform .22s var(--ease);
box-shadow:0 1px 2px rgba(0,0,0,.3)}
input.pause:checked::after,input[data-sec]:checked::after,input#pz:checked::after{left:3px;
transform:translateX(18px)}
.back{font-weight:500}
.card .ok.nw{display:inline-flex;align-items:center;gap:6px;background:var(--acc-bg);
box-shadow:0 0 0 1px var(--acc-ln);border-radius:999px;padding:4px 10px 4px 8px;font-size:13px;
font-weight:600}
.card.grey summary>span:last-child,.card.grey>span:last-child{font-size:12px;font-weight:600;
letter-spacing:.04em;background:var(--s2);border-radius:999px;padding:4px 10px;color:var(--tx2)}
.card.grey{background:transparent;box-shadow:0 0 0 1px var(--ln)}
@keyframes rise{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:none}}
.tile,.card,.ag-g,.wz-card,.today,.hm-new{animation:rise .32s var(--ease) backwards}
.tile:nth-child(2){animation-delay:40ms}.tile:nth-child(3){animation-delay:80ms}
.tile:nth-child(n+4){animation-delay:120ms}
:focus-visible{outline:2px solid #3DDC6A;outline-offset:2px}
button,a.card,.tile{transition:transform .16s var(--ease)}
button:active:not(:disabled),a.card:active,.tile:active{transform:scale(.98)}
@media (prefers-reduced-motion:reduce){*{transition:none!important;animation:none!important}
button:active,a.card:active,.tile:active{transform:none!important}}
""".strip()


def phone_head(title: str, lang: str) -> str:
    """Start of a phone page (dark, accent green); the page appends its body and ``</html>``."""
    return (
        f'<!doctype html>\n<html lang="{lang}"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>{title}</title><link rel="icon" href="{FAVICON}">'
        f"<style>{PHONE_CSS}</style></head><body>\n"
    )
