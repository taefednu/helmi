# ruff: noqa: RUF001  # the back arrow in the onboarding shell
"""HTML of the phone pages (phone-ux-v2 P1, P4, P5, P7 and the exclusions list). Pure functions:
the router in phone.py reads the state and passes it in. Server-rendered, a little plain JS."""

import json
from html import escape
from typing import Any
from urllib.parse import quote

from nod.pages import phone_head
from nod.phone_text import TEXT
from nod.settings import get_settings

# Shared head of every /m page script. In the Even plugin ``window.helmi`` navigates (the page is a
# srcdoc iframe); in a browser it is plain ``location``.
BASE_JS = """
const $ = (id) => document.getElementById(id);
const go = (u, swap) => window.helmi ? window.helmi.go(u)
  : swap ? location.replace(u) : location.assign(u);
const reload = () => window.helmi ? window.helmi.reload() : location.reload();
// The plugin signs in by number or QR; the tg:// redirect cannot be followed inside the iframe.
if (window.helmi)
  document.querySelectorAll('a[href$="/telegram/open"]').forEach((a) => a.remove());
"""

GOOGLE_POLL_MS = 3000  # how often a plugin page asks whether Google got connected
# Inside the plugin Google opens in the browser; the page then picks the connection up by itself.
_GOOGLE_WATCH = """<script>
if (window.helmi) {
  const note = document.querySelector("[data-inapp]");
  note.hidden = false;
  const t = setInterval(async () => {
    try {
      const s = await (await fetch("/m/api/status")).json();
      if (s.google) { clearInterval(t); window.helmi.reload(); }
    } catch (e) { /* no network: the next tick */ }
  }, %d);
}
</script>"""


def google_note(lang: str) -> str:
    """The line before «Connect Google»; shown (and the status polled) only in the plugin."""
    note = TEXT[lang]["g_inapp"]
    return f'<p class="dim" data-inapp hidden>{note}</p>' + _GOOGLE_WATCH % GOOGLE_POLL_MS


def _js(v: object) -> str:
    """A JS literal that cannot close the <script> tag, whatever the data holds."""
    return json.dumps(v).replace("<", "\\u003c")


_ICONS = {
    "/m": '<path d="M3 11l9-7 9 7v9a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z"/>',
    "/m/privacy": '<path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"/>',
    "/m/memory": '<path d="M5 4h11a3 3 0 0 1 3 3v13H8a3 3 0 0 1-3-3z"/><path d="M9 9h6M9 13h6"/>',
    "/m/connections": '<path d="M9 7V3m6 4V3M7 7h10v5a5 5 0 0 1-10 0z"/><path d="M12 17v4"/>',
}


def nav_html(lang: str, here: str = "") -> str:
    """The fixed tab bar of Home.dc: Agents, Privacy, Memory, Connections; ``here`` is lit."""
    x = TEXT[lang]
    items = "".join(
        f'<a href="{href}"{" class=on" if href == here else ""}>'
        f'<svg viewBox="0 0 24 24" aria-hidden="true">{_ICONS[href]}</svg>{x[k]}</a>'
        for k, href in (("nav_agents", "/m"), ("nav_privacy", "/m/privacy"),
                        ("nav_memory", "/m/memory"), ("nav_connections", "/m/connections"))
    )  # fmt: skip
    return f'<nav aria-label="{x["nav_label"]}">{items}</nav>'


def back_link(lang: str, href: str = "/m", key: str = "back") -> str:
    """ "Back" with an arrow; ``key`` "home_link" says «To the home page» (error pages)."""
    return f'<a class="back" href="{href}">‹ {TEXT[lang][key]}</a>'


def _doc(
    lang: str, title: str, body: str, script: str = "", consts: dict[str, Any] | None = None,
    head: str | None = None, back: str | None = "/m", here: str = "",
) -> str:  # fmt: skip
    js = "".join(f"const {k} = {_js(v)};\n" for k, v in (consts or {}).items())
    top = back_link(lang, back) if back else ""
    return (
        phone_head(f"Helmi: {title}", lang)
        + f"{top}{head if head is not None else f'<h1>{title}</h1>'}{body}{nav_html(lang, here)}"
        + (f"<script>\n{BASE_JS}{js}{script}</script>" if script else "")
        + "</body></html>\n"
    )


def _dot(on: bool) -> str:
    return "●" if on else "○"


def _soon(lang: str, label: str, info: bool = True) -> str:
    """A greyed item: not a link, not a button. Tap opens a short explanation (F15-1)."""
    x = TEXT[lang]
    return (
        f'<details class="card grey"><summary class="row"><span>{label}</span>'
        f'<span>{x["soon"]}</span></summary><p class="dim">{x["soon_info"]}</p></details>'
        if info
        else f'<span class="card grey row"><span>{label}</span><span>{x["soon"]}</span></span>'
    )


ICONS = {  # plain glyphs, no emoji; the keys are the ones the glasses use
    "inbox": "▤", "errands": "✓", "clients": "◉", "pitcher": "▲", "digest": "≡",
    "post": "✎", "calendar": "▦", "star": "★",
}  # fmt: skip


def glyph(icon_key: str) -> str:
    return ICONS.get(icon_key, "●")


_BY_ICON = {"clients": "seller", "digest": "owl", "calendar": "secretary"}
_HEROES = ("postman", "negotiator", "seller", "scout", "secretary", "archivist", "owl", "rookie")


def character_of(
    agent_id: str, icon_key: str, persona: dict[str, Any] | None = None, tile: str | None = None
) -> str:
    """Same map as glasses/src/ui/characters.ts ``characterOf``; a stored hero wins. A built
    avatar (F31b) has no PNG route yet: it shows the Rookie."""
    hero = tile or (persona or {}).get("avatar", {}).get("key")
    if hero in _HEROES:
        return str(hero)
    if agent_id == "inbox":
        return "postman"
    if agent_id == "errands":
        return "negotiator"
    return _BY_ICON.get(icon_key, "rookie")


def char_img(key: str, alt: str = "", size: int = 96) -> str:
    """The PNG of /m/characters/{key}.png, shown as is (characters.md: pixelated)."""
    return (
        f'<img class="ch" src="/m/characters/{key}.png?size={size}" '
        f'width="{size}" height="{size}" alt="{alt}">'
    )


_PAUSE_JS = """
document.querySelectorAll(".pause").forEach((b) => { b.onchange = async () => {
  const r = await fetch("/m/api/agents/" + encodeURIComponent(b.dataset.id), {method: "PATCH",
    headers: {"Content-Type": "application/json"}, body: JSON.stringify({paused: !b.checked})});
  if (!r.ok) b.checked = !b.checked;
}; });
"""


_LANG_JS = """
document.querySelectorAll("[data-lang]").forEach((b) => { b.onclick = async () => {
  const r = await fetch("/m/api/lang", {method: "PUT",
    headers: {"Content-Type": "application/json"}, body: JSON.stringify({lang: b.dataset.lang})});
  if (r.ok) reload();
}; });
const rl = document.getElementById("rl");
if (rl) fetch("/m/api/reader_langs").then((r) => r.json()).then((d) => {
  const h = document.createElement("span");
  h.className = "rl-h"; h.textContent = rl.dataset.label + ":"; rl.append(h);
  d.all.forEach((c) => {
    const l = document.createElement("label"), b = document.createElement("input");
    b.type = "checkbox"; b.checked = d.langs.includes(c); l.append(b, " " + d.names[c] + " ");
    b.onchange = async () => {
      const on = [...rl.querySelectorAll("input")].map((x, i) => x.checked ? d.all[i] : null)
        .filter((x) => x);
      await fetch("/m/api/reader_langs", {method: "PUT",
        headers: {"Content-Type": "application/json"}, body: JSON.stringify({langs: on})});
    };
    rl.append(l);
  });
});
"""


