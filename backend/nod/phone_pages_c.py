# ruff: noqa: RUF001  # Cyrillic texts and the arrows of the chain
"""Stage C phone pages: F24 «Share an agent» (Share, Import) and F23 «Chain of an errand» (Chain).
Layout, texts and colours follow design/Share|Import|Chain.dc.html; every value comes from data
(the recipe, the agent, the chain), and everything that came from a user or a model is escaped here
and written by the page JS only through textContent. Pure functions: phone.py reads and passes."""

from datetime import datetime
from html import escape
from typing import Any
from urllib.parse import quote

from nod.pages import phone_head
from nod.phone_pages import (
    _ICON_OK,  # pyright: ignore[reportPrivateUsage]
    _ONB_CSS,  # pyright: ignore[reportPrivateUsage]
    _js,  # pyright: ignore[reportPrivateUsage]
    back_link,
    glyph,
    nav_html,
)
from nod.phone_text import TEXT

_T = {
    "en": {
        "share_h": "Share an agent",
        "share_lead": "A friend gets the same agent. Your chats and memory are not passed on.",
        "recipe": "Agent recipe",
        "gives": "SHARED",
        "keeps": "NOT SHARED",
        "g1": "Name and icon",
        "g2": "Instruction",
        "g3": "Rules",
        "g4": "Glasses view",
        "k1": "Your chats",
        "k2": "Memory",
        "k3": "Exceptions",
        "k4": "History",
        "copy": "Copy",
        "copied": "Copied",
        "send": "Send to a friend in Telegram",
        "soon": "Agent catalog — coming soon",
        "err": "Could not make the link. Try again.",
        "back": "Back",
        "imp_from": "Someone shared an agent with you",
        "imp_full": "FULL INSTRUCTION",
        "imp_safe": "The agent sends nothing without your tap",
        "imp_where": "WHERE IT WORKS FOR YOU",
        "imp_all": "All personal chats",
        "imp_pick": "Pick chats",
        "imp_add": "Add to Helmi",
        "imp_not": "Not now",
        "imp_login": "Open this page from the link the Helmi bot sent you to add the agent.",
        "imp_nochats": "Chats appear here once Telegram is connected.",
        "imp_err": "Could not add the agent. Try again.",
        "imp_glasses": "Opened on the glasses: confirm there.",
        "imp_trial": "Trial run, last 48 h: {n}",
        "imp_empty": "No trial run: no messages in your allowed chats in the last 48 hours.",
        "imp_noruns": "The trial run did not work. Is Telegram connected?",
        "imp_create": "Create",
        "imp_taken": "You already have an agent with this name.",
        "imp_net": "No connection. Check the internet and try again.",
        "imp_need_trial": "Run the trial first.",
        "imp_run_trial": "Run the trial",
        "imp_ai_off": "The AI is off: there is no key.",
        "imp_tg_off": "Telegram is not connected, so the trial cannot run.",
        "gone": "This agent link no longer works.",
        "chain_for": "Errand chain",
        "chain_n": "{n} agents passed the errand on",
        "chain_one": "One agent handled it",
        "chain_gone": "This chain is not found.",
        "chain_check": "Receipt",
        "chain_glasses": "How the chain looks on the glasses",
    },
    "ru": {
        "share_h": "Поделиться агентом",
        "share_lead": "Друг получит такого же агента. Твои чаты и память не передаются.",
        "recipe": "Рецепт агента",
        "gives": "ПЕРЕДАЁТСЯ",
        "keeps": "НЕ ПЕРЕДАЁТСЯ",
        "g1": "Имя и иконка",
        "g2": "Инструкция",
        "g3": "Правила",
        "g4": "Вид в очках",
        "k1": "Твои чаты",
        "k2": "Память",
        "k3": "Исключения",
        "k4": "История",
        "copy": "Копировать",
        "copied": "Скопировано",
        "send": "Отправить другу в Telegram",
        "soon": "Каталог агентов — скоро",
        "err": "Не получилось сделать ссылку. Повтори.",
        "back": "Назад",
        "imp_from": "Тебе поделились агентом",
        "imp_full": "ИНСТРУКЦИЯ ЦЕЛИКОМ",
        "imp_safe": "Без твоего тапа агент ничего не отправит",
        "imp_where": "ГДЕ ЕМУ РАБОТАТЬ У ТЕБЯ",
        "imp_all": "Все личные чаты",
        "imp_pick": "Выбрать отдельные чаты",
        "imp_add": "Добавить в Helmi",
        "imp_not": "Не сейчас",
        "imp_login": "Открой эту страницу по ссылке от бота Helmi, чтобы добавить агента.",
        "imp_nochats": "Чаты появятся здесь, когда подключён Telegram.",
        "imp_err": "Не получилось добавить агента. Повтори.",
        "imp_glasses": "Открыл на очках: подтверди там.",
        "imp_trial": "Пробный прогон за 48 ч: {n}",
        "imp_empty": "Прогона нет: за 48 часов в разрешённых чатах нет сообщений.",
        "imp_noruns": "Пробный прогон не получился. Telegram подключён?",
        "imp_create": "Создать",
        "imp_taken": "У тебя уже есть агент с таким именем.",
        "imp_net": "Нет связи. Проверь интернет и повтори.",
        "imp_need_trial": "Сначала пробный прогон.",
        "imp_run_trial": "Сделать пробный прогон",
        "imp_ai_off": "ИИ выключен: нет ключа.",
        "imp_tg_off": "Telegram не подключён, прогон не сделать.",
        "gone": "Эта ссылка на агента больше не работает.",
        "chain_for": "Цепочка дела",
        "chain_n": "Агентов, передавших дело: {n}",
        "chain_one": "Дело вёл один агент",
        "chain_gone": "Такой цепочки нет.",
        "chain_check": "Чек",
        "chain_glasses": "Так цепочка видна в очках",
    },
}

