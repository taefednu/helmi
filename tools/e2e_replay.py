"""Demo path end to end: glasses plugin (simulator) <-> backend in NOD_MODE=replay.

Starts the backend (port 8799, temp DB), vite (5142) and the simulator (automation 9942), walks
the scenario and checks GET /api/queue and /api/status after every step. Frames: tools/out/e2e/.
Scenario: `--scenario cp-1|demo|<path>` or env NOD_REPLAY_SCENARIO (default demo = spec.md §7;
cp-1 = roadmap CP1: series -> card -> send -> undo -> send, photo card, counter in IDLE;
cp-2 = demo steps 1-3 of spec-v2 §4, file cp-2.<--lang>.jsonl, default en;
cp-3 = cp-2 plus step 4, the Sam deck promise; cp-4 = cp-3 plus step 5, agent by voice + edit;
cp-5 = cp-4 plus step 6, the phone: P1 -> "Clients" -> P3 -> P6 in Playwright (tools/phone_e2e.cjs;
node_modules with playwright: env NOD_E2E_NODE_MODULES, default ~/projects/bobr/node_modules;
none -> "SKIP step 6 ... NOT RUN", only real failures exit non-zero)).
Run: `uv run --directory tools python e2e_replay.py --scenario cp-1` (outside the sandbox: the
simulator and vite need ports and a display). demo ends with the backend killed (OFFLINE) and
restarted (IDLE again). Everything it started is killed at the end, also on failure.
`--restart` (any scenario file): F2-10, reloads the plugin page twice, frames in
glasses/e2e/__screens__/F2-10-*.png.
Exit 0 = every step ok, 1 = a step failed.
"""

import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
from PIL import Image

from sim_flow import Flow, console_problems, simulator
from sim_smoke import stop

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(__file__).resolve().parent / "out" / "e2e"
API_PORT, VITE_PORT, SIM_PORT = 8799, 5142, 9942
API = f"http://127.0.0.1:{API_PORT}"
HOLD_S = 1.5  # long press before release (the plugin ignores a very short hold)
STEP_TIMEOUT = 25.0  # replay delays, scaled by --time-scale
# Console noise caused by killing the backend on purpose (browser logs a failed WebSocket)
OFFLINE_NOISE = ("WebSocket", "ERR_CONNECTION", "Failed to fetch")


def spawn(cmd: list[str], env: dict[str, str], cwd: Path) -> subprocess.Popen[bytes]:
    return subprocess.Popen(
        cmd, cwd=cwd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=True,
    )  # fmt: skip