def _lang_row(lang: str) -> str:
    """F21-1: the language switch at the bottom of P1, one folded line; each name is in its own
    tongue. Inside: the two languages and the languages the user reads without translation."""
    names = (("ru", "Русский"), ("en", "English"))
    pick = " · ".join(
        f"<b>{n}</b>" if code == lang else f'<a class="tap" href="#" data-lang="{code}">{n}</a>'
        for code, n in names
    )
    return (
        f'<div class="ag-g"><details class="ag-f"><summary><span>{TEXT[lang]["lang_label"]}</span>'
        f'<span class="dim">{dict(names)[lang]}<i class="ag-chev">›</i></span></summary>'
        f'<div class="ag-fb"><p>{pick}</p>'
        f'<p class="dim" id="rl" data-label="{TEXT[lang]["reader_langs_label"]}"></p></div>'
        "</details></div>"
    )


def _tile_line(x: dict[str, str], t: dict[str, Any]) -> str:
    """The grey line of a tile: «paused», what waits for the user, else what the agent does."""
    if t.get("paused"):
        return x["paused"]
    return escape(str(t["line"])) if int(t.get("needs_you", 0)) else x["tile_idle"]


def main_page(
    lang: str, tg: bool, google: bool, facts: int = 0, tiles: list[dict[str, Any]] | None = None
) -> str:
    """P1. ``tiles`` is GET /m/api/agents (AgentTile[]); each row has its own pause switch."""
    x = TEXT[lang]
    pill = '<a class="hm-pill" href="/m/connections"><span class="{c}">{d}</span> {n}</a>'
    top = (  # the wordmark and the two connection pills of Home.dc
        '<div class="hm-top"><b>Helmi</b><span>'
        + pill.format(c="ok" if tg else "grey", d=_dot(tg), n=x["tg"])
        + pill.format(c="ok" if google else "grey", d=_dot(google), n=x["google"])
        + "</span></div>"
    )
    if not tg:  # first run: three steps instead of the list
        steps = (
            f'<a class="card" href="/m/telegram">{x["step1"]}</a>'
            + google_note(lang)
            + f'<a class="card" href="/google/start">{x["step2"]}</a>'
            f'<span class="card">{x["step3"]}</span>'
            f'<a class="card" href="/m/onboarding"><b>{x["onb_start"]}</b></a>'
        )
        return _doc(
            lang, x["agents"], steps + _lang_row(lang), _LANG_JS, head=top, back=None, here="/m"
        )
    rows = "".join(
        f'<div class="card row tile{" off" if t.get("paused") else ""}">'
        f'<a class="grow row tg" '
        f'href="/m/agents/{quote(str(t["id"]), safe="")}">'
        + char_img(
            character_of(str(t["id"]), str(t["icon_key"]), None, t.get("character")),
            escape(str(t["name"])),
        )
        + f"<span><b>{escape(str(t['name']))}</b>"
        + ('<i class="hm-dot"></i>' if int(t.get("needs_you", 0)) and not t.get("paused") else "")
        + f'<small class="dim tl">{_tile_line(x, t)}</small></span></a>'
        + (  # its runs have no per-agent pause: no switch, a chip says so
            f'<span class="chip">{x["always_on"]}</span>'
            if t["id"] == "errands"
            else f'<input type="checkbox" class="pause" data-id="{escape(str(t["id"]))}" '
            f'aria-label="{x["pause_one"]}"{"" if t.get("paused") else " checked"}>'
        )
        + "</div>"
        for t in tiles or []
    )
    needs = sum(int(t.get("needs_you", 0)) for t in tiles or [])
    today = (
        f'<div class="today"><small>{x["home_today"]}</small><br><b>{needs}</b>'
        f'<small>{x["home_needs"]}</small><br><a href="/m/seen">{x["seen_h"]} →</a></div>'
    )
    body = (
        today
        + f"<h2>{x['agents']}</h2>"
        + (rows or f'<p class="dim">{x["agents_none"]}</p>')
        + f'<a class="hm-new" href="/m/agents/new">{x["new_agent"]}</a>'
        + (  # only when there is something to look at
            f'<a class="card row" href="/m/memory"><span>{x["mem_recent"]}</span>'
            f'<span class="ok">{facts}</span></a>'
            if facts
            else ""
        )
        + _lang_row(lang)
    )
    return _doc(
        lang,
        x["agents"],
        body,
        (_PAUSE_JS if rows else "") + _LANG_JS,
        head=top,
        back=None,
        here="/m",
    )


_MEM_JS = """
document.querySelectorAll("[data-fact]").forEach((card) => {
  card.querySelectorAll("button").forEach((b) => { b.onclick = async () => {
    const r = await fetch("/m/api/facts/" + card.dataset.fact + "/" + b.dataset.do,
      {method: "POST"});
    if (r.ok) card.remove(); else $("e").textContent = ERR;
  }; });
});
"""


_MAKE_JS = """
$("mkdir").onclick = async () => {
  $("mkdir").disabled = true; $("e").textContent = "";
  const r = await fetch("/m/api/memory/ensure", {method: "POST"});
  if (r.ok) { location.reload(); return; }
  try { $("e").textContent = (await r.json()).detail || ERR; } catch { $("e").textContent = ERR; }
  $("mkdir").disabled = false;
};
"""


_FILES_JS = """
const list = $("files"), zone = $("drop"), pick = $("pick");
async function msg(r) { try { return (await r.json()).detail || ERR; } catch { return ERR; } }
function show(rows) {
  list.replaceChildren();
  if (!rows.length) { list.textContent = NONE; return; }
  rows.forEach((r) => {
    const a = document.createElement("a");
    a.className = "card"; a.textContent = r.name;
    if (r.link.startsWith("https://")) { a.href = r.link; a.target = "_blank"; a.rel = "noopener"; }
    list.append(a);
  });
}
async function load() {
  const r = await fetch("/m/api/files");
  if (r.ok) show(await r.json()); else $("e").textContent = await msg(r);
}
async function send(files) {
  if (!files.length) return;
  const fd = new FormData();
  for (const f of files) fd.append("files", f);
  $("e").textContent = "";
  const r = await fetch("/m/api/files", {method: "POST", body: fd});
  if (!r.ok) $("e").textContent = await msg(r);
  await load();
}
$("add").onclick = () => pick.click();
pick.onchange = () => { send(pick.files); pick.value = ""; };
["dragenter", "dragover"].forEach((ev) => zone.addEventListener(ev, (e) => {
  e.preventDefault(); zone.classList.add("over");
}));
["dragleave", "drop"].forEach((ev) => zone.addEventListener(ev, (e) => {
  e.preventDefault(); zone.classList.remove("over");
}));
zone.addEventListener("drop", (e) => send(e.dataTransfer.files));
["dragover", "drop"].forEach((ev) => window.addEventListener(ev, (e) => e.preventDefault()));
load();
"""


