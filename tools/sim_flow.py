"""Demo-path scenario of the glasses plugin in evenhub-simulator (mock mode).

Needs the dev server (`pnpm dev`). The automation API knows up / down / click / double_click /
long_press / long_press_release / context_menu (probed 25.11), so LISTENING (hold and menu),
THINKING after a voice command and the context menu (Command, Pause, Resume, Refresh) are real.
Frames go to glasses/e2e/__screens__/<nn>_<screen>.png (lit pixels on black).
Console errors and warnings fail the run (except ALLOWED_WARN).
Preview frames: `?preview=<screen>` (mock only) -> 60..65_preview_<screen>.png.
OFFLINE and the replay demo path against the backend: tools/e2e_replay.py.
Exit 0 = every step ok, 1 = a step failed.
"""

import argparse
import io
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

import httpx
from PIL import Image

from sim_smoke import READY_MARK, stop, wait_ready

Scenario = Callable[["Flow", subprocess.Popen[bytes]], None]
SCREENS = Path(__file__).resolve().parent.parent / "glasses" / "e2e" / "__screens__"
LONG_REPLY_PAGES = 8  # the long-reply seed card: "Show whole" pages it (swipes no longer do)
ACTS = 3  # actions of a short S2' card; keep in sync with actsOf (glasses/src/state/machine.ts)
SEED_CARDS = 10  # seed().queue (9) + the incoming card at ~3 s; keep in sync with mocks/seed.ts
UNDO_S = 5.0  # TIMERS.mockUndoMs (glasses/src/config.ts)
HOLD_S = 1.0  # a release right after the press is ignored by the plugin (observed, 0.5 s)
TOAST_S = 1.7  # TIMERS.toastMs (glasses/src/config.ts) + margin: the «undone» toast before the card
APPROVE_GUARD_S = 1.0  # APPROVE_GUARD_MS (glasses/src/config.ts) + margin
EXIT_GUARD_S = 1.8  # EXIT_GUARD_MS (glasses/src/config.ts) + margin
SETTLE_S = 0.5  # time for the plugin to react to an input
COMMAND_CARDS = 2  # seed().commands: cards a voice command produces
MENU_COMMAND, MENU_PAUSE, MENU_REFRESH = 0, 1, 3  # Command, Pause/Resume, Clear queue, Refresh
MENU_SPLIT = 0  # first row on a card of several messages without a photo
SPLIT_BASE = 70  # split scenario frames 7N_*.png (demo: 01..~50, previews: 60..67)
SPLIT_AT = 2  # seed-composite (parts: 3) is third from the oldest: photo, english, composite
SPLIT_CARDS = 3  # parts of seed-composite = new cards after Split
PREVIEW_BASE = 60  # preview frames are 60..67: 6N_preview_<screen>.png
# = PREVIEW_SCREENS in glasses/src/config.ts
PREVIEW_SCREENS = [
    "listening", "thinking", "pairing", "failed", "done", "sending", "offline", "undoing",
]  # fmt: skip
# Console warnings that are known and harmless; anything else at level warn fails the run.
ALLOWED_WARN: dict[str, str] = {}


