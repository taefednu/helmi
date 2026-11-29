# ruff: noqa: RUF001  # the back arrow
"""HTML of the agent pages (phone-ux-v2 P2 «new agent» chat, P3 «agent inside»). Pure functions of
data (AgentDetail from GET /m/api/agents/{id}); everything that comes from a model or the user is
escaped here, and the page JS only writes it through textContent."""

from html import escape
from typing import Any
from urllib.parse import quote

from nod.phone_pages import _HEROES, _doc, char_img, character_of  # pyright: ignore[reportPrivateUsage]
from nod.phone_text import TEXT

SECTIONS = ("about", "style", "people", "projects", "agents")
MODES = ("compact", "cards", "prompter")
_CLAMP_AT = 140  # longer instructions fold to four lines on the page

_NEW_JS = """
const J = {"Content-Type": "application/json"}, stage = $("stage");
const F = "/m/api/agents/factory/";
let spec = null, persona = null, draft = null, answers = [], trialOk = false, busy = false, run = 0;
let FOLDERS = [], folder = null;
fetch("/m/api/folders").then((r) => r.json()).then((d) => { FOLDERS = d; }).catch(() => {});
let main = null, trialBox = null, errLine = null;
const ROWS = [["where", ["scope", "triggers"]], ["does", ["instruction", "allowed_actions"]],
  ["calls", ["when_to_call"]], ["rules", ["rules"]]];
const NET = new Response(JSON.stringify({detail: "net"}), {status: 599});  // fetch failed: no connection
const post = (url, body) => fetch(F + url, {method: "POST", headers: J, body: JSON.stringify(body)})
  .catch(() => NET.clone());
// The words come from the "detail" code of the answer, never from the status: a 409 is not always "taken".
const codeOf = async (r) => { try { return (await r.clone().json()).detail; } catch (e) { return ""; } };
const why = async (r) => E[await codeOf(r)] || E.gen;
const el = (tag, cls, text) => {
  const e = document.createElement(tag); if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text; return e;
};
const fmt = (s, o) => Object.entries(o).reduce((t, [k, v]) => t.split("{" + k + "}").join(v), s);
const screen = (...nodes) => { stage.replaceChildren(...nodes); scrollTo(0, 0); };
const soon = () => draft.soon ? [el("p", "dim", SOON)] : [];
function problem(text, label, again) {
  const b = el("button", "wz-main", label); b.onclick = again;
  screen(el("h1", "", text), b);
}
function scopeText(s) {
  if (s.kind === "all_private") return SC.all;
  if (s.kind === "folder") return fmt(SC.folder_is, {title: s.folder_title});
  if (s.kind === "chats") return (s.chat_labels || []).concat(s.chat_names).join(", ") || SC.chats;
  return s.topic;
}
function setV(k, text) {
  const row = stage.querySelector('[data-k="' + k + '"]');
  row.querySelector(".v").textContent = text; row.querySelector(".tag").hidden = true;
}
function field(k) {
  if (k === "where") {
    const sel = document.createElement("select"), inp = document.createElement("input");
    for (const [v, t] of [["all_private", SC.all], ["chats", SC.chats], ["topic", SC.topic]])
      sel.append(new Option(t, v));
    for (const f of FOLDERS) sel.append(new Option(SC.folder + ": " + f.title, "f" + f.id));
    sel.value = spec.scope.kind === "folder" ? "f" + spec.scope.folder_id : spec.scope.kind;
    inp.value = spec.scope.kind === "chats"
      ? (spec.scope.chat_labels || []).concat(spec.scope.chat_names).join(", ") : spec.scope.topic;
    const sync = () => { inp.hidden = sel.value === "all_private" || sel.value[0] === "f";
      inp.placeholder = sel.value === "chats" ? SC.chats_ph : SC.topic_ph; };
    sel.onchange = sync; sync();
    return [[sel, inp], () => {
      const v = inp.value.trim(), fo = FOLDERS.find((f) => "f" + f.id === sel.value);
      if (fo) {
        spec.scope = {kind: "folder", chat_ids: [], chat_names: [], topic: "", folder_id: fo.id, folder_title: fo.title};
        return setV("where", scopeText(spec.scope));
      }
      spec.scope = {kind: sel.value, chat_ids: [], topic: sel.value === "topic" ? v.slice(0, 60) : "",
        chat_names: sel.value === "chats" ? v.split(",").map((n) => n.trim()).filter(Boolean) : []};
      setV("where", scopeText(spec.scope));
    }];
  }
  const long = k === "does", e = document.createElement(long ? "textarea" : "input");
  const key = long ? "instruction" : "when_to_call";
  e.value = spec[key];
  return [[e], () => { spec[key] = e.value.trim(); setV(k, spec[key]); }];
}
// The phone shows the whole text; fin.understood is cut to the glasses' 46 characters.
function shown(k, understood) {
  if (k === "rules") return spec.rules.join("; ") || RULES_NONE;
  if (k === "does") return spec.instruction || understood;
  if (k === "calls") return spec.when_to_call || understood;
  return understood;
}
function anketa(fin) {
  const node = $("an").content.cloneNode(true);
  node.querySelectorAll("[data-k]").forEach((row) => {
    const k = row.dataset.k, keys = ROWS.find((r) => r[0] === k)[1];
    row.querySelector(".v").textContent = shown(k, fin.understood[k]);
    row.querySelector(".tag").hidden = !keys.some((a) => fin.assumed.includes(a));
    const form = row.querySelector(".form"), ed = row.querySelector(".ed");
    if (k === "rules") { ed.hidden = true; return; }
    ed.onclick = (e) => {
      e.preventDefault();
      const [els, save] = field(k), ok = document.createElement("button");
      ok.textContent = SAVE; ok.onclick = () => { save(); form.replaceChildren(); trial(); };
      form.replaceChildren(...els, ok);
    };
  });
  return node;
}
function ask(i) {
  const n = draft.questions.length, q = draft.questions[i];
  if (!q) return finish();
  const bar = el("div", "wz-bar"), opts = el("div", "wz-opts");
  for (let k = 0; k < n; k++) bar.append(el("i", k <= i ? "on" : ""));
  const pick = (v) => { answers.push(v); ask(i + 1); };
  q.options.slice(0, 3).forEach((o, k) => {
    const b = el("button", "wz-opt", o.label); b.onclick = () => pick(k); opts.append(b);
  });
  if (q.slot === "where") for (const f of FOLDERS) {  // the zone question offers the user's folders
    const b = el("button", "wz-opt", fmt(SC.folder_is, {title: f.title}));
    b.onclick = () => { folder = f; pick(null); }; opts.append(b);
  }
  const skip = el("button", "wz-skip", SKIP); skip.onclick = () => pick(null);
  const dock = el("div", "wz-dock"); dock.append(skip);
  if (i < n - 1) {  // the rest keeps its defaults
    const enough = el("button", "wz-skip", ENOUGH); enough.onclick = finish; dock.append(enough);
  }
  const nodes = [bar, el("p", "wz-step", fmt(QN, {i: i + 1, total: n})), el("h1", "", q.text), opts, dock];
  if (i === 0) nodes.push(...soon());
  screen(...nodes);
}
function times(n) {
  return TIMES[new Intl.PluralRules(document.documentElement.lang).select(n)] || TIMES.other;
}
async function finish() {
  screen(el("h1", "", THINK));
  const r = await post("finish", {draft, answers});
  if (!r.ok) { problem(await why(r), RETRY, finish); return; }
  const fin = await r.json();
  spec = fin.spec;
  if (folder) {  // same scope as the «Where» picker; the zone is no longer a guess
    spec.scope = {kind: "folder", chat_ids: [], chat_names: [], topic: "", folder_id: folder.id, folder_title: folder.title};
    fin.assumed = fin.assumed.filter((a) => a !== "scope" && a !== "triggers");
    fin.understood.where = scopeText(spec.scope);
  }
  main = el("button", "wz-main"); errLine = el("p", "wz-e"); trialBox = el("div", "wz-card trial");
  main.onclick = create;
  const dock = el("div", "wz-dock"); dock.append(main, errLine);
  screen(el("h1", "", GOT), ...soon(), anketa(fin), trialBox, look(), dock);
  trial();
}
function sync() {
  main.textContent = trialOk || busy ? CREATE.split("{name}").join(spec.name) : TR.again;
  main.disabled = busy;
}
async function trial() {
  const my = ++run; busy = true; trialOk = false; errLine.textContent = ""; sync();
  trialBox.replaceChildren(el("b", "", TR.h), el("p", "", TR.run));
  const r = await post("trial", {spec}), body = [];
  if (my !== run) return;  // a newer run (after an edit) owns the box
  if (r.ok) {
    const res = await r.json(); trialOk = true;
    body.push(el("p", "", res.count ? fmt(TR.t, {count: res.count, w: times(res.count)}) : TR.none));
    for (const e of res.examples) {
      const p = el("p"), c = el("b", "", e.chat); p.append(c, " " + e.text); body.push(p);
    }
  } else {
    body.push(el("p", "", E[await codeOf(r)] || TR.err), el("p", "dim", TR.block));
  }
  body.push(el("small", "dim", TR.note));
  trialBox.replaceChildren(el("b", "", TR.h), ...body);
  busy = false; sync();
}
async function create() {
  if (!trialOk) { trial(); return; }
  busy = true; sync(); errLine.textContent = "";
  const r = await post("create", {spec, persona});
  if (r.status === 201) { go("/m/agents/" + encodeURIComponent((await r.json()).id) + "?new=1"); return; }
  const detail = await codeOf(r);
  busy = false; trialOk = detail !== "trial_required" && detail !== "empty"; sync();
  errLine.textContent = await why(r);
  if (detail === "trial_required") trial();
}
function look() {
  const box = el("div", "wz-card"), who = el("p"), pic = el("span");
  const other = el("button", "ghost small", CH.other), segs = el("div", "segs"), marks = [];
  segs.style.marginTop = "10px";
  const show = () => {
    const a = persona.avatar, key = a.kind === "hero" && HERO[a.key] ? a.key : "rookie";
    const img = el("img", "ch"); img.src = "/m/characters/" + key + ".png?size=96";
    img.width = img.height = 96; img.alt = ""; pic.replaceChildren(img);
    who.textContent = (LANG === "ru" ? persona.name_ru : persona.name_en) + " · " + HERO[key];
  };
  other.onclick = async () => {
    const r = await post("persona", {persona});
    if (r.ok) { persona = await r.json(); show(); } else errLine.textContent = await why(r);
  };
  for (const [k, label] of Object.entries(CH.tempers)) {
    const b = el("button", "seg", label);
    const mark = () => { b.classList.toggle("on", persona.temper === k); b.setAttribute("aria-pressed", String(persona.temper === k)); };
    b.onclick = () => { persona.temper = k; marks.forEach((f) => f()); };
    marks.push(mark); mark(); segs.append(b);
  }
  const side = el("div"); side.style.flex = "1";
  const h = el("div", "wz-k"); h.append(el("span", "", CH.h));
  who.className = "wz-v"; side.append(h, who, other);
  const row = el("div", "wz-look"); row.append(pic, side); show();
  box.append(row, el("div", "wz-k", CH.temper), segs, el("small", "dim", CH.note));
  return box;
}
$("f").onsubmit = async (e) => {
  e.preventDefault();
  const text = $("t").value.trim(), btn = $("f").querySelector("button"), fe = $("fe");
  if (!text) return;
  fe.hidden = true; btn.disabled = true; btn.textContent = THINK;
  const r = await post("start", {text});
  btn.disabled = false; btn.textContent = SEND;
  if (!r.ok) { fe.textContent = await why(r); fe.hidden = false; return; }  // the text stays
  draft = await r.json(); persona = draft.persona; answers = []; spec = draft.spec;
  $("s0").hidden = true; ask(0);
};
"""  # noqa: E501