_KEYS_JS = """
const keys = $("keys"), made = $("made");
const DATE_FMT = {day: "numeric", month: "long", year: "numeric"};
function row(k) {
  const d = document.createElement("div");
  d.className = "card row";
  const t = document.createElement("span");
  const used = k.last_used_at
    ? USED + " " + new Date(k.last_used_at).toLocaleDateString(LANG, DATE_FMT)
    : UNUSED;
  t.textContent = k.label + " · " + used;
  const b = document.createElement("button");
  b.className = "small danger"; b.textContent = REVOKE;
  b.onclick = async () => {
    await fetch("/m/api/mcp-keys/" + k.id, {method: "DELETE"});
    made.hidden = true;
    loadKeys();
  };
  d.append(t, b);
  return d;
}
async function loadKeys() {
  const r = await fetch("/m/api/mcp-keys");
  if (!r.ok) return;
  const rows = await r.json();
  keys.replaceChildren(...rows.map(row));
  if (!rows.length) keys.textContent = KEYS_NONE;
}
$("mk").onclick = async () => {
  const r = await fetch("/m/api/mcp-keys", {method: "POST",
    headers: {"Content-Type": "application/json"}, body: JSON.stringify({label: $("lbl").value})});
  if (!r.ok) return;
  made.textContent = (await r.json()).key;
  made.hidden = false; $("cp").hidden = false; $("cpd").hidden = true;
  loadKeys();
};
$("cp").onclick = async () => {
  try { await navigator.clipboard.writeText(made.textContent); }
  catch { getSelection().selectAllChildren(made); document.execCommand("copy"); }
  $("cpd").hidden = false;
};
loadKeys();
"""


def _ai_block(x: dict[str, str], mcp_url: str | None) -> str:
    """Keys for the user's other AIs (MCP), folded away: the key itself appears once, in the answer
    of «Create a key»; the list holds only names. Without a public address there is nothing to
    connect to, so the block is not shown at all."""
    if not mcp_url:
        return ""
    return (
        f'<div class="ag-g"><details class="ag-f" id="ai"><summary><span>{x["ai_h"]}</span>'
        '<span class="dim"><i class="ag-chev">›</i></span></summary><div class="ag-fb">'
        f'<p class="dim">{x["ai_lead"]}</p>'
        f'<p>{x["ai_url"]}: <code>{escape(mcp_url)}/mcp</code></p><p class="dim">{x["ai_how"]}</p>'
        f'<div class="row"><input id="lbl" type="text" maxlength="40" style="flex:1;min-width:0" '
        f'placeholder="{x["ai_label"]}">'
        f'<button id="mk" style="width:auto;white-space:nowrap">{x["ai_create"]}</button></div>'
        f'<p class="dim">{x["ai_once"]}</p><pre id="made" class="pre" hidden></pre>'
        f'<button id="cp" class="ghost" hidden>{x["ai_copy"]}</button> '
        f'<small id="cpd" class="ok" hidden>{x["ai_copied"]}</small><div id="keys"></div>'
        "</div></details></div>"
    )


def memory_page(
    lang: str,
    google: bool,
    root: str | None,
    counts: dict[str, int | None],
    facts: list[tuple[str, str, str, str, str]],
    mcp_url: str | None = None,
) -> str:
    """P6: the tree of Helmi Memory, what Helmi learned recently (✓/✗), the Drive link."""
    x = TEXT[lang]
    if google and root is None:
        # connected, but the folder is not there (Drive refused, API off): the way out is a button
        tree = (
            f'<div class="card"><p>{x["mem_create_lead"]}</p>'
            f'<button id="mkdir">{x["mem_create"]}</button></div>'
            f'<a href="/google/start"><button class="ghost">{x["mem_reconnect"]}</button></a>'
        )
        link = ""
    elif google:
        # a list to read, not buttons: the sections have no pages of their own (only the Drive root)
        tree = (
            '<div class="ag-g">'
            + "".join(
                f'<div class="ag-r"><span>{x["sec_" + sec]}</span>'
                + (f'<span class="dim">{n or x["mem_empty"]}</span>' if n is not None else "")
                + "</div>"
                for sec, n in counts.items()
            )
            + "</div>"
        )
        link = (
            f'<a href="https://drive.google.com/drive/folders/{escape(root)}">'
            f"<button>{x['mem_open']}</button></a>"
            if root
            else ""
        )
        link += (
            f'<h2>{x["files_h"]}</h2><p class="dim">{x["files_lead"]}</p>'
            f'<div id="drop" class="drop"><button id="add">{x["files_add"]}</button>'
            f'<input id="pick" type="file" multiple hidden>'
            f'<small class="dim">{x["files_drop"]}</small></div><div id="files"></div>'
        )
    else:
        tree = google_note(lang)
        tree += f'<a class="card" href="/google/start"><b>{x["mem_connect"]}</b></a>'
        link = ""
    ai = _ai_block(x, mcp_url)
    cards = "".join(
        f'<div class="card" data-fact="{escape(fid)}"><b>{escape(text)}</b><br>'
        f'<small class="dim">{x["sec_" + sec]} · {x.get("src_" + src, "")}'
        f"{' · ' + escape(chat) if chat else ''}</small>"
        f'<div class="row"><button data-do="confirm">{x["yes"]} ✓</button>'
        f'<button data-do="reject">{x["no"]} ✗</button></div></div>'
        for fid, sec, text, src, chat in facts
    )
    body = (
        f'<p class="dim">{x["mem_lead"]}</p>{tree}{link}<h2>{x["mem_recent"]}</h2>'
        + (cards or f'<p class="dim">{x["mem_none"]}</p>')
        + f'<p id="e" class="dim"></p>{ai}'
    )
    return _doc(
        lang, x["kb"], body,
        (_MEM_JS if facts else "")
        + (_FILES_JS if google and root else "")
        + (_MAKE_JS if google and root is None else "")
        + (_KEYS_JS if ai else ""),
        {"ERR": x["mem_err"], "NONE": x["files_none"], "KEYS_NONE": x["ai_none"],
         "REVOKE": x["ai_revoke"], "LANG": lang, "USED": x["ai_used"], "UNUSED": x["ai_unused"]},
        here="/m/memory",
    )  # fmt: skip


_PAIR_JS = """
$("pf").onsubmit = async (e) => {
  e.preventDefault();
  const code = $("pc").value.trim();
  const r = await fetch("/m/api/pair/confirm", {method: "POST",
    headers: {"Content-Type": "application/json"}, body: JSON.stringify({code})});
  $("pm").textContent = r.status === 204 ? PAIR_OK : PAIR_BAD;
  if (r.status === 204) $("pc").value = "";
};
"""


def connections_page(
    lang: str,
    tg: bool,
    google: bool,
    excluded: int,
    web: bool | None = None,
    gmail: bool | None = None,
) -> str:
    x = TEXT[lang]
    if web is None:  # F15: the same switch the agent engine uses (NOD_WEB_SEARCH)
        web = get_settings().web_search_enabled
    web_row = (
        f'<div class="card row"><span>{x["web"]}</span>'
        f'<span class="ok nw">{_dot(True)} {x["web_on"]}</span></div>'
        if web
        else _soon(lang, x["web"])
    )
    g_state = (
        f'<span class="ok nw">{_dot(True)} {x["on"]}</span>'
        if google
        else f'<a href="/google/start"><b>{x["connect"]}</b></a>'
    )
    mail = google if gmail is None else gmail  # Gmail needs its own scopes in the saved token
    if mail:
        mail_state = f'<span class="ok nw">{_dot(True)} {x["on"]}</span>'
    else:  # not linked, or linked before Gmail was asked for: the same sign-in fixes both
        key = "gmail_reconnect" if google else "connect"
        mail_state = f'<a href="/google/start"><b>{x[key]}</b></a>'
    mail_row = (
        f'<div class="card row"><span>{x["gmail"]}<br><small class="dim">{x["gmail_sub"]}'
        f"</small></span>{mail_state}</div>"
    )
    body = (
        f"<h2>{x['main_h']}</h2>"
        f'<a class="card row" href="/m/telegram"><span>{x["tg"]}<br><small class="dim">'
        f"{x['excl_count'].format(n=excluded)}</small></span>"
        f'<span class="nw {"ok" if tg else "dim"}">{_dot(tg)} {x["on" if tg else "off"]}</span></a>'
        + ("" if google else google_note(lang))
        + f'<div class="card row"><span>{x["google"]}<br><small class="dim">{x["google_sub"]}'
        f"</small></span>{g_state}</div>"
        f"<h2>{x['more_h']}</h2>"
        + web_row
        + mail_row
        + "".join(_soon(lang, x[k]) for k in ("notion", "mcp"))
        + f'<h2>{x["pair_title"]}</h2><form id="pf"><p>{x["pair_lead"]}</p>'
        f'<input id="pc" class="code" inputmode="numeric" maxlength="6" autocomplete="off" '
        f'placeholder="{x["pair_code"]}" required><button>{x["pair_btn"]}</button></form>'
        '<p id="pm"></p>'
    )  # web search is on when the engine offers it (F15); the rest is «soon» (F15-1)
    return _doc(
        lang,
        x["connections"],
        body,
        _PAIR_JS,
        {"PAIR_OK": x["pair_ok"], "PAIR_BAD": x["pair_bad"]},
        here="/m/connections",
    )