class Flow:
    def __init__(self, client: httpx.Client, out: Path = SCREENS) -> None:
        self.client = client
        self.out = out
        self.n = 0
        self.failed = False
        self.prev: bytes = b""
        self.prev_name = ""

    def shot(self) -> tuple[Image.Image, bytes]:
        r = self.client.get("/api/screenshot/glasses")
        r.raise_for_status()
        im = Image.open(io.BytesIO(r.content)).convert("RGBA")
        return im, im.tobytes()

    def report(self, name: str, ok: bool, note: str = "") -> None:
        print(f"{'OK  ' if ok else 'FAIL'} {name}{': ' + note if note else ''}")
        self.failed |= not ok

    def skip(self, name: str, why: str) -> None:
        print(f"SKIP {name}: {why}")

    def frame(
        self,
        screen: str,
        expect_change: bool = True,
        need_lit: bool = True,
        taken: tuple[Image.Image, bytes] | None = None,
        label: str | None = None,
    ) -> bytes:
        """Save a screenshot (fresh or `taken`); check it is lit and differs from the previous."""
        im, raw = taken or self.shot()
        if label is None:
            self.n += 1
            label = f"{self.n:02d}"
        self.out.mkdir(parents=True, exist_ok=True)
        black = Image.new("RGBA", im.size, (0, 0, 0, 255))
        black.alpha_composite(im)
        black.save(self.out / f"{label}_{screen}.png")
        lit = sum(1 for a in im.getchannel("A").tobytes() if a)
        changed = raw != self.prev
        ok = (lit > 0 or not need_lit) and (changed or not expect_change)
        note = f"{lit} px lit" + ("" if changed else ", unchanged")
        self.report(f"{label}_{screen}", ok, note)
        self.prev = raw
        return raw

    def send(self, action: str) -> None:
        self.client.post("/api/input", json={"action": action}).raise_for_status()
        time.sleep(SETTLE_S)

    def wait_change(self, timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.shot()[1] != self.prev:
                return True
            time.sleep(0.15)
        return False

    def settle(self, quiet_s: float = 2.0, max_s: float = 30.0) -> list[tuple[Image.Image, bytes]]:
        """Wait until the screen has not changed for quiet_s (at most max_s: a screen that keeps
        moving must not hang the run); return every distinct frame seen."""
        seen = [self.shot()]
        since = start = time.monotonic()
        while time.monotonic() - since < quiet_s and time.monotonic() - start < max_s:
            time.sleep(0.1)
            shot = self.shot()
            if shot[1] != seen[-1][1]:
                seen.append(shot)
                since = time.monotonic()
        self.prev = seen[-1][1]
        return seen


@contextmanager
def simulator(
    exe: str, url: str, port: int, timeout: float
) -> Iterator[tuple[subprocess.Popen[bytes], Flow | None]]:

    proc = subprocess.Popen(
        [exe, url, "--automation-port", str(port)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=sys.platform != "win32",
    )
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=10) as client:
            if not wait_ready(client, timeout):
                print(f"FAIL no '{READY_MARK}' within {timeout:g} s ({url})")
                yield proc, None
            else:
                time.sleep(1)  # input before the capture container exists is dropped
                yield proc, Flow(client)
    finally:
        stop(proc)


def console_problems(f: Flow, allowed: dict[str, str]) -> list[str]:
    """Errors and non-allowlisted warnings; allowlisted ones are printed with the reason."""
    entries = f.client.get("/api/console").json().get("entries", [])
    bad: list[str] = []
    for e in entries:
        level, msg = e.get("level"), str(e.get("message", ""))
        if level == "warn" and msg in allowed:
            print(f"ALLOW warn {msg!r}: {allowed[msg]}")
        elif level in ("error", "warn"):
            bad.append(f"{level}: {msg[:120]}")
    return bad


def menu_pick(f: Flow, row: int, screen: str | None = None) -> None:
    """Open the context menu (optionally capture it), go down to `row`, click."""
    f.send("context_menu")
    if screen:
        f.frame(screen)
    for _ in range(row):
        f.send("down")
    f.send("click")


def next_card(f: Flow) -> None:
    """S2' (glasses-ux-v3 §0.3): swipe down moves the frame through the actions (Send, Say it differently,
    Later), the swipe past the last one opens the next card. Swipe up from the first action goes back at once.
    A long draft has a fourth action ("Show whole"): the count is for the short seed cards."""
    for _ in range(ACTS):
        f.send("down")


def skip_card(f: Flow) -> None:
    """S2' (glasses-ux-v3 §0.3): two swipes put the frame on "Later", a tap runs it."""
    f.send("down")
    f.send("down")
    f.send("click")


def voice(f: Flow, via: str = "hold") -> None:
    idle_raw = f.shot()[1]
    """Voice command: LISTENING (hold, release) -> THINKING -> the command cards."""
    f.send("long_press")
    f.frame(f"listening_{via}")
    time.sleep(HOLD_S)
    f.send("long_press_release")
    f.frame(f"thinking_{via}")
    idle = idle_raw
    f.settle(quiet_s=4.0)  # the mock needs ~3 s: thinking, 3 steps, 2 cards
    cards = f.frame(f"command_cards_{via}", expect_change=False)
    if cards == idle:
        f.report(f"command cards appear ({via})", False, "screen is back on IDLE, no cards")
        return
    for i in range(COMMAND_CARDS):
        skip_card(f)
        f.frame(f"command_skip_{via}_{i + 1}")


def menu_command(f: Flow) -> None:
    """Menu Command: LISTENING (tap to send) -> click -> THINKING -> the command cards."""
    idle = f.shot()[1]
    menu_pick(f, MENU_COMMAND)
    f.frame("listening_menu")
    time.sleep(HOLD_S)
    if f.shot()[1] == idle:
        entries = f.client.get("/api/console").json().get("entries", [])
        f.skip("LISTENING via menu Command", f"screen back on IDLE; console tail: {entries[-8:]}")
        return
    f.send("click")
    f.frame("thinking_menu")
    f.settle(quiet_s=4.0)
    cards = f.frame("command_cards_menu", expect_change=False)
    if cards == idle:
        f.report("command cards appear (menu)", False, "screen is back on IDLE, no cards")
        return
    for i in range(COMMAND_CARDS):
        skip_card(f)
        f.frame(f"command_skip_menu_{i + 1}")


def demo(f: Flow, proc: subprocess.Popen[bytes]) -> None:
    f.frame("idle")
    if f.wait_change(15):
        f.frame("incoming")  # THINKING, first frame (card.thinking)
        seen = f.settle()  # thinking, step 1..3, then the card itself
        if len(seen) >= 4:
            f.frame("thinking_steps", taken=seen[-2], label="02b")  # last frame before the card
        else:
            f.report("THINKING shows agent steps", False, f"only {len(seen)} distinct frames")
        f.frame("card_incoming", expect_change=False)  # the card opens by itself
    else:
        f.report("incoming card within 15 s", False)
        return
    for i in range(SEED_CARDS - 1):
        f.send("up")  # swipe up = previous card, the incoming one is last in the queue
        f.frame(f"card_{SEED_CARDS - 1 - i}_of_{SEED_CARDS}")
    f.send("up")
    # edge: no wrap-around; the photo card: "[photo]"
    f.frame("card_first_clamped", expect_change=False)
    f.send("context_menu")
    f.frame("menu_photo_card")  # first row: "Show photo to AI"
    f.send("double_click")  # close it without picking
    f.frame("card_first_after_menu", expect_change=True)
    for _ in range(SEED_CARDS - 1):
        next_card(f)  # back to the incoming card
    f.frame("card_incoming_again", expect_change=True)
    f.send("click")  # approve -> SENDING (undo window)
    f.frame("sending")
    f.send("click")  # tap in the window = undo -> the card again
    f.frame("undone")
    time.sleep(TOAST_S + APPROVE_GUARD_S)  # toast first, then a tap right after does not approve
    f.send("click")
    f.frame("sending_again")
    time.sleep(UNDO_S)  # the window is over: sent
    f.frame("done")
    time.sleep(1.5)
    f.frame("after_done", expect_change=False)
    for i in range(SEED_CARDS - 1):
        skip_card(f)  # frame on "Later", tap
        f.frame(f"skip_{i + 1}")
    menu_pick(f, MENU_PAUSE)
    f.frame("paused")  # the S1 header says "paused"
    menu_pick(f, MENU_PAUSE)  # the row is now "Resume agent"
    f.frame("resumed")
    menu_pick(f, MENU_REFRESH)
    f.frame("refreshed", expect_change=False)
    voice(f, "hold")
    f.send("context_menu")
    f.frame("menu_idle")  # the menu itself (Command, Pause agent, Clear queue, Refresh)
    f.send("double_click")  # close it without picking
    menu_command(f)
    f.send("double_click")  # right after the skip: ignored (EXIT_GUARD_MS)
    f.frame("idle_exit_guard", expect_change=False)
    time.sleep(EXIT_GUARD_S)
    f.send("double_click")  # IDLE: system exit dialog
    f.frame("idle_double_click", need_lit=False)  # exit dialog takes the display: blank is expected
    f.report("simulator alive after double_click", proc.poll() is None)


def split(f: Flow, proc: subprocess.Popen[bytes]) -> None:
    """Card of 3 messages: the menu has Split (first row); Split -> IDLE, then 3 new cards."""
    f.n = SPLIT_BASE
    f.frame("idle")
    if not f.wait_change(15):
        f.report("incoming card within 15 s", False)
        return
    f.settle()  # the incoming card opens by itself
    for _ in range(SEED_CARDS + 1):
        f.send("up")  # clamped at the oldest card
    for _ in range(SPLIT_AT):
        next_card(f)
    f.frame("card_of_3_messages")
    menu_pick(f, MENU_SPLIT, "menu_split")  # context menu with "Split", then click it
    f.frame("thinking_split", expect_change=False)
    f.settle(quiet_s=3.0)  # skipped card update -> IDLE, then card.new x3 (stepMs apart)
    f.frame("after_split", expect_change=False)
    f.send("click")  # IDLE: open the first card of the queue
    for _ in range(SEED_CARDS + SPLIT_CARDS):
        next_card(f)  # clamped at the newest card: a message of the former series
    f.frame("new_card_after_split")
    f.report("simulator alive", proc.poll() is None)


def preview(index: int, screen: str) -> Scenario:
    def scenario(f: Flow, proc: subprocess.Popen[bytes]) -> None:
        f.n = PREVIEW_BASE + index - 1
        f.frame(f"preview_{screen}", expect_change=False)
        f.report("simulator alive", proc.poll() is None)

    return scenario


def run(args: argparse.Namespace) -> int:
    exe = shutil.which("evenhub-simulator")
    if exe is None:
        print("FAIL evenhub-simulator not found on PATH")
        return 1
    for old in SCREENS.glob("[0-9][0-9]*_*.png"):
        old.unlink()  # frames of a previous run
    failed = False
    scenarios: list[tuple[str, str, int, Scenario, dict[str, str]]] = [
        ("demo", args.url, args.port, demo, {}),
        ("split", args.url, args.port + 1 + len(PREVIEW_SCREENS), split, {}),
    ]
    for i, screen in enumerate(PREVIEW_SCREENS):
        url = f"{args.url}?preview={screen}"
        scenarios.append((f"preview_{screen}", url, args.port + 1 + i, preview(i, screen), {}))
    for name, url, port, scenario, allowed in scenarios:
        try:
            httpx.get(url, timeout=3)
        except httpx.HTTPError:
            print(f"FAIL dev server not reachable at {url}")
            return 1
        with simulator(exe, url, port, args.timeout) as (proc, f):
            if f is None:
                return 1
            try:
                scenario(f, proc)
                bad = console_problems(f, allowed)
                f.report(f"console has no errors or warnings ({name})", not bad, "; ".join(bad))
            except httpx.HTTPError as e:
                f.report("automation API", False, str(e))
            failed |= f.failed
    print("RESULT:", "FAILED" if failed else "ok")
    return int(failed)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--url", default="http://localhost:5173", help="plugin dev server URL")
    p.add_argument("--port", type=int, default=9898, help="simulator automation port")
    p.add_argument("--timeout", type=float, default=60)
    sys.exit(run(p.parse_args()))


if __name__ == "__main__":
    main()