def new_agent_page(lang: str) -> str:
    """P2: one screen at a time (describe, questions one by one, then «Got it» with the trial
    run and one «Create»). The anketa rows are a <template>; the draft fills them in."""
    x = TEXT[lang]
    row = (
        '<div class="wz-row an" data-k="{k}"><div class="wz-k">'
        f'<span>{{label}} <small class="tag" hidden>{x["assumed"]}</small></span>'
        f'<a href="#" class="ed">{x["edit"]}</a></div>'
        '<div class="wz-v v"></div><div class="form"></div></div>'
    )
    tpl = (  # one card, rows split by lines; «Never» is fixed by the product, so it has no edit
        '<div class="wz-card wz-rows">'
        + "".join(row.format(k=k, label=x["an_" + k]) for k in ("where", "does", "calls", "rules"))
        + f'<div class="wz-row"><div class="wz-k"><span>{x["an_never"]}</span></div>'
        f'<div class="wz-v">{x["an_never_v"]}</div></div></div>'
    )
    body = (
        '<div class="wz"><div id="s0">'
        f'<h1>{x["p2_ask"]}</h1><p class="wz-cap">{x["onb4_ex_h"]}</p>'
        f'<div class="bubble me">{x["onb4_ex"]}</div>'
        f'<form id="f"><textarea id="t" rows="4" placeholder="{x["p2_ph"]}"></textarea>'
        f'<p id="fe" class="wz-e" hidden></p><button class="wz-main">{x["p2_send"]}</button></form>'
        f'</div><div id="stage"></div></div><template id="an">{tpl}</template>'
    )
    consts = {
        "SC": {"all": x["scope_all"], "chats": x["scope_chats"], "topic": x["scope_topic"],
               "folder": x["scope_folder"], "folder_is": x["scope_folder_is"],
               "chats_ph": x["scope_chats_ph"], "topic_ph": x["scope_topic_ph"]},
        "E": {"ai_off": x["err_ai_off"], "ai_error": x["err_ai"], "net": x["err_net"],
              "telegram_off": x["err_telegram_off"], "trial_required": x["err_trial_required"],
              "name is taken": x["err_taken"], "gen": x["err_gen"], "empty": x["p2_trial_empty"]},
        "SAVE": x["save"], "SKIP": x["skip"], "CREATE": x["create"], "THINK": x["p2_think"],
        "ENOUGH": x["p2_enough"], "SEND": x["p2_send"], "RETRY": x["p2_retry"], "GOT": x["p2_got"],
        "SOON": x["p2_soon"], "QN": x["p2_q_n"], "LANG": lang,
        "RULES_NONE": x["an_rules_none"],
        "TIMES": {k: x["times_" + k] for k in ("one", "few", "many", "other")},
        "TR": {"h": x["p2_trial_h"], "run": x["p2_trial_run"], "t": x["p2_trial_t"],
               "none": x["p2_trial_none"], "err": x["p2_trial_err"], "again": x["p2_trial_again"],
               "note": x["p2_trial_note"], "block": x["p2_trial_block"]},
        "HERO": {k: x["hero_" + k] for k in _HEROES},
        "CH": {"h": x["p2_char_h"], "other": x["p2_other"], "temper": x["p2_temper_h"],
               "note": x["p2_temper_note"],
               "tempers": {k: x["temper_" + k] for k in ("business", "friendly", "grumpy")}},
    }  # fmt: skip
    return _doc(lang, x["new_agent"].lstrip("+ "), body, _NEW_JS, consts, head="", here="/m")