_TG_JS = """
const form = $("pw");
async function tick() {
  const s = await (await fetch("/m/api/telegram/state")).json();
  if (s.state === "connected") {
    let onb = 0;
    try { onb = +localStorage.getItem("helmi_onb_step") || 0; } catch {}
    if (onb && onb < STEPS_ONB) go("/m/onboarding", true); else reload();
    return;
  }
  form.hidden = s.state !== "password";
  if (s.state === "login" || s.state === "password") setTimeout(tick, 2000);
}
async function step(path, body) {
  const r = await fetch(path, {method: "POST",
    headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
  $("e").textContent = r.status === 204 ? "" : (TG_E[(await r.json()).message] || TG_E.failed);
  return r.status === 204;
}
$("ph_a").onclick = (e) => { e.preventDefault(); $("ph").hidden = false; };
$("ph").onsubmit = async (e) => {
  e.preventDefault();
  if (await step("/m/api/telegram/phone", {phone: $("n").value})) {
    $("ph").hidden = true; $("cd").hidden = false;
  }
};
$("cd").onsubmit = async (e) => {
  e.preventDefault();
  const ok = await step("/m/api/telegram/code", {phone: $("n").value, code: $("c").value});
  $("c").value = "";
  if (!ok) return;
  $("n").value = ""; $("cd").hidden = true; tick();
};
$("qr_a").onclick = async (e) => {
  e.preventDefault();
  const r = await fetch("/m/api/telegram/qr", {method: "POST"});
  const j = r.ok ? await r.json() : {};
  $("qr").innerHTML = j.qr_svg || ""; $("e").textContent = j.qr_svg ? "" : NO_TG;
};
form.onsubmit = async (e) => {
  e.preventDefault();
  const r = await fetch("/m/api/telegram/password", {method: "POST",
    headers: {"Content-Type": "application/json"}, body: JSON.stringify({password: $("p").value})});
  $("p").value = "";
  if (r.status === 204) reload(); else $("e").textContent = PW_BAD;
};
tick();
"""


_TG_ERRORS = ("bad_phone", "wrong_code", "expired", "flood", "failed")


def telegram_page(lang: str, connected: bool) -> str:
    x = TEXT[lang]
    if connected:
        body = (
            f'<p class="ok">{_dot(True)} {x["tg_connected"]}</p><p class="dim">{x["tg_quiet"]}</p>'
            f'<a href="/m/exclusions"><button>{x["add_excl"]}</button></a>'
        )
    else:  # what it does / does not do comes BEFORE the button (F1-1)
        body = (
            f"<p>{x['tg_lead']}</p><h2>{x['does_h']}</h2><p>{x['does']}</p>"
            f"<h2>{x['doesnt_h']}</h2><p>{x['doesnt']}</p>"
            f'<a href="/m/telegram/open"><button>{x["open_tg"]}</button></a>'
            f'<p class="dim">{x["other_device"]} <a href="#" id="qr_a">{x["show_qr"]}</a></p>'
            f'<div id="qr"></div>'
            f'<p><a href="#" id="ph_a">{x["tgw_alt"]}</a></p>'
            f'<form id="ph" hidden><p>{x["tgw_phone"]}</p><input id="n" type="tel" '
            f'autocomplete="off" required><button>{x["tgw_send_code"]}</button></form>'
            f'<form id="cd" hidden><p>{x["tgw_code"]}</p><input id="c" inputmode="numeric" '
            f'autocomplete="off" required><button>{x["tgw_sign_in"]}</button></form>'
            f'<form id="pw" hidden><p>{x["pw_prompt"]}</p>'
            f'<input id="p" type="password" autocomplete="off" required>'
            f"<button>{x['pw_send']}</button></form>"
        )
    body += '<p id="e" class="dim"></p>'
    consts = {
        "NO_TG": x["no_tg"], "PW_BAD": x["pw_bad"], "STEPS_ONB": ONB_STEPS,
        "TG_E": {k: x[f"tgw_e_{k}"] for k in _TG_ERRORS},
    }  # fmt: skip
    return _doc(lang, x["tg"], body, "" if connected else _TG_JS, consts, here="/m/connections")


_EXCL_JS = """
const list = $("list"), q = $("q"), msg = $("msg");
async function put(id, rule, title) {
  const url = "/m/api/chats/" + encodeURIComponent(id) + "/rule";
  const r = rule
    ? await fetch(url, {method: "PUT", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({rule, title})})
    : await fetch(url, {method: "DELETE"});
  return r.ok;
}
async function load() {
  let r = null;
  try { r = await fetch("/m/api/chats?q=" + encodeURIComponent(q.value)); } catch {}
  list.replaceChildren();
  msg.textContent = !r ? LOAD_ERR : r.ok ? "" : OFF;
  if (!r || !r.ok) return;
  const rows = await r.json();
  if (!rows.length) msg.textContent = NONE;
  for (const c of rows) {
    // private: read unless blocked; group: read only when allowed
    const on = c.kind === "private" ? c.rule !== "block" : c.rule === "allow";
    const label = document.createElement("label"); label.className = "card row";
    const name = document.createElement("span"); name.textContent = c.title;
    const box = document.createElement("input"); box.type = "checkbox"; box.checked = on;
    box.setAttribute("aria-label", READS);
    box.onchange = async () => {
      const rule = c.kind === "private"
        ? (box.checked ? null : "block") : (box.checked ? "allow" : null);
      if (await put(c.chat_id, rule, c.title)) msg.textContent = "";
      else { box.checked = !box.checked; msg.textContent = ERR; }
    };
    label.append(name, box); list.append(label);
  }
}
let timer; q.oninput = () => { clearTimeout(timer); timer = setTimeout(load, 300); };
load();
"""


def exclusions_page(lang: str) -> str:
    x = TEXT[lang]
    body = (
        f'<p class="dim">{x["excl_lead"]}</p>'
        f'<input id="q" type="search" placeholder="{x["search"]}" autocomplete="off">'
        '<p id="msg" class="dim"></p><div id="list"></div>'
    )
    consts = {
        "OFF": x["excl_off"],
        "ERR": x["excl_err"],
        "READS": x["reads"],
        "NONE": x["excl_none"],
        "LOAD_ERR": x["load_err"],
    }
    return _doc(lang, x["exclusions"], body, _EXCL_JS, consts, here="/m/privacy")