_CSS = """
.a-ava{width:56px;height:56px;border-radius:16px;background:#0F2A18;border:1px solid #1F5A33;
display:flex;align-items:center;justify-content:center;font-size:26px;color:#3DDC6A;flex-shrink:0}
.a-ava img{width:44px;height:44px;image-rendering:pixelated}
.a-head{display:flex;gap:14px;align-items:center;margin-top:12px}
.onb .a-head h1{margin:0;font-size:26px}
.a-card{background:#151917;border:1px solid #23302A;border-radius:18px;padding:16px;margin-top:18px}
.a-card .t{font-weight:700;font-size:17px}.a-card .s{font-size:12.5px;color:#9AA39E}
.a-txt{background:#151917;border-radius:14px;padding:13px 14px;font-size:14px;line-height:1.5;
white-space:pre-wrap;overflow-wrap:anywhere}
.a-card .a-txt{background:none;padding:12px 0 0;color:#D6DBD8}
.a-grid{margin-top:14px;display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
.a-grid div{background:#101C14;border-radius:14px;padding:12px;font-size:13.5px;line-height:1.6}
.a-grid div+div{background:#151917;color:#C9CFCB}
.a-grid b{display:block;font-size:12px;font-weight:400;letter-spacing:.04em;color:#8FD7A5}
.a-grid div+div b{color:#9AA39E}
.a-link{margin-top:14px;display:flex;gap:10px;align-items:center;background:#151917;
border-radius:12px;padding:12px 14px;font-size:13.5px;color:#C9CFCB}
.a-link span{flex:1;font-family:ui-monospace,Menlo,monospace;overflow-wrap:anywhere}
.a-link button{width:auto;margin:0;background:none;border:0;color:#3DDC6A;font-weight:600;
padding:0}
.a-sw{display:flex;justify-content:space-between;align-items:center;gap:10px}
.a-chats{display:flex;flex-direction:column;gap:6px;margin-top:8px}
.a-chats label{display:flex;gap:10px;align-items:center;background:#151917;border-radius:12px;
padding:10px 14px;font-size:14px}
.a-chats input{width:auto;margin:0}
.a-err{color:#E5484D;font-size:13px;min-height:1.2em}
.c-ol{list-style:none;margin:20px 0 0;padding:0;display:flex;flex-direction:column}
.c-ol li{display:flex;gap:14px}
.c-n{width:30px;height:30px;border-radius:50%;background:#0F2A18;border:1.5px solid #3DDC6A;
display:flex;align-items:center;justify-content:center;font-size:13px;color:#3DDC6A;font-weight:700}
.c-ol li:last-child .c-n{background:#151917;border-color:#3A403C;color:#9AA39E}
.c-rail{display:flex;flex-direction:column;align-items:center}
.c-rail i{flex:1;width:2px;background:#1F5A33;margin:4px 0}
.c-b{padding-bottom:16px}.c-b b{display:block;font-size:15px}
.c-b span{display:block;font-size:13.5px;line-height:1.45;color:#A8B0AB;margin-top:2px;
overflow-wrap:anywhere}
.c-b small{display:block;font-size:12px;color:#6F7873;margin-top:4px}
.c-b em{display:inline-block;margin-top:6px;font-size:12.5px;font-style:normal;background:#151917;
border-radius:8px;padding:4px 8px}
"""