_AGENT_JS = """
const J = {"Content-Type": "application/json"}, A = "/m/api/agents/" + encodeURIComponent(ID);
async function call(method, url, body) {
  const r = await fetch(url, {method, headers: J, body: body === undefined ? undefined : JSON.stringify(body)});
  if (!r.ok) $("e").textContent = ERR;
  return r.ok ? r : null;
}
const patch = async (b) => { if (await call("PATCH", A, b)) reload(); };
const rules = () => [...document.querySelectorAll("[data-rule]")].map((e) => e.dataset.rule);
const show = (id, on) => { $(id).hidden = !on; };
setTimeout(() => { const t = $("toast"); if (t) t.remove(); }, 4000);
// dates come in UTC ISO; show them in the browser's time zone and the page language
document.querySelectorAll("time[datetime]").forEach((t) => { t.textContent = new Date(t.dateTime)
  .toLocaleString(document.documentElement.lang, {day: "numeric", month: "short", hour: "2-digit", minute: "2-digit"}); });
$("iedit").onclick = () => { show("iform", true); show("ibox", false); };
$("icancel").onclick = () => { show("iform", false); show("ibox", true); };
if ($("imore")) $("imore").onclick = () => {
  const open = $("itext").classList.toggle("ag-clamp"); $("imore").textContent = open ? MORE : LESS;
};
$("isave").onclick = () => patch({instruction: $("ita").value.trim()});
document.querySelectorAll("[data-del]").forEach((b) => { b.onclick = () => patch({rules: rules().filter((_, i) => i !== +b.dataset.del)}); });
$("radd").onclick = () => { const v = $("rin").value.trim(); if (v) patch({rules: [...rules(), v]}); };
document.querySelectorAll("[data-mode]").forEach((b) => { b.onclick = () => patch({display_mode: b.dataset.mode}); });
document.querySelectorAll("[data-sec]").forEach((b) => {
  b.onchange = () => patch({access: [...document.querySelectorAll("[data-sec]:checked")].map((e) => e.dataset.sec)});
});
document.querySelectorAll("[data-back]").forEach((b) => { b.onclick = async () => {
  if (await call("POST", A + "/rollback/" + encodeURIComponent(b.dataset.back))) reload();
}; });
if ($("pz")) $("pz").onchange = () => patch({paused: !$("pz").checked});
const del = $("del");
if (del) {
  del.onclick = () => { show("delq", true); del.hidden = true; };
  $("delno").onclick = () => { show("delq", false); del.hidden = false; };
  $("delyes").onclick = async () => { if (await call("DELETE", A)) go("/m"); };
}
"""  # noqa: E501