_ERASE_JS = """
$("erase").onclick = async () => {
  if (!confirm(ASK)) return;
  const r = await fetch("/m/api/open-texts", {method: "POST"});
  if (!r.ok) { $("erase-msg").textContent = ERR; return; }
  reload();
};
"""


def privacy_page(lang: str, open_texts: int) -> str:
    """The main link first, three short answers, three ways to turn it off, and the one
    destructive button alone in its own zone at the bottom."""
    x = TEXT[lang]
    answers = "".join(
        f'<div class="pv"><b>{x[k + "_h"]}</b><p>{x[k]}</p></div>'
        for k in ("p_read", "p_goes", "p_not")
    )
    off = "".join(
        f'<a class="ag-r" href="{href}"><span>{x[k]}</span><span class="dim">›</span></a>'
        for k, href in (("p_off_pause", "/m"), ("p_off_excl", "/m/exclusions"),
                        ("p_off_tg", "/m/telegram"))
    )  # fmt: skip
    body = (
        f'<a class="card row" href="/m/seen"><b>{x["seen_h"]}</b><span class="ok">→</span></a>'
        f'<div class="card">{answers}</div>'
        f'<h2>{x["p_off_h"]}</h2><div class="ag-g">{off}</div>'
        f"<h2>{x['p_danger']}</h2>"
        f'<div class="card row"><span id="open-n">{x["p_open"].format(n=open_texts)}</span>'
        f'<button class="out small" id="erase" style="white-space:nowrap">{x["p_erase"]}'
        '</button></div><p id="erase-msg" class="dim"></p>'
    )
    consts = {"ASK": x["p_erase_ask"], "ERR": x["p_erase_err"]}
    return _doc(lang, x["privacy"], body, _ERASE_JS, consts, here="/m/privacy")


# ── onboarding (F29, Onb1-Onb6) and "What Helmi read today" (F27, Seen) ──────────────────────
ONB_STEPS = 6
PRIVACY_MODES = ("all", "all_except", "only_selected", "helmi_folder")

_ONB_CSS = """
body{background:#0B0D0C;color:#EDEFEE;font-family:system-ui,sans-serif;max-width:390px;padding:0}
.onb{box-sizing:border-box;min-height:100vh;padding:28px 24px;display:flex;flex-direction:column}
.onb h1{font-family:system-ui,sans-serif;font-weight:800;font-size:30px;line-height:1.15;
margin:8px 0 0}
.onb a{color:#3DDC6A}.onb nav a{color:#8B948F}.onb nav a.on{color:#3DDC6A}
.o-bar{display:flex;gap:6px}.o-bar i{flex:1;height:4px;border-radius:2px;background:#262B28}
.o-bar i.on{background:#3DDC6A}
.o-top{display:flex;justify-content:space-between;align-items:center;margin:18px 0 0}
.o-step{margin:0;font-size:13px;color:#3DDC6A;font-weight:600;letter-spacing:.06em}
.o-lead{margin:12px 0 0;font-size:16px;line-height:1.5;color:#A8B0AB}
.o-list{display:flex;flex-direction:column;gap:10px;margin-top:24px}
.o-item{display:flex;gap:12px;align-items:center;background:#151917;border-radius:14px;
padding:14px 16px;font-size:15px;color:#EDEFEE;margin:0;text-align:left;width:100%;
box-sizing:border-box;border:1.5px solid transparent;font-weight:400}
.o-item.no{color:#C9CFCB}
button.o-item.sel{background:#0F2A18;border-color:#3DDC6A}
.o-item small{display:block;color:#9AA39E;font-size:13px}
.o-grow{flex:1}
.o-btn{display:block;text-align:center;text-decoration:none;background:#3DDC6A;
color:#06120A!important;font-weight:700;font-size:16px;border-radius:14px;padding:16px;
margin-top:24px}
.o-ghost{display:block;text-align:center;margin-top:12px;font-size:14px;color:#9AA39E!important;
padding:4px}
.o-cap{margin:22px 0 8px;font-size:13px;color:#9AA39E}
.o-tg{width:44px;height:26px;border-radius:13px;background:#333836;position:relative;flex-shrink:0}
.o-tg:after{content:"";position:absolute;top:3px;left:3px;width:20px;height:20px;
border-radius:50%;background:#fff}
.o-tg.on{background:#E5484D}.o-tg.on.allow{background:#3DDC6A}.o-tg.on:after{left:auto;right:3px}
.o-note{display:flex;gap:8px;align-items:center;margin-top:14px;font-size:13px;color:#9AA39E}
.o-glass{background:#000;border:1px solid #1F5A33;border-radius:12px;padding:12px 14px;
font-family:monospace;color:#3DDC6A;font-size:13px;line-height:1.5}
.o-glass .dim{color:#9AA39E}
.o-bubble{background:#16492A;border-radius:16px 16px 16px 4px;padding:10px 14px;font-size:14px;
line-height:1.4;margin-top:8px;align-self:flex-start;max-width:100%;box-sizing:border-box}
.o-item svg{flex-shrink:0}
.o-fill{height:6px;border-radius:3px;background:#3DDC6A;margin-top:6px}
.o-row{display:flex;justify-content:space-between;align-items:center;gap:12px;background:#151917;
border-radius:14px;padding:12px 16px;margin:8px 0;font-size:15px}
.o-row b{font-variant-numeric:tabular-nums}.o-row.off{color:#9AA39E}
.o-row button{width:auto;margin:0;padding:.3rem .7rem;white-space:nowrap}
.o-stats{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;margin-top:18px}
.o-stat{background:#151917;border-radius:14px;padding:12px;font-size:12px;color:#9AA39E}
.o-stat b{display:block;font-family:system-ui,sans-serif;font-weight:800;font-size:26px;
color:#EDEFEE;margin-bottom:2px}
.o-stat.hi{background:#0F2A18;color:#A8C9B2}.o-stat.hi b{color:#3DDC6A}
.o-plan{display:block;text-align:left;padding:16px;border-radius:16px;background:#151917;
font-weight:400}
.o-plan.sel{background:#101C14;border-color:#3DDC6A}
.o-plan span{display:flex;justify-content:space-between;align-items:baseline}
.o-plan b{font-size:17px}.o-plan i{font-style:normal;font-family:system-ui,sans-serif;
font-weight:800;font-size:20px}
.o-plan small{display:flex;flex-direction:column;gap:6px;margin-top:8px;
  line-height:1.4;font-size:13px}
.o-ls{display:flex;gap:8px}.o-ls i{font-style:normal;color:#3DDC6A;font-size:13px}
.o-beta{display:flex;gap:10px;align-items:center;background:#0F2A18;border-radius:12px;
padding:11px 14px;font-size:13.5px;color:#BDEBC9;margin-top:14px}
.onb h1{letter-spacing:-.03em;text-wrap:balance}
.o-step{font-size:11px;letter-spacing:.14em;text-transform:uppercase}
.o-item,.o-row,.o-stat,.o-plan,.a-txt,.a-card,.a-link,.a-chats label{background:var(--s1);
border:0;box-shadow:var(--hl),0 0 0 1px var(--ln)}
button.o-item.sel,.o-plan.sel{background:#0E1A12;box-shadow:var(--hl),0 0 0 1.5px var(--acc)}
.o-stat.hi{background:#0E1A12;box-shadow:var(--hl),0 0 0 1px var(--acc-ln)}
.o-stat b{letter-spacing:-.04em;font-variant-numeric:tabular-nums}
.o-btn{box-shadow:inset 0 1px 0 rgba(255,255,255,.28);padding:17px;
transition:transform .16s var(--ease)}
.o-btn:active{transform:scale(.97)}
.o-glass{background:#050706;box-shadow:inset 0 0 0 1px rgba(61,220,106,.25);border:0;
border-radius:14px}
.o-item,.o-row{animation:rise .32s var(--ease) backwards}
.o-list>:nth-child(2){animation-delay:40ms}.o-list>:nth-child(3){animation-delay:80ms}
.o-list>:nth-child(n+4){animation-delay:120ms}
"""

