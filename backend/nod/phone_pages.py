"""HTML of the phone pages (phone-ux-v2 P1, P4, P5, P7 and the exclusions list). Pure functions:
the router in phone.py reads the state and passes it in. Server-rendered, a little plain JS."""

import json
from html import escape
from typing import Any
from urllib.parse import quote

from nod.pages import phone_head
from nod.phone_text import TEXT


def _js(v: object) -> str:
    """A JS literal that cannot close the <script> tag, whatever the data holds."""
    return json.dumps(v).replace("<", "\\u003c")


def _doc(
    lang: str, title: str, body: str, script: str = "", consts: dict[str, Any] | None = None
) -> str:
    x = TEXT[lang]
    nav = "".join(
        f'<a href="{href}">{x[k]}</a>'
        for k, href in (("kb", "/m/memory"), ("connections", "/m/connections"),
                        ("exclusions", "/m/exclusions"), ("privacy", "/m/privacy"))
    )  # fmt: skip
    js = "".join(f"const {k} = {_js(v)};\n" for k, v in (consts or {}).items())
    return (
        phone_head(f"Helmi: {title}", lang)
        + f"<h1>{title}</h1>{body}<nav>{nav}</nav>"
        + (
            f"<script>\nconst $ = (id) => document.getElementById(id);\n{js}{script}</script>"
            if script
            else ""
        )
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
  if (r.ok) location.reload();
}; });
"""


def _lang_row(lang: str) -> str:
    """F21-1: the language switch at the bottom of P1; each name is in its own tongue."""
    pick = " · ".join(
        f"<b>{n}</b>" if code == lang else f'<a href="#" data-lang="{code}">{n}</a>'
        for code, n in (("ru", "Русский"), ("en", "English"))
    )
    return f'<p class="dim">{TEXT[lang]["lang_label"]}: {pick}</p>'


def main_page(
    lang: str, tg: bool, google: bool, facts: int = 0, tiles: list[dict[str, Any]] | None = None
) -> str:
    """P1. ``tiles`` is GET /m/api/agents (AgentTile[]); each row has its own pause switch."""
    x = TEXT[lang]
    status = (
        f'<p><a href="/m/connections">{x["tg"]} {_dot(tg)} · {x["google"]} {_dot(google)}</a></p>'
    )
    if not tg:  # first run: three steps instead of the list
        steps = (
            f'<a class="card" href="/m/telegram">{x["step1"]}</a>'
            f'<a class="card" href="/google/start">{x["step2"]}</a>'
            f'<span class="card">{x["step3"]}</span>'
        )
        return _doc(lang, x["agents"], status + steps + _lang_row(lang), _LANG_JS)
    rows = "".join(
        f'<div class="card row"><a class="grow" href="/m/agents/{quote(str(t["id"]), safe="")}">'
        f'<span class="glyph">{glyph(str(t["icon_key"]))}</span> <b>{escape(str(t["name"]))}</b>'
        f'<br><small class="dim">{x["paused"] if t.get("paused") else escape(str(t["line"]))}'
        f"</small></a>"
        + (  # its runs have no per-agent pause: no switch that would flip back
            f'<small class="dim">{x["no_pause"]}</small>'
            if t["id"] == "errands"
            else f'<input type="checkbox" class="pause" data-id="{escape(str(t["id"]))}" '
            f'aria-label="{x["pause_one"]}"{"" if t.get("paused") else " checked"}>'
        )
        + "</div>"
        for t in tiles or []
    )
    body = (
        status
        + (rows or f'<p class="dim">{x["agents_none"]}</p>')
        + f'<a class="card" href="/m/agents/new"><b>{x["new_agent"]}</b></a>'
        + _soon(lang, x["templates"], info=False)
        + f'<a class="card row" href="/m/memory"><span>{x["mem_recent"]}</span>'
        + (f'<span class="ok">{facts}</span>' if facts else "")
        + "</a>"
        + _lang_row(lang)
    )
    return _doc(lang, x["agents"], body, (_PAUSE_JS if rows else "") + _LANG_JS)


_MEM_JS = """
document.querySelectorAll("[data-fact]").forEach((card) => {
  card.querySelectorAll("button").forEach((b) => { b.onclick = async () => {
    const r = await fetch("/m/api/facts/" + card.dataset.fact + "/" + b.dataset.do,
      {method: "POST"});
    if (r.ok) card.remove(); else $("e").textContent = ERR;
  }; });
});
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
    """Keys for the user's other AIs (MCP): the key itself appears once, in the answer of
    «Create a key»; the list holds only names."""
    url = f"<code>{escape(mcp_url)}/mcp</code>" if mcp_url else x["ai_nourl"]
    return (
        f'<h2>{x["ai_h"]}</h2><p class="dim">{x["ai_lead"]}</p>'
        f'<p>{x["ai_url"]}: {url}</p><p class="dim">{x["ai_how"]}</p>'
        f'<div class="row"><input id="lbl" type="text" maxlength="40" style="flex:1;min-width:0" '
        f'placeholder="{x["ai_label"]}">'
        f'<button id="mk" style="width:auto;white-space:nowrap">{x["ai_create"]}</button></div>'
        f'<p class="dim">{x["ai_once"]}</p><pre id="made" class="pre" hidden></pre>'
        f'<button id="cp" class="ghost" hidden>{x["ai_copy"]}</button> '
        f'<small id="cpd" class="ok" hidden>{x["ai_copied"]}</small><div id="keys"></div>'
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
    if google:
        tree = "".join(
            f'<div class="card row"><span>{x["sec_" + s]}</span>'
            + (f'<span class="dim">{n}</span>' if n is not None else "")
            + "</div>"
            for s, n in counts.items()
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
        tree = f'<a class="card" href="/google/start"><b>{x["mem_connect"]}</b></a>'
        link = ""
    link += _ai_block(x, mcp_url)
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
        + '<p id="e" class="dim"></p>'
    )
    return _doc(
        lang, x["kb"], body,
        (_MEM_JS if facts else "") + (_FILES_JS if google else "") + _KEYS_JS,
        {"ERR": x["mem_err"], "NONE": x["files_none"], "KEYS_NONE": x["ai_none"],
         "REVOKE": x["ai_revoke"], "LANG": lang, "USED": x["ai_used"], "UNUSED": x["ai_unused"]},
    )  # fmt: skip


def connections_page(lang: str, tg: bool, google: bool, excluded: int) -> str:
    x = TEXT[lang]
    g_state = (
        f'<span class="ok">{_dot(True)} {x["on"]}</span>'
        if google
        else f'<a href="/google/start"><b>{x["connect"]}</b></a>'
    )
    body = (
        f"<h2>{x['main_h']}</h2>"
        f'<a class="card row" href="/m/telegram"><span>{x["tg"]}<br><small class="dim">'
        f"{x['excl_count'].format(n=excluded)}</small></span>"
        f'<span class="{"ok" if tg else "dim"}">{_dot(tg)} {x["on" if tg else "off"]}</span></a>'
        f'<div class="card row"><span>{x["google"]}<br><small class="dim">{x["google_sub"]}'
        f"</small></span>{g_state}</div>"
        f"<h2>{x['more_h']}</h2>"
        + "".join(_soon(lang, x[k]) for k in ("web", "gmail", "notion", "mcp"))
    )  # no web-search tool in nod/agent yet, so it is «soon» like the rest (F15-1)
    return _doc(lang, x["connections"], body)


_TG_JS = """
const form = $("pw");
async function tick() {
  const s = await (await fetch("/m/api/telegram/state")).json();
  if (s.state === "connected") { location.reload(); return; }
  form.hidden = s.state !== "password";
  if (s.state === "login" || s.state === "password") setTimeout(tick, 2000);
}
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
  if (r.status === 204) location.reload(); else $("e").textContent = PW_BAD;
};
tick();
"""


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
            f'<form id="pw" hidden><p>{x["pw_prompt"]}</p>'
            f'<input id="p" type="password" autocomplete="off" required>'
            f"<button>{x['pw_send']}</button></form>"
        )
    body += '<p id="e" class="dim"></p>'
    consts = {"NO_TG": x["no_tg"], "PW_BAD": x["pw_bad"]}
    return _doc(lang, x["tg"], body, "" if connected else _TG_JS, consts)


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
  const r = await fetch("/m/api/chats?q=" + encodeURIComponent(q.value));
  list.replaceChildren();
  msg.textContent = r.ok ? "" : OFF;
  if (!r.ok) return;
  for (const c of await r.json()) {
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
    consts = {"OFF": x["excl_off"], "ERR": x["excl_err"], "READS": x["reads"]}
    return _doc(lang, x["exclusions"], body, _EXCL_JS, consts)


_ERASE_JS = """
$("erase").onclick = async () => {
  if (!confirm(ASK)) return;
  const r = await fetch("/m/api/open-texts", {method: "POST"});
  if (!r.ok) { $("erase-msg").textContent = ERR; return; }
  location.reload();
};
"""


def privacy_page(lang: str, open_texts: int) -> str:
    x = TEXT[lang]
    body = "".join(
        f'<div class="card"><b>{x[k + "_h"]}</b><br>{x[k]}</div>'
        for k in ("p_read", "p_goes", "p_not", "p_off")
    )
    body += (
        f'<div class="card"><span id="open-n">{x["p_open"].format(n=open_texts)}</span> · '
        f'<button class="danger" id="erase">{x["p_erase"]}</button>'
        '<p id="erase-msg" class="dim"></p></div>'
    )
    consts = {"ASK": x["p_erase_ask"], "ERR": x["p_erase_err"]}
    return _doc(lang, x["privacy"], body, _ERASE_JS, consts)