def _doc(lang: str, title: str, body: str, consts: dict[str, Any], script: str = "") -> str:
    js = "".join(f"const {k} = {_js(v)};\n" for k, v in consts.items())
    return (
        phone_head(f"Helmi: {escape(title)}", lang)  # title may be another user's recipe name
        + f'<style>{_ONB_CSS}{_CSS}</style><div class="onb">{body}{nav_html(lang, "/m")}</div>'
        + (
            f"<script>\nconst $ = (id) => document.getElementById(id);\n{js}{script}</script>"
            if script
            else ""
        )
        + "</body></html>\n"
    )


def _ava(persona: dict[str, Any] | None, icon_key: str) -> str:
    a: dict[str, Any] = (persona or {}).get("avatar") or {}
    if a.get("kind") == "hero" and a.get("key"):
        img = f'<img src="/m/characters/{quote(str(a["key"]))}.png" alt="">'
        return f'<span class="a-ava">{img}</span>'
    return f'<span class="a-ava" aria-hidden="true">{glyph(icon_key)}</span>'


def _hm(at: Any) -> str:
    try:
        return datetime.fromisoformat(str(at)).strftime("%H:%M")
    except ValueError:
        return ""


# ── F24 Share ─────────────────────────────────────────────────────────────────────────────────
_SHARE_JS = """
(async () => {
  try {
    const u = "/m/api/agents/" + encodeURIComponent(AGENT) + "/share";
    const r = await fetch(u, {method: "POST"});
    if (!r.ok) throw 0;
    const d = await r.json();
    $("link").textContent = d.link;
    $("send").href = "https://t.me/share/url?url=" + encodeURIComponent(d.link);
    $("send").hidden = false;
    $("copy").onclick = async () => {
      try {
        await navigator.clipboard.writeText(d.link); $("copy").textContent = X.copied;
      } catch {}
    };
  } catch { $("e").textContent = X.err; }
})();
"""


def share_page(lang: str, agent: dict[str, Any]) -> str:
    """P-Share. ``agent`` is GET /m/api/agents/{id}; the code and link come from the share POST
    (the page opens it by itself, so opening the page is what makes the recipe)."""
    x = _T[lang]
    spec: dict[str, Any] = agent["spec"]
    gives = "<br>".join(x[k] for k in ("g1", "g2", "g3", "g4"))
    keeps = "<br>".join(x[k] for k in ("k1", "k2", "k3", "k4"))
    ava = _ava(agent.get("persona"), agent["icon_key"])
    name = escape(spec["name"])
    body = (
        f"{back_link(lang, '/m/agents/' + quote(str(agent['id']), safe=''))}"
        f'<h1>{x["share_h"]}</h1><p class="o-lead">{x["share_lead"]}</p>'
        f'<div class="a-card"><div class="a-head" style="margin:0">{ava}'
        f'<span><span class="t">{name}</span><br><span class="s">{x["recipe"]}</span>'
        f'</span></div><div class="a-txt">{escape(spec["instruction"])}</div></div>'
        f'<div class="a-grid"><div><b>{x["gives"]}</b>{gives}</div>'
        f"<div><b>{x['keeps']}</b>{keeps}</div></div>"
        f'<div class="a-link"><span id="link">…</span>'
        f'<button id="copy" type="button">{x["copy"]}</button></div>'
        '<p id="e" class="a-err"></p><div class="o-grow"></div>'
        f'<a id="send" class="o-btn" target="_blank" rel="noopener" hidden>{x["send"]}</a>'
        f'<p class="o-lead" style="text-align:center;font-size:12.5px">{x["soon"]}</p>'
    )
    return _doc(lang, x["share_h"], body, {"AGENT": agent["id"], "X": x}, _SHARE_JS)