_ICON_OK = (
    '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#3DDC6A" '
    'stroke-width="2.4" stroke-linecap="round" aria-hidden="true"><path d="m5 12 5 5 9-10"/></svg>'
)
_ICON_NO = (
    '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#9AA39E" '
    'stroke-width="2.4" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/>'
    "</svg>"
)
_ICON_LOCK = (
    '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="#9AA39E" stroke-width="2" '
    'aria-hidden="true"><rect x="5" y="11" width="14" height="9" rx="2"/>'
    '<path d="M8 11V8a4 4 0 0 1 8 0v3"/></svg>'
)

_ICON_STAR = (
    '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#3DDC6A" '
    'stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M12 3l2.6 5.4 5.9.8-4.3 '
    '4.1 1 5.8L12 16.4 6.8 19.1l1-5.8L3.5 9.2l5.9-.8z"/></svg>'
)

_ONB_JS = """
try { localStorage.setItem("helmi_onb_step", String(STEP)); } catch {}
if (RESUME) {
  let s = 1;
  try { s = +localStorage.getItem("helmi_onb_step") || 1; } catch {}
  if (s > 1 && s <= STEPS) go("/m/onboarding/" + s, true);
}
"""

_ONB1_JS = """
async function tick() {
  try {
    const r = await fetch("/m/api/telegram/state");
    if (r.ok && (await r.json()).state === "connected") { reload(); return; }
  } catch {}
  setTimeout(tick, 3000);
}
tick();
"""

_ONB5_JS = """
let SEL = new Set(), S = [];
function draw() {
  const list = $("sugg");
  list.replaceChildren();
  S.forEach((s) => {
    const on = SEL.has(s.key);
    const b = document.createElement("button");
    b.type = "button"; b.className = "o-item"; b.setAttribute("aria-pressed", on);
    const t = document.createElement("span"); t.className = "o-grow";
    t.textContent = s.title;
    const w = document.createElement("small"); w.textContent = s.why;
    t.append(w);
    const k = document.createElement("span");
    k.className = "o-tg" + (on ? " on allow" : "");
    b.append(t, k);
    b.onclick = () => { on ? SEL.delete(s.key) : SEL.add(s.key); draw(); };
    list.append(b);
  });
  $("go").textContent = SEL.size ? CTA_ON.replace("{n}", SEL.size) : CTA_OFF;
}
$("go").onclick = async () => {
  if (SEL.size) {
    const r = await fetch("/m/api/onboarding/first-minute/agents", {method: "POST",
      headers: {"Content-Type": "application/json"}, body: JSON.stringify({keys: [...SEL]})});
    if (!r.ok) { $("e").textContent = ERR; return; }
  }
  go(NEXT);
};
(async () => {
  let r;
  try { r = await fetch("/m/api/onboarding/first-minute"); } catch { r = null; }
  if (!r || !r.ok) {
    const j = r ? await r.json().catch(() => ({})) : {};
    const off = j.detail === "telegram_off";
    $(off ? "off" : "fail").hidden = false; $("go").hidden = off; return;
  }
  const d = await r.json();
  if (!d.total) { $("none").hidden = false; return; }
  if ($("h")) $("h").textContent = HEAD.replace("{n}", d.total);
  $("n1").textContent = d.not_needed; $("n2").textContent = d.would_answer;
  $("n3").textContent = d.promises;
  $("body").hidden = false;
  S = d.suggestions; SEL = new Set(S.slice(0, 2).map((s) => s.key));
  draw();
})();
"""

_ONB2_JS = """
const EFFECT = {all_except: "deny", only_selected: "allow"};
let P = null, F = [], S = [];
const plural = (n) => N_CHATS[new Intl.PluralRules(LANG).select(n)].replace("{n}", n);
async function save() {
  const r = await fetch("/m/api/privacy", {method: "POST",
    headers: {"Content-Type": "application/json"}, body: JSON.stringify(P)});
  $("e").textContent = r.ok ? "" : ERR;
  return r.ok;
}
function drawSugg() {  // only «read only the chosen» offers chats; none without Telegram
  $("sugg").hidden = !(P.mode === "only_selected" && S.length);
  const list = $("sl");
  list.replaceChildren();
  S.forEach((c) => {
    const d = document.createElement("div"); d.className = "o-item";
    const t = document.createElement("span"); t.className = "o-grow"; t.textContent = c.title;
    const n = document.createElement("small"); n.textContent = SUGG_N.replace("{n}", c.count);
    t.append(n); d.append(t); list.append(d);
  });
}
$("sb").onclick = async () => {
  P.rules = P.rules.filter((r) => !S.some((c) => r.kind === "chat" && r.chat_id === c.chat_id));
  S.forEach((c) => P.rules.push(
    {kind: "chat", chat_id: c.chat_id, effect: "allow", title: c.title}));
  if (await save()) { $("sb").hidden = true; $("e").textContent = SUGG_DONE; }
};
function draw() {
  document.querySelectorAll("[data-mode]").forEach((b) => {
    b.classList.toggle("sel", b.dataset.mode === P.mode);
    b.setAttribute("aria-pressed", b.dataset.mode === P.mode);
  });
  const eff = EFFECT[P.mode];
  drawSugg();
  $("lt").textContent = TITLES[P.mode];
  const list = $("folders");
  list.replaceChildren();
  if (!eff) return;
  if (!F.length) { list.textContent = NONE; return; }
  F.forEach((f) => {
    const on = P.rules.some((r) => r.kind === "folder" && r.tg_id === f.id && r.effect === eff);
    const b = document.createElement("button");
    b.type = "button"; b.className = "o-item"; b.setAttribute("aria-pressed", on);
    const t = document.createElement("span"); t.className = "o-grow";
    t.textContent = f.title;
    const c = document.createElement("small"); c.textContent = plural(f.chats);
    t.append(c);
    const k = document.createElement("span");
    k.className = "o-tg" + (on ? " on" : "") + (eff === "allow" ? " allow" : "");
    b.append(t, k);
    b.onclick = () => {
      P.rules = P.rules.filter((r) => !(r.kind === "folder" && r.tg_id === f.id));
      if (!on) P.rules.push({kind: "folder", tg_id: f.id, effect: eff, title: f.title});
      save(); draw();
    };
    list.append(b);
  });
}
document.querySelectorAll("[data-mode]").forEach((b) => { b.onclick = () => {
  if (!P) return;
  P.mode = b.dataset.mode;
  // folder rules of the other mode would mean the opposite here: keep chats and this mode's own
  P.rules = P.rules.filter((r) => r.kind !== "folder" || r.effect === EFFECT[P.mode]);
  save(); draw();
}; });
(async () => {
  let a = null, b = null;
  try { a = await fetch("/m/api/privacy"); b = await fetch("/m/api/privacy/folders"); } catch {}
  // «soon» only when the route is missing (404); any other failure is an error, not a stub
  if (!a || !b || !a.ok || !b.ok) {
    $("ctl").hidden = true;
    if ((a && a.status === 404) || (b && b.status === 404)) $("soon").hidden = false;
    else $("e").textContent = LOAD_ERR;
    return;
  }
  P = await a.json(); F = await b.json();
  try { const c = await fetch("/m/api/privacy/suggested"); if (c.ok) S = await c.json(); } catch {}
  if (!P.rules) P.rules = [];
  draw();
})();
"""