def wait_http(url: str, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            httpx.get(url, timeout=2)
            return True
        except httpx.HTTPError:
            time.sleep(0.3)
    return False


class Run:
    def __init__(self, f: Flow, scale: float) -> None:
        self.f, self.scale = f, scale
        self.api = httpx.Client(base_url=API, timeout=10)
        self.pending: tuple[threading.Thread, list[int], str]

    def state(self) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        return self.api.get("/api/status").json(), self.api.get("/api/queue").json()

    def until(
        self,
        name: str,
        ok: Callable[[dict[str, Any], list[dict[str, Any]]], bool],
        extra_s: float = 0.0,
    ) -> None:
        """Wait for the backend state; report with the last state seen. `extra_s`: undo window."""
        deadline = time.monotonic() + STEP_TIMEOUT * max(self.scale, 0.2) + extra_s
        while True:
            st, q = self.state()
            if ok(st, q) or time.monotonic() > deadline:
                break
            time.sleep(0.3)
        pend = [c["from"] for c in q if c["status"] == "pending"]
        self.f.report(
            f"api: {name}",
            ok(st, q),
            f"waiting={st['waiting']} done_today={st['done_today']} pending={pend}",
        )

    def approve(
        self, name: str, ok: Callable[[dict[str, Any], list[dict[str, Any]]], bool]
    ) -> None:
        """Tap: SENDING (undo window), then the send. The window is the card's own `undo_ms`.
        S2' (decision 27.11): a tap on a short draft approves at once. A draft over 3 lines
        (`card.long`) opens "Show whole" on the first tap, each next tap turns a page and the tap
        on the last page approves (spec-v2 §0.3: never sent unseen), so the loop keeps tapping.
        Skipping is the "Later" action of the always-active menu (sim_flow.skip_card)."""
        left: list[int] = []
        for _ in range(10):
            self.f.send("click")
            self.f.settle(quiet_s=0.5)
            left = [c["undo_ms"] for c in self.state()[1] if c["status"] == "approved"]
            if left:
                break
        self.f.frame(f"sending_{name}", expect_change=False)  # the change is checked via the API
        self.f.report(f"api: {name} is approved with undo_ms", bool(left), f"undo_ms={left}")
        self.until(f"{name} sent after the window", ok, extra_s=max(left, default=0) / 1000)

    def inject(self, chat: str, **body: str) -> None:
        """POST /api/dev/inject in a thread: it answers only after the card, THINKING is shown."""
        out: list[int] = []
        t = threading.Thread(
            target=lambda: out.append(
                httpx.post(
                    f"{API}/api/dev/inject", json={"chat": chat, **body}, timeout=60
                ).status_code
            )
        )
        t.start()
        self.pending = (t, out, str(body))

    def inject_done(self) -> None:
        t, out, what = self.pending
        t.join(30)
        self.f.report(f"inject {what}", out == [202], f"HTTP {out}")

    def screen_after(self, name: str, timeout: float = 4.0, settle: bool = True) -> None:
        """Wait for the glasses frame to change (and to stop changing), save it; it must differ."""
        before = self.f.prev
        changed = self.f.wait_change(timeout)
        if settle:
            self.f.settle(quiet_s=1.0)
        raw = self.f.frame(name, expect_change=False)
        self.f.report(f"{name} differs from the previous screen", changed and raw != before)


def walk(r: Run, restart_backend: Callable[[], None], kill_backend: Callable[[], None]) -> None:
    f = r.f
    time.sleep(2)  # hello + queue fetch
    f.frame("idle_start")
    r.until("idle, 0 waiting", lambda st, q: st["waiting"] == 0 and st["done_today"] == 0)

    r.inject("100200300", text="встретимся в четверг в 3?")  # Sam
    f.wait_change(10)
    f.frame("thinking_sam")
    r.inject_done()
    r.until("Sam card pending", lambda st, q: st["waiting"] == 1)
    r.screen_after("card_sam")
    r.approve("sam", lambda st, q: st["done_today"] == 1 and st["waiting"] == 0)
    r.screen_after("done_sam", settle=False)  # DONE, before it goes back to IDLE
    r.screen_after("idle_after_sam", timeout=8)

    r.inject("200100", voice_fixture="rustam-voice")
    f.wait_change(10)
    f.frame("thinking_rustam")
    r.inject_done()
    r.until("Rustam card pending", lambda st, q: st["waiting"] == 1)
    r.screen_after("card_rustam")
    r.approve("rustam", lambda st, q: st["done_today"] == 2 and st["waiting"] == 0)
    r.screen_after("done_rustam", settle=False)
    r.screen_after("idle_after_rustam", timeout=8)

    f.send("long_press")
    f.frame("listening")
    time.sleep(HOLD_S)
    f.send("long_press_release")
    f.frame("thinking_command")
    r.until("2 command cards pending", lambda st, q: st["waiting"] == 2)
    r.screen_after("cards_command")
    for i in (1, 2):
        r.approve(f"command_{i}", lambda st, q, i=i: st["done_today"] == 2 + i)
        r.screen_after(f"done_command_{i}", settle=i == 1)  # 1st: DONE settles into the 2nd card
    r.until("end: 0 waiting, 4 done", lambda st, q: st["waiting"] == 0 and st["done_today"] == 4)
    r.screen_after("idle_end", timeout=8)

    bad = console_problems(f, {})
    f.report("console has no errors or warnings", not bad, "; ".join(bad))

    kill_backend()
    time.sleep(3)
    f.frame("offline")
    restart_backend()
    r.api = httpx.Client(base_url=API, timeout=10)
    time.sleep(18)  # reconnect backoff caps at NET.reconnectMaxMs (15 s)
    f.frame("idle_reconnected")
    f.report("api: backend back in replay mode", r.state()[0]["mode"] == "replay")
    entries = f.client.get("/api/console").json().get("entries", [])
    bad = [
        f"{e['level']}: {str(e['message'])[:100]}"
        for e in entries
        if e.get("level") in ("error", "warn")
        and not any(n in str(e["message"]) for n in OFFLINE_NOISE)
    ]
    f.report("console after restart: only expected offline noise", not bad, "; ".join(bad))


def walk_cp2(r: Run, lang: str, left: int = 0) -> None:
    """R1: demo path steps 1-3 (spec-v2 §4). Navigation (tile order, one tap per screen) follows
    the S1/S6/S8 screens and is NOT yet verified against the simulator; the API checks are exact."""
    f = r.f
    time.sleep(2)
    f.frame("home_tiles")
    text = "are we still on for Thursday at 3?"
    if lang == "ru":
        text = "встречаемся в четверг в 15:00?"
    r.inject("100200300", text=text)  # step 1: the bot message is recorded, not sent
    r.inject_done()
    r.until(
        "Sam card pending",
        lambda st, q: any(c["from"] == "Sam" and c["status"] == "pending" for c in q),
    )
    f.send("click")  # step 2: Inbox tile -> Sam card
    r.screen_after("inbox_card_sam")
    f.send("down")  # L8: a swipe moves the frame to "Say it differently", no double tap needed
    f.frame("inbox_card_sam_frame_moved")
    f.send("up")  # back on "Send": the tap below approves
    f.settle(quiet_s=0.5)
    r.approve("sam", lambda st, q: st["done_today"] == 1)
    r.screen_after("receipt_sam", settle=False)
    f.settle(quiet_s=1.0)  # after the receipt Inbox shows its empty list (S6)
    f.send("double_click")  # back to the tiles
    f.settle(quiet_s=1.0)
    f.send("down")  # step 3: Errands tile (2nd) -> its list (S6) -> Alina item (S7) -> card
    f.send("click")
    r.screen_after("errands_list")
    f.send("click")
    r.screen_after("errands_item_alina")
    f.send("click")  # S7 tap opens the errand card (the send itself is a second tap)
    r.screen_after("errands_card_alina")
    r.approve("alina", lambda st, q: st["done_today"] == 2 and st["waiting"] == left)
    r.screen_after("receipt_alina", settle=False)
    bad = console_problems(f, {})
    f.report("console has no errors or warnings", not bad, "; ".join(bad))


def walk_cp3(r: Run, lang: str) -> None:
    """Steps 1-3 as cp-2, then step 4: the promise item (Errands -> Sam deck -> card -> send)."""
    walk_cp2(r, lang, left=1)  # cp-3 seeds the deck card: it waits through steps 1-3
    f = r.f
    f.settle(quiet_s=2.0)  # DONE leaves by itself (TIMERS.doneMs) to the Errands list
    f.send("double_click")  # list -> tiles (one more would quit the app)
    f.settle(quiet_s=1.0)
    f.settle(quiet_s=1.0)
    f.frame("home_tiles_deck", expect_change=False)  # the cursor stays on the Errands tile
    f.send("click")
    r.screen_after("errands_list_deck")  # the needs_you deck item sorts above the done Alina one
    f.send("click")
    r.screen_after("errands_item_deck")
    f.send("click")  # S7 tap opens the card with the file link
    r.screen_after("errands_card_deck")
    # /api/queue has active cards only; the fake adapter is in-process: one send = one more done
    r.approve("deck", lambda st, q: st["done_today"] == 3 and st["waiting"] == 0 and q == [])
    r.screen_after("receipt_deck", settle=False)
    bad = console_problems(f, {})
    f.report("console has no errors or warnings", not bad, "; ".join(bad))


def walk_cp4(r: Run, lang: str) -> None:
    """Steps 1-4 as cp-3, then step 5: hold on the tiles -> "make an agent..." -> S11 -> tap ->
    the tile appears with a task already in it -> hold inside it "no apologies" -> S12, the same
    card drafted again. In replay the hold sends audio with context and the backend answers with
    the recorded text (PCM is ignored), so the real hold is driven, not a dev endpoint."""
    walk_cp3(r, lang)
    f = r.f
    apology = "Sorry" if lang == "en" else "Извините"

    def landing(q: list[dict[str, Any]]) -> dict[str, Any] | None:
        return next((c for c in q if c["id"] == "card-clients-landing"), None)

    f.settle(quiet_s=2.0)  # DONE leaves by itself to the Errands list
    f.send("double_click")  # list -> tiles
    f.settle(quiet_s=1.0)
    f.frame("home_tiles_step5", expect_change=False)
    r.until("api: no Clients card yet", lambda st, q: landing(q) is None)
    f.send("long_press")  # hold on the main screen = create an agent
    f.frame("listening_new_agent")
    time.sleep(HOLD_S)
    f.send("long_press_release")
    r.screen_after("new_agent_understood")  # S11 "Понял так"
    f.send("click")  # tap = create
    r.until("api: Clients card under the new agent", lambda st, q: landing(q) is not None)
    first = landing(r.state()[1]) or {}
    f.report(
        "api: draft has the apology and sent nothing",
        apology in first.get("preview", "") and first.get("status") == "pending",
        f"status={first.get('status')}",
    )
    r.screen_after("agent_created", settle=False)
    f.settle(quiet_s=4.5)  # created (TIMERS.createdMs 3.5 s) -> tiles, cursor back on Inbox
    f.send("down")  # Errands
    f.settle(quiet_s=0.5)
    f.send("down")  # the new tile is third
    f.settle(quiet_s=1.0)
    f.frame("home_tiles_clients", expect_change=False)
    f.send("click")
    r.screen_after("clients_list")  # S6: the task is already there
    f.send("long_press")  # hold inside the agent = edit it
    f.frame("listening_edit_agent")
    time.sleep(HOLD_S)
    f.send("long_press_release")
    r.until(
        "api: same card re-drafted without the apology",
        lambda st, q: (
            (c := landing(q)) is not None
            and c["status"] == "pending"
            and c["version"] > first.get("version", 0)
            and apology not in c["preview"]
        ),
    )
    r.screen_after("remembered")  # S12 "Запомнил" + the toast line
    f.settle(quiet_s=3.5)  # S12 (TIMERS.rememberedMs 2.5 s), then back to the agent list
    f.send("click")  # S7
    f.settle(quiet_s=1.0)
    f.send("click")  # the card with the new text
    r.screen_after("clients_card_redrafted")
    bad = console_problems(f, {})
    f.report("console has no errors or warnings", not bad, "; ".join(bad))


def walk_cp5(r: Run, lang: str, scen: Path) -> None:
    """Steps 1-5 as cp-4, then step 6 on the phone: sign in by the one-time link, P1 -> the agent
    -> P3 (the edit, history, view) -> P6 (the deck in the knowledge base). Needs Playwright."""
    walk_cp4(r, lang)
    f = r.f
    raw = os.environ.get("NOD_E2E_NODE_MODULES", "")  # a node_modules folder that has playwright
    modules = Path(raw)
    if not raw or shutil.which("node") is None or not (modules / "playwright").is_dir():
        f.skip("step 6 phone", "NOT RUN: set NOD_E2E_NODE_MODULES (node_modules with playwright)")
        return
    recs = [json.loads(x) for x in scen.read_text(encoding="utf-8").splitlines()[1:] if x.strip()]
    draft = next(x for x in recs if x["t"] == "agent_draft")
    edit = next(x for x in recs if x["t"] == "agent_edit")["edit"]
    deck = next(x for x in recs if x["t"] == "files")["names"][0]
    link = r.api.get("/m/link").text  # local only; the real sign-in, as on the laptop
    m = re.search(r"/m\?k=([\w-]+)", link)
    f.report("phone: /m/link gives a one-time link", m is not None)
    if m is None:
        return
    arg = {
        "base": API, "k": m.group(1), "out": str(OUT), "modules": str(modules),
        "name": draft["draft"]["spec"]["name"], "instruction": edit["new_instruction"],
        "toast": edit["toast"], "deck": deck,
    }  # fmt: skip
    done = subprocess.run(
        ["node", str(Path(__file__).with_name("phone_e2e.cjs")), json.dumps(arg)],
        capture_output=True, text=True, timeout=120,
    )  # fmt: skip
    try:
        checks = json.loads(done.stdout.strip().splitlines()[-1])["checks"]
    except (IndexError, ValueError, KeyError):
        f.report("phone: script ran", False, done.stderr[-300:])
        return
    for name, ok, note in checks:
        f.report(name, ok, note)


def walk_cp1(r: Run) -> None:
    f = r.f
    time.sleep(2)
    f.frame("idle_start")
    r.until("idle, 0 waiting", lambda st, q: st["waiting"] == 0 and st["done_today"] == 0)

    r.inject("100200300", text="series: pitch deck on Thursday")  # Sam: 2-3 texts + a voice note
    r.screen_after("idle_writing", timeout=10, settle=False)
    r.until(
        "status: Sam is writing",
        lambda st, q: st["incoming"] == 1 and st.get("incoming_from") == "Sam",
    )
    f.wait_change(10)
    f.frame("thinking_sam")
    r.inject_done()
    r.until(
        "Sam card pending, counter cleared",
        lambda st, q: st["waiting"] == 1 and st["incoming"] == 0,
    )
    r.screen_after("card_sam")

    f.send("click")  # SENDING "Sending in 5…"
    f.frame("sending_sam")
    r.until(
        "api: Sam approved with undo_ms",
        lambda st, q: any(c["status"] == "approved" and c["undo_ms"] > 0 for c in q),
    )
    f.send("click")  # tap on SENDING = undo
    r.screen_after("card_sam_after_undo")
    f.settle(quiet_s=2.0)  # the «Undone» toast eats taps until it is gone; let the card come back
    r.until(
        "undo: card pending again, nothing sent",
        lambda st, q: st["waiting"] == 1 and st["done_today"] == 0,
    )
    r.approve("sam", lambda st, q: st["done_today"] == 1 and st["waiting"] == 0)
    r.screen_after("done_sam", settle=False)
    r.screen_after("idle_after_sam", timeout=8)

    r.inject("200100", text="[photo] see you at the venue at 6")  # Rustam: photo + caption
    f.wait_change(10)
    f.frame("thinking_rustam")
    r.inject_done()
    r.until(
        "photo card pending",
        lambda st, q: (
            st["waiting"] == 1 and any("Photo" in c["gist"] for c in q if c["status"] == "pending")
        ),
    )
    r.screen_after("card_photo")
    r.approve("photo", lambda st, q: st["done_today"] == 2 and st["waiting"] == 0)
    r.screen_after("done_photo", settle=False)
    r.screen_after("idle_end", timeout=8)  # IDLE: 0 waiting, 2 done
    r.until("end: 0 waiting, 2 done", lambda st, q: st["waiting"] == 0 and st["done_today"] == 2)

    bad = console_problems(f, {})
    f.report("console has no errors or warnings", not bad, "; ".join(bad))


SCENARIOS = ("demo", "cp-1", "cp-2", "cp-3", "cp-4", "cp-5")  # cp-2..5: <name>.<lang>.jsonl
BRIDGE_MARK = "Bridge initialized"  # SDK log on every page load; "[nod] ready" only on the first
SCREENS = ROOT / "glasses" / "e2e" / "__screens__"


def save_shot(f: Flow, name: str) -> bytes:
    """Lit pixels on black, like Flow.frame, but under an exact file name (no frame counter)."""
    im, raw = f.shot()
    SCREENS.mkdir(parents=True, exist_ok=True)
    black = Image.new("RGBA", im.size, (0, 0, 0, 255))
    black.alpha_composite(im)
    black.save(SCREENS / name)
    return raw


def reload_plugin(f: Flow) -> bool:
    """Reload the plugin page: JS state dies, the simulator keeps the bridge storage.

    The automation API has no reload; touching main.ts makes vite send a full page reload (the
    module does not accept HMR). A new simulator process is no use: its storage starts empty.
    """
    f.client.delete("/api/console")
    (ROOT / "glasses" / "src" / "main.ts").touch()
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        entries = f.client.get("/api/console").json().get("entries", [])
        if any(BRIDGE_MARK in str(e.get("message", "")) for e in entries):
            time.sleep(3)  # input before the capture container exists is dropped
            return True
        time.sleep(0.5)
    return False


def walk_restart(r: Run, lang: str) -> None:
    """F2-10: reload the plugin page twice, the cards come back.

    1. A card waits and is open; after the reload the same card is there (hello + snapshot).
    2. The card is approved and the page reloads inside the undo window; the result (DONE)
       must still reach the screen. Not a red/green test of the snapshot fix: hello carries the
       approved card itself. A reload cannot keep the page dead while the server sends; that
       path (hello.recent for a card finished during the downtime) is the unit test in app.test.ts.
    """
    f = r.f
    time.sleep(2)
    st0, q0 = r.state()  # cp-5 already holds Alina's and Sam's deck card: track the new card by id
    d0, old = st0["done_today"], {c["id"] for c in q0}

    def sam_pending(st: dict[str, Any], q: list[dict[str, Any]]) -> bool:
        return any(c["id"] not in old and c["status"] == "pending" for c in q)

    text = "are we still on for Thursday at 3?"
    if lang == "ru":
        text = "встречаемся в четверг в 15:00?"
    r.inject("100200300", text=text)  # Sam
    f.wait_change(10)
    r.inject_done()
    r.until("Sam card pending", sam_pending)
    f.settle(quiet_s=1.0)  # the new card opens by itself
    before = save_shot(f, "F2-10-before.png")
    f.report("page reloaded", reload_plugin(f))
    f.settle(quiet_s=1.0)
    f.send("click")  # home after the reload: Inbox -> the card
    f.settle(quiet_s=1.0)
    after = save_shot(f, "F2-10-after.png")
    f.report("1: the same card screen after the reload", after == before)
    r.until("1: the card is still pending", sam_pending)
    f.send("click")  # approve → SENDING
    r.until(
        "2: approved with undo_ms",
        lambda st, q: any(c["id"] not in old and c["status"] == "approved" for c in q),
    )
    f.report("page reloaded in the undo window", reload_plugin(f))
    # DONE stays on screen for 1 s and is gone before the reload settles: the fact is the count
    r.until("2: sent", lambda st, q: st["done_today"] == d0 + 1, 15)
    save_shot(f, "F2-10-result.png")


def run(args: argparse.Namespace) -> int:
    exe = shutil.which("evenhub-simulator")
    if exe is None:
        print("FAIL evenhub-simulator not found on PATH")
        return 1
    for old in OUT.glob("*.png"):
        old.unlink()
    name = args.scenario or os.environ.get("NOD_REPLAY_SCENARIO") or "demo"
    lang = args.lang
    stem = f"{name}.{lang}" if name in ("cp-2", "cp-3", "cp-4", "cp-5") else name
    scen = Path(name) if name.endswith(".jsonl") else ROOT / "tools" / "replay" / f"{stem}.jsonl"
    if not scen.is_file() or (scen.stem.split(".")[0] not in SCENARIOS):
        print(f"FAIL unknown scenario {name} (known: {', '.join(SCENARIOS)})")
        return 1
    tmp = Path(tempfile.mkdtemp(prefix="nod-e2e-"))
    base = {k: v for k, v in os.environ.items() if not k.startswith(("NOD_", "VITE_NOD_"))}
    backend_env = base | {
        "NOD_MODE": "replay",
        "NOD_DB_PATH": str(tmp / "nod.sqlite"),
        "NOD_REPLAY_SCENARIO": str(scen),
        "NOD_REPLAY_TIME_SCALE": str(args.time_scale),
        "NOD_LANG": lang,
    }
    if scen.stem.startswith("cp-5") and not args.demo:  # e2e: a fixed address for the link
        backend_env["NOD_PUBLIC_URL"] = "https://helmi-e2e.example.com"
    meta = json.loads(scen.read_text().splitlines()[0])
    vite_env = base | {
        "VITE_NOD_MODE": "replay",
        "VITE_NOD_LANG": lang,
        "VITE_NOD_DEMO_NOW": meta["now"],  # the plugin clock runs from the scenario clock start
        "VITE_NOD_API_URL": API,
        "VITE_NOD_WS_URL": f"ws://localhost:{API_PORT}/ws",
    }
    if not args.restart:
        # A source edit (another agent, a merge) makes vite reload the page mid-run: the simulator
        # then keeps a dead page, every frame stays frozen and `create 1` repeats (flake 27.11).
        vite_env["NOD_VITE_NO_WATCH"] = "1"  # --restart needs the watcher: it reloads by touch
    procs: dict[str, subprocess.Popen[bytes]] = {}

    def start_backend() -> None:
        procs["backend"] = spawn(
            ["uv", "run", "--directory", str(ROOT / "backend"), "uvicorn", "nod.app:app",
             "--port", str(API_PORT)],
            backend_env, ROOT,
        )  # fmt: skip
        if not wait_http(f"{API}/api/health", 40):
            raise RuntimeError("backend did not come up")

    def kill_backend() -> None:
        stop(procs.pop("backend"))

    failed = True
    try:
        start_backend()
        procs["vite"] = spawn(
            ["pnpm", "-C", str(ROOT / "glasses"), "exec", "vite", "--port", str(VITE_PORT),
             "--strictPort"],
            vite_env, ROOT,
        )  # fmt: skip
        url = f"http://localhost:{VITE_PORT}"
        if not wait_http(url, 40):
            print("FAIL vite did not come up")
            return 1
        with simulator(exe, url, SIM_PORT, 60) as (proc, f):
            if f is None:
                return 1
            f.out = OUT
            if args.demo:  # judges: the stand stays up, a person drives the glasses
                return demo(proc, scen)
            try:
                if args.restart:
                    walk_restart(Run(f, args.time_scale), lang)
                elif scen.stem.startswith("cp-5"):
                    walk_cp5(Run(f, args.time_scale), lang, scen)
                elif scen.stem.startswith("cp-4"):
                    walk_cp4(Run(f, args.time_scale), lang)
                elif scen.stem.startswith("cp-3"):
                    walk_cp3(Run(f, args.time_scale), lang)
                elif scen.stem.startswith("cp-2"):
                    walk_cp2(Run(f, args.time_scale), lang)
                elif scen.stem == "demo":
                    walk(Run(f, args.time_scale), start_backend, kill_backend)
                else:
                    walk_cp1(Run(f, args.time_scale))
                f.report("simulator alive", proc.poll() is None)
            except httpx.HTTPError as e:
                f.report("api/automation", False, repr(e))
            failed = f.failed
    except RuntimeError as e:
        print(f"FAIL {e}")
    finally:
        for p in procs.values():
            stop(p)
        shutil.rmtree(tmp, ignore_errors=True)
    print("RESULT:", "FAILED" if failed else "ok")
    return int(failed)


def demo(sim: subprocess.Popen[bytes], scen: Path) -> int:
    """Leave backend, Vite and the simulator running; feed the scenario's incoming messages."""
    feeder = subprocess.Popen(
        [sys.executable, str(ROOT / "tools" / "replay" / "play.py"), "--auto", "--url", API,
         str(scen)],
    )  # fmt: skip
    print(f"DEMO up: glasses in the simulator window, phone pages at {API}/m/link. Ctrl+C stops.", flush=True)
    try:
        sim.wait()  # closing the simulator window ends the demo
    except KeyboardInterrupt:
        pass
    finally:
        stop(feeder)
    return 0


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--scenario", help="demo | cp-1 | path to .jsonl (default: $NOD_REPLAY_SCENARIO)"
    )
    p.add_argument("--lang", choices=("en", "ru"), default="en", help="cp-2..4 content + NOD_LANG")
    p.add_argument("--time-scale", type=float, default=1.0, help="NOD_REPLAY_TIME_SCALE")
    p.add_argument("--restart", action="store_true", help="F2-10: kill the plugin, cards remain")
    p.add_argument("--demo", action="store_true", help="start everything and leave it to you")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))  # run the finally blocks
    sys.exit(run(p.parse_args()))


if __name__ == "__main__":
    main()