# ── F24 Import ────────────────────────────────────────────────────────────────────────────────
_IMPORT_JS = """
const call = (url, body) => fetch(url, {method: "POST", headers: {"Content-Type": "application/json"},
  body: JSON.stringify(body)}).catch(() => null);  // null = no connection
const code = async (r) => { try { const d = (await r.clone().json()).detail; return typeof d === "string" ? d : ""; } catch (e) { return ""; } };
const WHY = {"name is taken": X.imp_taken, trial_required: X.imp_need_trial, ai_off: X.imp_ai_off,
  telegram_off: X.imp_tg_off};  // by the "detail" code, never by the status: every 409 is not "taken"
const why = async (r) => (r ? WHY[await code(r)] || X.imp_err : X.imp_net);
const mkText = $("mk")?.textContent;
let pick = false;
const chats = $("chats");
function mode(p) {
  pick = p;
  $("m_all").classList.toggle("sel", !p); $("m_pick").classList.toggle("sel", p);
  chats.hidden = !p;
}
$("m_all").onclick = () => mode(false);
$("m_pick").onclick = async () => {
  mode(true);
  if (chats.childElementCount) return;
  const r = await fetch("/m/api/chats");
  const rows = r.ok ? await r.json() : [];
  if (!rows.length) { chats.textContent = X.imp_nochats; return; }
  for (const c of rows) {
    const l = document.createElement("label"), i = document.createElement("input"),
          t = document.createElement("span");
    i.type = "checkbox"; i.value = c.chat_id; t.textContent = c.title;
    l.append(i, t); chats.append(l);
  }
};
if ($("add")) $("add").onclick = async () => {
  const ids = pick ? [...chats.querySelectorAll("input:checked")].map((i) => i.value) : [];
  const scope = pick && ids.length ? {kind: "chats", chat_ids: ids} : {kind: "all_private"};
  const r = await call("/m/api/recipes/" + encodeURIComponent(CODE) + "/import", {scope});
  if (!r || !r.ok) { $("e").textContent = await why(r); return; }
  const j = await r.json();
  $("add").hidden = true; $("e").textContent = "";
  const t = j.trial ? X.imp_trial.replace("{n}", j.trial.count)
    : j.trial_error === "empty" ? X.imp_empty : X.imp_noruns;
  $("res").textContent = (j.glasses ? X.imp_glasses + " " : "") + t;
  if (!j.trial || j.glasses) return;
  $("mk").hidden = false;
  let need = false;  // the create said "trial first": the next tap runs the trial, then creates
  $("mk").onclick = async () => {  // the glasses are off: the same create, which checks the trial
    if (need) {
      const t = await call("/m/api/agents/factory/trial", {spec: j.spec});
      if (!t || !t.ok) { $("e").textContent = await why(t); return; }
      need = false; $("mk").textContent = mkText;
    }
    const c = await call("/m/api/agents/factory/create", {spec: j.spec, persona: j.persona});
    if (c && c.ok) { location.href = "/m/agents/" + encodeURIComponent((await c.json()).id) + "?new=1"; return; }
    $("e").textContent = await why(c);
    if (c && !c.ok && (await code(c)) === "trial_required") { need = true; $("mk").textContent = X.imp_run_trial; }
  };
};
"""  # noqa: E501