_OTHER_JS = """
if ($("other")) $("other").onclick = async () => {  // F30: reroll through the factory, then store
  const r = await call("POST", "/m/api/agents/factory/persona", {persona: PERSONA});
  if (r) patch({persona: await r.json()});
};
"""


def _scope_text(x: dict[str, str], scope: dict[str, Any]) -> str:
    if scope["kind"] == "chats":
        names = [str(n) for n in [*scope.get("chat_labels", []), *scope.get("chat_names", [])]]
        return ", ".join(names) if names else x["scope_chats"]
    if scope["kind"] == "folder":
        return x["scope_folder_is"].format(title=scope.get("folder_title", ""))
    return str(scope.get("topic", "")) if scope["kind"] == "topic" else x["scope_all"]


def agent_page(lang: str, d: dict[str, Any], new: bool = False) -> str:
    """P3 from an AgentDetail. Edits go through the PATCH/POST of the page JS; the page reloads."""
    x = TEXT[lang]
    spec: dict[str, Any] = d["spec"]
    custom = d["kind"] == "custom"
    mode = spec["display_mode"] if spec["display_mode"] in MODES else "cards"
    state = x["paused"] if d["paused"] else x["ag_on"] if d["enabled"] else x["ag_off"]
    sub = " · ".join((state, x.get("via_" + str(d["created_via"]), "")))
    rules = (
        "".join(
            f'<li class="ag-it" data-rule="{escape(r)}"><span>{escape(r)}</span>'
            f'<button class="ghost small" data-del="{i}">{x["rule_del"]}</button></li>'
            for i, r in enumerate(spec["rules"])
        )
        or f'<li class="ag-it dim">{x["rules_none"]}</li>'
    )
    hist = "".join(
        f'<div class="ag-it"><span><b>«{escape(h["summary"])}»</b><br>'
        f'<small class="dim"><time datetime="{escape(str(h["at"]))}"></time> · '
        f"{x['src_' + str(h['source'])]}</small></span>"
        f'<button class="ghost small" data-back="{escape(h["id"])}">{x["rollback"]}</button></div>'
        for h in d["history"]
    )
    errands = "".join(
        f'<div class="ag-it"><span><b>{escape(i["title"])}</b><br><small class="dim">'
        f'{x["st_" + str(i["state"])]} · <time datetime="{escape(str(i["updated_at"]))}"></time>'
        "</small></span></div>"
        for i in d.get("recent_items", [])
    )

    def fold(fid: str, label: str, n: int, inner: str) -> str:
        return (
            f'<details class="ag-f" id="{fid}"><summary><span>{label}</span>'
            f'<span class="dim">{n}<i class="ag-chev">›</i></span></summary>'
            f'<div class="ag-fb">{inner}</div></details>'
        )

    folds = (
        fold(
            "g1",
            x["h_rules"],
            len(spec["rules"]),
            f'<ul class="plain">{rules}</ul><div class="ag-add">'
            f'<input id="rin" type="text" maxlength="120" placeholder="{x["rule_ph"]}">'
            f'<button class="ghost" id="radd">{x["rule_add"]}</button></div>',
        )
        + fold(
            "g2",
            x["h_hist"],
            len(d["history"]),
            hist or f'<p class="dim ag-it">{x["hist_none"]}</p>',
        )
        + fold(
            "g3",
            x["h_items"],
            len(d.get("recent_items", [])),
            errands or f'<p class="dim ag-it">{x["items_none"]}</p>',
        )
    )
    seg = "".join(
        f'<button class="seg{" on" if m == mode else ""}" data-mode="{m}" '
        f'aria-pressed="{str(m == mode).lower()}">{x["mode_" + m]}</button>'
        for m in MODES
    )
    locked = d["id"] == "inbox"  # «about» stays closed to the inbox agent (privacy)
    access = "".join(
        f'<label class="ag-r"><span>{x["sec_" + s]}</span><input type="checkbox" '
        f'data-sec="{s}"'
        + (" disabled" if locked and s == "about" else " checked" if s in spec["access"] else "")
        + "></label>"
        for s in SECTIONS
    )
    # nothing fires an agent on a schedule or a command (only the errands agent takes commands)
    when = " · ".join(
        x["trg_" + t]
        + (f" ({x['soon']})" if t != "message" and (t, d["id"]) != ("command", "errands") else "")
        for t in spec["triggers"]
    )
    instr = escape(spec["instruction"])
    long = len(spec["instruction"]) > _CLAMP_AT
    clamp = " ag-clamp" if long else ""
    pause = (
        f'<p class="dim">{x["no_pause"]}</p>'
        if d["id"] == "errands"
        else f'<label class="ag-r"><span>{x["ag_active"]}</span><input type="checkbox" id="pz"'
        f"{'' if d['paused'] else ' checked'}></label>"
    )
    body = (
        (f'<div id="toast" class="toast">{x["toast_new"]}</div>' if new else "")
        + f'<h2>{x["h_behave"]}</h2><div id="ibox" class="card"><p class="pre{clamp}"'
        f' id="itext">{instr or x["instr_empty"]}</p><div class="ag-acts">'
        f'<button class="lnk" id="iedit">{x["change"]}</button>'
        + (f'<button class="lnk dim" id="imore">{x["more"]}</button>' if long else "")
        + f'</div></div><div id="iform" hidden><textarea id="ita" rows="8">{instr}</textarea>'
        f'<button id="isave">{x["save"]}</button>'
        f'<button class="ghost" id="icancel">{x["cancel"]}</button></div>'
        f'<div class="ag-g">{folds}</div>'
        f'<h2>{x["h_look"]}</h2><div class="segs">{seg}</div>'
        f'<div class="preview pre">{escape(x["pv_" + mode])}</div>'
        f'<p class="dim ag-note">{x["pv_note"]}</p>'
        f'<h2>{x["h_access"]}</h2><div class="ag-g" id="acc">{access}</div>'
        f'<div class="ag-g"><div class="ag-r"><span><small class="dim">{x["h_where"]}</small><br>'
        f"{escape(_scope_text(x, spec['scope']))}</span></div>"
        f'<div class="ag-r"><span><small class="dim">{x["h_when"]}</small><br>{escape(when)}</span>'
        f'</div></div><div class="ag-g">{pause}</div>'
        + (
            f'<button class="ag-del" id="del">{x["delete"]}</button><div id="delq" hidden>'
            f'<p>{x["del_ask"]}</p><button class="danger" id="delyes">{x["del_yes"]}</button>'
            f'<button class="ghost" id="delno">{x["cancel"]}</button></div>'
            if custom
            else ""
        )
        + '<p id="e" class="dim"></p>'
    )
    persona: dict[str, Any] | None = d.get("persona")
    name = escape(d["name"])
    other = f'<button class="ghost small" id="other">{x["p2_other"]}</button>' if persona else ""
    face = character_of(str(d["id"]), str(d["icon_key"]), persona)
    head = (
        f'<div class="top"><a href="/m">‹ {x["ag_back"]}</a>'
        f'<a class="share" href="/m/share/{quote(str(d["id"]), safe="")}">{x["ag_share"]}</a></div>'
        f'<div class="hero">{char_img(face, name, 128)}'
        f'<div><h1>{name}</h1><small><i class="hm-dot{" off" if d["paused"] else ""}"></i>'
        f"{escape(sub)}</small>{other}</div></div>"
    )
    consts = {
        "ID": d["id"],
        "ERR": x["err_gen"],
        "PERSONA": persona,
        "MORE": x["more"],
        "LESS": x["less"],
    }
    return _doc(lang, name, body, _AGENT_JS + _OTHER_JS, consts, head, back=None, here="/m")