_SEEN_JS = """
const day = new Date().toLocaleDateString("sv");
async function get(url) {
  // null = the route is missing (404, «soon»); undefined = it failed (an error)
  try {
    const r = await fetch(url);
    return r.ok ? await r.json() : r.status === 404 ? null : undefined;
  }
  catch { return undefined; }
}
async function stop(c) {
  if (!confirm(ASK.replace("{t}", c.title))) return;
  const r = await fetch("/m/api/chats/" + encodeURIComponent(c.chat_id) + "/stop-reading",
    {method: "POST"});
  if (r.ok) reload(); else $("e").textContent = ERR;
}
async function setPause(paused) {
  const r = await fetch("/m/api/pause", {method: "PUT",
    headers: {"Content-Type": "application/json"}, body: JSON.stringify({paused})});
  if (r.ok) reload(); else $("e").textContent = ERR;
}
function row(cls, left, right, extra) {
  const d = document.createElement("div"); d.className = "o-row " + cls;
  d.append(left, right);
  if (extra) d.append(extra);
  return d;
}
const span = (t, cls) => { const e = document.createElement("span"); e.textContent = t;
  if (cls) e.className = cls; return e; };
(async () => {
  const [s, p, pz] = await Promise.all([get("/m/api/privacy/seen?day=" + day),
    get("/m/api/privacy"), get("/m/api/pause")]);
  if (p && MODES[p.mode]) {
    const names = (p.rules || []).filter((r) => r.kind === "folder").map((r) => r.title);
    const listed = names.length && (p.mode === "all_except" || p.mode === "only_selected");
    $("mode").textContent = listed
      ? MODE_LIST.replace("{mode}", MODES[p.mode]).replace("{list}", names.join(", "))
      : MODES[p.mode];
    $("modebox").hidden = false;
  }
  if (s === undefined) $("e").textContent = LOAD_ERR;
  else if (!s) $("soon").hidden = false;
  else {
    const read = s.chats.filter((c) => c.readable), off = s.chats.filter((c) => !c.readable);
    const top = Math.max(1, ...read.map((c) => c.count));
    if (!read.length) $("read").textContent = NONE;
    read.forEach((c) => {
      const left = span(c.title, "o-grow"), bar = document.createElement("div");
      bar.className = "o-fill"; bar.style.width = Math.round(100 * c.count / top) + "%";
      left.append(bar);
      const n = document.createElement("b"); n.textContent = c.count.toLocaleString(LANG);
      const x = document.createElement("button"); x.className = "ghost small";
      x.textContent = STOP; x.onclick = () => stop(c);
      $("read").append(row("", left, n, x));
    });
    if (!off.length) $("off").textContent = OFF_NONE;
    off.forEach((c) => $("off").append(row("off", span(c.title), span("0"))));
  }
  if (pz) {
    $("paused").hidden = !pz.paused;
    const b = $("pause"); b.hidden = false; b.textContent = pz.paused ? RESUME : PAUSE;
    b.onclick = () => setPause(!pz.paused);
  }
})();
"""


def _onb_doc(
    lang: str, step: int, title: str, body: str, script: str = "",
    consts: dict[str, Any] | None = None, resume: bool = False,
) -> str:  # fmt: skip
    """The shell of an onboarding step: 6-segment progress bar, «Step n of 6», a way back."""
    x = TEXT[lang]
    bar = "".join(f'<i class="{"on" if i < step else ""}"></i>' for i in range(ONB_STEPS))
    back = f"/m/onboarding/{step - 1}" if step > 1 else "/m"
    shell = (
        f'<div class="onb"><div class="o-bar" role="progressbar" aria-valuemin="1" '
        f'aria-valuemax="{ONB_STEPS}" aria-valuenow="{step}">{bar}</div>'
        f'<div class="o-top"><p class="o-step">{x["onb_step"].format(n=step, total=ONB_STEPS)}</p>'
        f'<a href="{back}">‹ {x["onb_back"]}</a></div><h1>{title}</h1>{body}</div>'
    )
    consts = {"STEP": step, "STEPS": ONB_STEPS, "RESUME": resume, **(consts or {})}
    js = "".join(f"const {k} = {_js(v)};\n" for k, v in consts.items())
    return (
        phone_head(f"Helmi: {title}", lang)
        + f"<style>{_ONB_CSS}</style>{shell}"
        + f"<script>\n{BASE_JS}{js}{_ONB_JS}{script}"
        + "</script></body></html>\n"
    )


def _onb1(x: dict[str, str], tg: bool) -> tuple[str, str]:
    items = "".join(
        f'<div class="o-item{" no" if k.startswith("onb1_no") else ""}">'
        f"{_ICON_NO if k.startswith('onb1_no') else _ICON_OK}<span>{x[k]}</span></div>"
        for k in ("onb1_do1", "onb1_do2", "onb1_no1", "onb1_no2")
    )
    if tg:
        tail = (
            f'<p class="ok">{_dot(True)} {x["onb1_done"]}</p><div class="o-grow"></div>'
            f'<a class="o-btn" href="/m/onboarding/2">{x["onb_next"]}</a>'
        )
        js = ""
    else:
        tail = (
            '<div class="o-grow"></div>'
            f'<a class="o-btn" href="/m/telegram/open">{x["onb1_open"]}</a>'
            f'<a class="o-ghost" href="/m/telegram">{x["onb1_qr"]}</a>'
        )
        js = _ONB1_JS  # back from the Telegram app: the page notices the sign-in itself
    return f'<p class="o-lead">{x["onb1_lead"]}</p><div class="o-list">{items}</div>{tail}', js


def _onb2(x: dict[str, str]) -> tuple[str, str]:
    modes = "".join(
        f'<button type="button" class="o-item" data-mode="{m}"><span class="o-grow">'
        f"{x['onb_m_' + m]}<small>{x['onb_m_' + m + '_sub']}</small></span></button>"
        for m in PRIVACY_MODES
    )
    body = (
        f'<div id="ctl"><div class="o-list">{modes}</div><p class="o-cap" id="lt"></p>'
        f'<div class="o-list" id="folders"></div>'
        f'<div id="sugg" hidden><p class="o-cap">{x["onb2_sugg_h"]}</p>'
        f'<div class="o-list" id="sl"></div>'
        f'<button type="button" class="o-btn" id="sb">{x["onb2_sugg_btn"]}</button></div>'
        f'<a class="o-ghost" href="/m/exclusions">{x["onb2_chats"]}</a></div>'
        f'<p class="o-lead" id="soon" hidden>{x["onb_api_soon"]}</p><p id="e" class="dim"></p>'
        f'<div class="o-note">{_ICON_LOCK} {x["onb2_note"]}</div><div class="o-grow"></div>'
        f'<a class="o-btn" href="/m/onboarding/3">{x["onb_next"]}</a>'
    )
    return body, _ONB2_JS


def _onb3(x: dict[str, str]) -> str:
    def card(k: str) -> str:
        return (
            f'<div class="o-item"><span class="o-grow"><b>{x[k]}</b>'
            f"<small>{x[k + '_d']}</small></span></div>"
        )

    return (
        f'<p class="o-lead">{x["onb3_lead"]}</p>'
        f'<div class="o-list">{card("onb3_inbox")}{card("onb3_errands")}</div>'
        f'<p class="o-cap">{x["onb3_prev"]}</p><div class="o-glass">'
        f'<div class="dim">{x["onb3_inbox"]} · {x["onb3_count"]}</div><b>{x["onb3_who"]}</b>'
        f"<div>{x['onb3_msg']}</div><div>{x['onb3_act']}</div>"
        f'<div class="dim">{x["onb3_hint"]}</div></div><div class="o-grow"></div>'
        f'<a class="o-btn" href="/m/onboarding/4">{x["onb_got"]}</a>'
    )