def import_page(lang: str, code: str, recipe: dict[str, Any] | None, signed_in: bool) -> str:
    """P-Import. ``recipe`` is the public GET /m/api/recipes/{code}; None = no such code. Without
    a phone session the recipe can be read but not added: the way in is the bot's link."""
    x = _T[lang]
    if recipe is None:
        return _doc(
            lang, x["imp_from"], f"{back_link(lang, '/m', 'home_link')}<h1>{x['gone']}</h1>", {}
        )
    act = (
        f'<button id="add" class="o-btn" type="button" style="border:0;cursor:pointer">'
        f'{x["imp_add"]}</button><a class="o-ghost" href="/m">{x["imp_not"]}</a>'
        if signed_in
        else f'<p class="o-lead">{x["imp_login"]}</p>'
    )
    body = (
        f"{back_link(lang, '/m', 'home_link')}"
        f'<p class="o-lead" style="margin:0;font-size:13px">{x["imp_from"]}</p>'
        f'<div class="a-head">{_ava(recipe.get("persona"), recipe["icon_key"])}'
        f"<h1>{escape(recipe['name'])}</h1></div>"
        f'<p class="o-cap">{x["imp_full"]}</p>'
        f'<div class="a-txt">{escape(recipe["instruction"])}</div>'
        f'<div class="o-note">{_ICON_OK}{x["imp_safe"]}</div>'
        f'<p class="o-cap">{x["imp_where"]}</p><div class="o-list" style="margin-top:0;gap:8px">'
        f'<button id="m_all" type="button" class="o-item sel">{x["imp_all"]}</button>'
        f'<button id="m_pick" type="button" class="o-item">{x["imp_pick"]}</button></div>'
        '<div id="chats" class="a-chats" hidden></div>'
        '<p id="res" class="o-lead"></p><p id="e" class="a-err"></p>'
        f'<button id="mk" class="o-btn" type="button" hidden style="border:0;cursor:pointer">'
        f'{x["imp_create"]}</button><div class="o-grow"></div>{act}'
    )
    return _doc(lang, recipe["name"], body, {"CODE": code, "X": x}, _IMPORT_JS)


# ── F23 Chain ─────────────────────────────────────────────────────────────────────────────────
def chain_page(
    lang: str, chain: dict[str, Any] | None, title: str = "", receipts: dict[str, str] | None = None
) -> str:
    """P-Chain over GET /m/api/chains/{id}: one row per step with the agent, what it did and the
    receipt (text from the receipt store, passed in by id). None = unknown chain."""
    x = _T[lang]
    if chain is None:
        gone = f"{back_link(lang, '/m', 'home_link')}<h1>{x['chain_gone']}</h1>"
        return _doc(lang, x["chain_for"], gone, {})
    steps: list[dict[str, Any]] = chain["steps"]
    texts = receipts or {}
    last = len(steps) - 1
    rows = ""
    for i, st in enumerate(steps):
        chip = ""
        if (rid := st.get("receipt_id")) and rid in texts:
            chip = f"<em>{x['chain_check']}: {escape(texts[rid])}</em>"
        line = "" if i == last else "<i></i>"
        rail = f'<span class="c-rail"><span class="c-n">{st["n"]}</span>{line}</span>'
        rows += (
            f'<li>{rail}<span class="c-b"><b>{escape(st["name"])}</b>'
            f"<span>{escape(st['did'])}</span><small>{_hm(st['at'])}</small>{chip}</span></li>"
        )
    names = " → ".join(escape(s["name"]) for s in steps)
    sub = x["chain_n"].format(n=len(steps)) if len(steps) > 1 else x["chain_one"]
    if not steps:
        sub = TEXT[lang]["chain_none"]  # no steps: not «one agent handled it»
    glass = (
        f'<p class="o-cap">{x["chain_glasses"]}</p><div class="o-glass">'
        f'<div>{escape(steps[last]["name"])}</div><div class="dim">{names}</div>'
        f"<div>{escape(steps[last]['did'])}</div></div>"
        if steps
        else ""
    )
    body = (
        f"{back_link(lang, '/m', 'home_link')}"
        f'<h1 style="font-size:24px">{escape(title) or x["chain_for"]}</h1>'
        f'<p class="o-lead" style="margin-top:6px;font-size:14px">{sub}</p>'
        f'<ol class="c-ol">{rows}</ol>{glass}'
    )
    return _doc(lang, x["chain_for"], body, {})
