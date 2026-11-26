"""HTML of the agent pages (phone-ux-v2 P2 «new agent» chat, P3 «agent inside»). Pure functions of
data (AgentDetail from GET /m/api/agents/{id}); everything that comes from a model or the user is
escaped here, and the page JS only writes it through textContent."""

from html import escape
from typing import Any

from nod.phone_pages import _doc, glyph  # pyright: ignore[reportPrivateUsage]
from nod.phone_text import TEXT

SECTIONS = ("about", "style", "people", "projects", "agents")
MODES = ("compact", "cards", "prompter")

_NEW_JS = """
const J = {"Content-Type": "application/json"}, out = $("out"), chat = $("chat");
let spec = null;
const ROWS = [["where", ["scope", "triggers"]], ["does", ["instruction", "allowed_actions"]],
  ["calls", ["when_to_call"]]];
function bubble(cls, text) {
  const d = document.createElement("div"); d.className = "bubble " + cls; d.textContent = text;
  chat.append(d); return d;
}
function scopeText(s) {
  if (s.kind === "all_private") return SC.all;
  if (s.kind === "chats") return (s.chat_labels || []).concat(s.chat_names).join(", ") || SC.chats;
  return s.topic;
}
function setV(k, text) {
  const row = out.querySelector('[data-k="' + k + '"]');
  row.querySelector(".v").textContent = text; row.querySelector(".tag").hidden = true;
}
function field(k) {
  if (k === "where") {
    const sel = document.createElement("select"), inp = document.createElement("input");
    for (const [v, t] of [["all_private", SC.all], ["chats", SC.chats], ["topic", SC.topic]])
      sel.append(new Option(t, v));
    sel.value = spec.scope.kind;
    inp.value = spec.scope.kind === "chats"
      ? (spec.scope.chat_labels || []).concat(spec.scope.chat_names).join(", ") : spec.scope.topic;
    const sync = () => { inp.hidden = sel.value === "all_private";
      inp.placeholder = sel.value === "chats" ? SC.chats_ph : SC.topic_ph; };
    sel.onchange = sync; sync();
    return [[sel, inp], () => {
      const v = inp.value.trim();
      spec.scope = {kind: sel.value, chat_ids: [], topic: sel.value === "topic" ? v.slice(0, 60) : "",
        chat_names: sel.value === "chats" ? v.split(",").map((n) => n.trim()).filter(Boolean) : []};
      setV("where", scopeText(spec.scope));
    }];
  }
  const long = k === "does", el = document.createElement(long ? "textarea" : "input");
  const key = long ? "instruction" : "when_to_call";
  el.value = spec[key];
  return [[el], () => { spec[key] = el.value.trim(); setV(k, spec[key]); }];
}
function anketa(d) {
  const node = $("an").content.cloneNode(true);
  node.querySelectorAll("[data-k]").forEach((row) => {
    const k = row.dataset.k, keys = ROWS.find((r) => r[0] === k)[1];
    row.querySelector(".v").textContent = d.understood[k];
    row.querySelector(".tag").hidden = !keys.some((a) => d.assumed.includes(a));
    const form = row.querySelector(".form");
    row.querySelector(".ed").onclick = (e) => {
      e.preventDefault();
      const [els, save] = field(k), ok = document.createElement("button");
      ok.textContent = SAVE; ok.onclick = () => { save(); form.replaceChildren(); };
      form.replaceChildren(...els, ok);
    };
  });
  return node;
}
function question(q) {
  const box = bubble("bot", q.text);
  const done = () => box.querySelectorAll("button").forEach((b) => { b.disabled = true; });
  for (const o of q.options.slice(0, 3)) {
    const b = document.createElement("button"); b.className = "ghost"; b.textContent = o.label;
    b.onclick = () => {
      if (o.scope) { spec.scope = o.scope; setV("where", scopeText(o.scope)); }
      if (o.display_mode) spec.display_mode = o.display_mode;
      if (o.when_to_call) { spec.when_to_call = o.when_to_call; setV("calls", o.when_to_call); }
      done();
    };
    box.append(b);
  }
  const skip = document.createElement("button"); skip.className = "ghost"; skip.textContent = SKIP;
  skip.onclick = done; box.append(skip);
}
function show(d) {
  spec = d.spec; out.replaceChildren(); out.append(anketa(d));
  d.questions.slice(0, 2).forEach(question);
  const go = document.createElement("button"); go.textContent = CREATE.split("{name}").join(spec.name);
  go.onclick = async () => {
    go.disabled = true;
    const r = await fetch("/m/api/agents", {method: "POST", headers: J, body: JSON.stringify({spec})});
    if (r.status === 201) { location.href = "/m/agents/" + encodeURIComponent((await r.json()).id) + "?new=1"; return; }
    go.disabled = false; bubble("bot", r.status === 409 ? E.taken : r.status === 422 ? E.create : E.gen);
  };
  out.append(go);
}
$("f").onsubmit = async (e) => {
  e.preventDefault();
  const text = $("t").value.trim(); if (!text) return;
  $("t").value = ""; bubble("me", text); const wait = bubble("bot", THINK);
  const r = await fetch("/m/api/agents/draft", {method: "POST", headers: J, body: JSON.stringify({text})});
  wait.remove();
  if (!r.ok) { bubble("bot", r.status === 503 ? E.off : r.status === 502 ? E.ai : E.gen); return; }
  show(await r.json());
};
"""  # noqa: E501