def _onb4(x: dict[str, str]) -> str:
    return (
        f'<p class="o-lead">{x["onb4_lead"]}</p><p class="o-cap">{x["onb4_ex_h"]}</p>'
        f'<div class="o-bubble">{x["onb4_ex"]}</div><div class="o-grow"></div>'
        f'<a class="o-btn" href="/m/agents/new">{x["onb4_create"]}</a>'
        f'<a class="o-ghost" href="/m/onboarding/5">{x["skip"]}</a>'
    )


def _onb5(x: dict[str, str]) -> tuple[str, str]:
    """Onb5: the numbers come from GET /m/api/onboarding/first-minute; no data, no fake numbers."""
    stats = "".join(
        f'<div class="o-stat{" hi" if i == 2 else ""}"><b id="n{i}">·</b>{x[f"onb5_n{i}"]}</div>'
        for i in (1, 2, 3)
    )
    body = (
        f'<p class="o-lead">{x["onb5_sub"]}</p>'
        '<div id="off" hidden>'
        f'<div class="o-item"><span class="o-grow">{x["onb5_off"]}</span></div>'
        f'<a class="o-btn" href="/m/telegram">{x["onb5_connect"]}</a>'
        f'<a class="o-ghost" href="/m/onboarding/6">{x["skip"]}</a></div>'
        f'<p class="o-lead" id="fail" hidden>{x["onb5_fail"]}</p>'
        f'<p class="o-lead" id="none" hidden>{x["onb5_none"]}</p>'
        f'<div id="body" hidden><div class="o-stats">{stats}</div>'
        f'<p class="o-cap">{x["onb5_who"]}</p><div class="o-list" id="sugg"></div>'
        f'<div class="o-note">{_ICON_LOCK} {x["onb5_note"]}</div></div>'
        f'<p id="e" class="dim"></p><div class="o-grow"></div>'
        f'<a class="o-btn" id="go" href="/m/onboarding/6">{x["onb_next"]}</a>'
    )
    return body, _ONB5_JS


def _ticks(text: str) -> str:
    """One line per feature with a tick: the list texts hold newlines and « · » separators."""
    items = [i for line in text.split("\n") for i in line.split(" · ")]
    return "".join(f'<span class="o-ls"><i>✓</i><span>{i}</span></span>' for i in items)


def _onb6(x: dict[str, str]) -> tuple[str, str]:
    """Onb6: Free / Pro, design only. No payment (F29-3) and nothing to choose in the beta
    (everyone has Pro), so the cards are not buttons and one button leads home."""
    plans = "".join(
        f'<div class="o-plan o-item{" sel" if p == "pro" else ""}">'
        f"<span><b>{x[f'onb6_{p}']}</b><i>{x[f'onb6_{p}_price']}</i></span>"
        f"<small>{_ticks(x[f'onb6_{p}_list'])}</small></div>"
        for p in ("free", "pro")
    )
    body = (
        f'<p class="o-lead">{x["onb6_lead"]}</p><div class="o-list">{plans}</div>'
        f'<div class="o-beta">{_ICON_STAR}{x["onb6_beta"]}</div><div class="o-grow"></div>'
        f'<a class="o-btn" href="/m">{x["onb6_cta"]}</a>'
    )
    return body, ""


def onboarding_page(lang: str, step: int, tg: bool = False, resume: bool = False) -> str:
    """Onb1-Onb6 (F29). The step is kept in localStorage; ``/m/onboarding`` resumes it."""
    x = TEXT[lang]
    step = min(max(step, 1), ONB_STEPS)
    script, consts = "", None
    if step == 1:
        body, script = _onb1(x, tg)
    elif step == 2:
        body, script = _onb2(x)
        consts = {
            "LANG": lang, "ERR": x["onb_save_err"], "NONE": x["onb2_none"],
            "LOAD_ERR": x["load_err"],
            "SUGG_N": x["onb2_sugg_n"], "SUGG_DONE": x["onb2_sugg_done"],
            "N_CHATS": {k: x["n_chats_" + k] for k in ("one", "few", "many", "other")},
            "TITLES": {m: x["onb_l_" + m] for m in PRIVACY_MODES},
        }  # fmt: skip
    elif step == 3:
        body = _onb3(x)
    elif step == 4:
        body = _onb4(x)
    elif step == 5:
        body, script = _onb5(x)
        consts = {
            "HEAD": x["onb5_head"], "CTA_ON": x["onb5_cta_on"], "CTA_OFF": x["onb_next"],
            "ERR": x["onb_save_err"], "NEXT": "/m/onboarding/6",
        }  # fmt: skip
    else:
        body, script = _onb6(x)
    return _onb_doc(lang, step, x[f"onb{step}_h"], body, script, consts, resume and step == 1)


_SEEN_CSS = ".onb.seen{min-height:0;padding:20px 20px 24px}.onb.seen h1{font-size:24px}"


def seen_page(lang: str) -> str:
    """F27 «What Helmi read today» (Seen): counts per chat from GET /m/api/privacy/seen, the
    mode, the pause switch. A missing route (404) shows «soon», never an empty fake."""
    x = TEXT[lang]
    body = (
        f"{back_link(lang, '/m/privacy')}<h1>{x['seen_h']}</h1>"
        f'<p class="o-lead">{x["seen_lead"]}</p>'
        f'<p class="o-lead" id="soon" hidden>{x["seen_soon"]}</p>'
        f'<div class="o-row" id="modebox" hidden><span><span class="dim">{x["seen_mode"]}</span> '
        f'<span id="mode"></span></span><a href="/m/onboarding/2">{x["seen_change"]}</a></div>'
        f'<p class="o-cap">{x["seen_read"]}</p><div id="read"></div>'
        f'<p class="o-cap">{x["seen_not"]}</p><div id="off"></div>'
        f'<div class="o-row off"><span>{x["seen_never"]}</span><span>{_ICON_LOCK} 0</span></div>'
        f'<p class="o-lead" style="font-size:13px">{x["seen_note"]}</p>'
        f'<p id="paused" class="ok" hidden>{x["seen_paused"]}</p><p id="e" class="dim"></p>'
        f'<button id="pause" class="ghost" hidden></button>'
    )
    consts = {
        "LANG": lang, "ERR": x["seen_err"], "NONE": x["seen_none"], "LOAD_ERR": x["load_err"],
        "OFF_NONE": x["seen_off_none"], "STOP": x["seen_stop"],
        "ASK": x["seen_stop_ask"], "PAUSE": x["seen_pause"], "RESUME": x["seen_resume"],
        "MODE_LIST": x["seen_list"], "MODES": {m: x["onb_m_" + m] for m in PRIVACY_MODES},
    }  # fmt: skip
    js = "".join(f"const {k} = {_js(v)};\n" for k, v in consts.items())
    return (
        phone_head(f"Helmi: {x['seen_h']}", lang)
        + f"<style>{_ONB_CSS}{_SEEN_CSS}</style>"
        + f'<div class="onb seen">{body}{nav_html(lang, "/m/privacy")}</div>'
        + f"<script>\n{BASE_JS}{js}{_SEEN_JS}</script>"
        + "</body></html>\n"
    )