def new_agent_page(lang: str) -> str:
    """P2. The anketa rows are a <template> (labels live in HTML); the draft fills them in."""
    x = TEXT[lang]
    row = (
        '<div class="card an" data-k="{k}"><b>{label}</b> <small class="tag ok" hidden>'
        f'{x["assumed"]}</small><br><span class="v"></span> '
        f'<a href="#" class="ed">{x["edit"]}</a><div class="form"></div></div>'
    )
    tpl = (
        "".join(row.format(k=k, label=x["an_" + k]) for k in ("where", "does", "calls"))
        + f'<div class="card an"><b>{x["an_never"]}</b><br>'
        f'<span class="v dim">{x["an_never_v"]}</span></div>'
    )
    body = (
        f'<div id="chat"><div class="bubble bot">{x["p2_ask"]}</div></div>'
        f'<template id="an">{tpl}</template><div id="out"></div>'
        f'<form id="f"><textarea id="t" rows="3" placeholder="{x["p2_ph"]}"></textarea>'
        f"<button>{x['p2_send']}</button></form>"
    )
    consts = {
        "SC": {"all": x["scope_all"], "chats": x["scope_chats"], "topic": x["scope_topic"],
               "chats_ph": x["scope_chats_ph"], "topic_ph": x["scope_topic_ph"]},
        "E": {"off": x["err_ai_off"], "ai": x["err_ai"], "create": x["err_create"],
              "taken": x["err_taken"], "gen": x["err_gen"]},
        "SAVE": x["save"], "SKIP": x["skip"], "CREATE": x["create"], "THINK": x["p2_think"],
    }  # fmt: skip
    return _doc(lang, x["new_agent"].lstrip("+ "), body, _NEW_JS, consts)


_AGENT_JS = """
const J = {"Content-Type": "application/json"}, A = "/m/api/agents/" + encodeURIComponent(ID);
async function call(method, url, body) {
  const r = await fetch(url, {method, headers: J, body: body === undefined ? undefined : JSON.stringify(body)});
  if (!r.ok) $("e").textContent = ERR;
  return r.ok ? r : null;
}
const patch = async (b) => { if (await call("PATCH", A, b)) location.reload(); };
const rules = () => [...document.querySelectorAll("[data-rule]")].map((e) => e.dataset.rule);
const show = (id, on) => { $(id).hidden = !on; };
setTimeout(() => { const t = $("toast"); if (t) t.remove(); }, 4000);
// dates come in UTC ISO; show them in the browser's time zone and the page language
document.querySelectorAll("time[datetime]").forEach((t) => { t.textContent = new Date(t.dateTime)
  .toLocaleString(document.documentElement.lang, {day: "numeric", month: "short", hour: "2-digit", minute: "2-digit"}); });
$("iedit").onclick = () => { show("iform", true); show("ibox", false); };
$("icancel").onclick = () => { show("iform", false); show("ibox", true); };
$("isave").onclick = () => patch({instruction: $("ita").value.trim()});
document.querySelectorAll("[data-del]").forEach((b) => { b.onclick = () => patch({rules: rules().filter((_, i) => i !== +b.dataset.del)}); });
$("radd").onclick = () => { const v = $("rin").value.trim(); if (v) patch({rules: [...rules(), v]}); };
document.querySelectorAll("[data-mode]").forEach((b) => { b.onclick = () => patch({display_mode: b.dataset.mode}); });
document.querySelectorAll("[data-sec]").forEach((b) => {
  b.onchange = () => patch({access: [...document.querySelectorAll("[data-sec]:checked")].map((e) => e.dataset.sec)});
});
document.querySelectorAll("[data-back]").forEach((b) => { b.onclick = async () => {
  if (await call("POST", A + "/rollback/" + encodeURIComponent(b.dataset.back))) location.reload();
}; });
if ($("pz")) $("pz").onchange = () => patch({paused: $("pz").checked});
const del = $("del");
if (del) {
  del.onclick = () => { show("delq", true); del.hidden = true; };
  $("delno").onclick = () => { show("delq", false); del.hidden = false; };
  $("delyes").onclick = async () => { if (await call("DELETE", A)) location.href = "/m"; };
}
"""  # noqa: E501


def _scope_text(x: dict[str, str], scope: dict[str, Any]) -> str:
    if scope["kind"] == "chats":
        names = [str(n) for n in [*scope.get("chat_labels", []), *scope.get("chat_names", [])]]
        return ", ".join(names) if names else x["scope_chats"]
    return str(scope.get("topic", "")) if scope["kind"] == "topic" else x["scope_all"]


def agent_page(lang: str, d: dict[str, Any], new: bool = False) -> str:
    """P3 from an AgentDetail. Edits go through the PATCH/POST of the page JS; the page reloads."""
    x = TEXT[lang]
    spec: dict[str, Any] = d["spec"]
    custom = d["kind"] == "custom"
    mode = spec["display_mode"] if spec["display_mode"] in MODES else "cards"
    state = x["paused"] if d["paused"] else x["ag_on"] if d["enabled"] else x["ag_off"]
    sub = " · ".join((state, x.get("via_" + str(d["created_via"]), "")))
    rules = "".join(
        f'<li class="card row" data-rule="{escape(r)}"><span>{escape(r)}</span>'
        f'<button class="ghost small" data-del="{i}">{x["rule_del"]}</button></li>'
        for i, r in enumerate(spec["rules"])
    )
    hist = "".join(
        f'<div class="card"><b>«{escape(h["summary"])}»</b><br>'
        f'<small class="dim"><time datetime="{escape(str(h["at"]))}"></time> · '
        f"{x['src_' + str(h['source'])]}</small>"
        f'<button class="ghost" data-back="{escape(h["id"])}">{x["rollback"]}</button></div>'
        for h in d["history"]
    )
    errands = "".join(
        f'<div class="card"><b>{escape(i["title"])}</b><br><small class="dim">'
        f"{x['st_' + str(i['state'])]} · <time datetime=\"{escape(str(i['updated_at']))}\"></time>"
        "</small></div>"
        for i in d.get("recent_items", [])
    )
    seg = "".join(
        f'<button class="seg{" on" if m == mode else ""}" data-mode="{m}" '
        f'aria-pressed="{str(m == mode).lower()}">{x["mode_" + m]}</button>'
        for m in MODES
    )
    locked = d["id"] == "inbox"  # «about» stays closed to the inbox agent (privacy)
    access = "".join(
        f'<label class="card row"><span>{x["sec_" + s]}</span><input type="checkbox" '
        f'data-sec="{s}"'
        + (" disabled" if locked and s == "about" else " checked" if s in spec["access"] else "")
        + "></label>"
        for s in SECTIONS
    )
    when = " · ".join(x["trg_" + t] for t in spec["triggers"])
    instr = escape(spec["instruction"])
    body = (
        (f'<div id="toast" class="toast">{x["toast_new"]}</div>' if new else "")
        + f'<p><span class="glyph">{glyph(str(d["icon_key"]))}</span> '
        f'<span class="dim">{escape(sub)}</span></p>'
        f'<h2>{x["h_behave"]}</h2><div id="ibox" class="card"><p class="pre">'
        f'{instr or x["instr_empty"]}</p><button class="ghost" id="iedit">{x["change"]}</button>'
        f'</div><div id="iform" hidden><textarea id="ita" rows="8">{instr}</textarea>'
        f'<button id="isave">{x["save"]}</button>'
        f'<button class="ghost" id="icancel">{x["cancel"]}</button></div>'
        f'<h2>{x["h_rules"]}</h2><ul class="plain">{rules}</ul>'
        f'<input id="rin" type="text" maxlength="120" placeholder="{x["rule_ph"]}">'
        f'<button class="ghost" id="radd">{x["rule_add"]}</button>'
        f"<h2>{x['h_hist']}</h2>"
        + (hist or f'<p class="dim">{x["hist_none"]}</p>')
        + f"<h2>{x['h_items']}</h2>"
        + (errands or f'<p class="dim">{x["items_none"]}</p>')
        + f'<h2>{x["h_look"]}</h2><div class="segs">{seg}</div>'
        f'<div class="preview pre">{escape(x["pv_" + mode])}</div>'
        f"<h2>{x['h_access']}</h2>{access}"
        f"<h2>{x['h_where']}</h2><p>{escape(_scope_text(x, spec['scope']))}</p>"
        f"<h2>{x['h_when']}</h2><p>{escape(when)}</p>"
        + (
            f'<p class="dim">{x["no_pause"]}</p>'
            if d["id"] == "errands"
            else f'<label class="card row"><span>{x["pause"]}</span><input type="checkbox" id="pz"'
            f"{' checked' if d['paused'] else ''}></label>"
        )
        + (
            f'<button class="danger" id="del">{x["delete"]}</button><div id="delq" hidden>'
            f'<p>{x["del_ask"]}</p><button class="danger" id="delyes">{x["del_yes"]}</button>'
            f'<button class="ghost" id="delno">{x["cancel"]}</button></div>'
            if custom
            else ""
        )
        + '<p id="e" class="dim"></p>'
    )
    return _doc(lang, escape(d["name"]), body, _AGENT_JS, {"ID": d["id"], "ERR": x["err_gen"]})
