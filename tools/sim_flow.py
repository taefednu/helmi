"""Demo-path scenario of the glasses plugin in evenhub-simulator (mock mode).

Needs the dev server (`pnpm dev`). The automation API only knows up / down /
click / double_click: long press (LISTENING, THINKING after a voice command) and the
context menu cannot be driven, those steps are reported as SKIP, not as passed.
Frames go to glasses/e2e/__screens__/<nn>_<screen>.png (lit pixels on black).
Exit 0 = every step ok, 1 = a step failed.
"""

import argparse
import io
import shutil
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import httpx
from PIL import Image

from sim_smoke import READY_MARK, stop, wait_ready

SCREENS = Path(__file__).resolve().parent.parent / "glasses" / "e2e" / "__screens__"
SEED_CARDS = 8  # seed().queue (7) + the incoming card at ~3 s; keep in sync with mocks/seed.ts
SETTLE_S = 0.5  # time for the plugin to react to an input


class Flow:
    def __init__(self, client: httpx.Client) -> None:
        self.client = client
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

    def frame(self, screen: str, expect_change: bool = True, need_lit: bool = True) -> bytes:
        """Take a screenshot, save it, check it is lit and differs from the previous frame."""
        im, raw = self.shot()
        self.n += 1
        SCREENS.mkdir(parents=True, exist_ok=True)
        black = Image.new("RGBA", im.size, (0, 0, 0, 255))
        black.alpha_composite(im)
        black.save(SCREENS / f"{self.n:02d}_{screen}.png")
        lit = sum(1 for a in im.getchannel("A").tobytes() if a)
        changed = raw != self.prev
        ok = (lit > 0 or not need_lit) and (changed or not expect_change)
        note = f"{lit} px lit" + ("" if changed else ", unchanged")
        self.report(f"{self.n:02d}_{screen}", ok, note)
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

    def settle(self, quiet_s: float = 2.0) -> None:
        """Wait until the screen has not changed for quiet_s (THINKING steps, then the card)."""
        last, since = self.shot()[1], time.monotonic()
        while time.monotonic() - since < quiet_s:
            time.sleep(0.2)
            raw = self.shot()[1]
            if raw != last:
                last, since = raw, time.monotonic()
        self.prev = last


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


def console_errors(f: Flow) -> list[str]:
    entries = f.client.get("/api/console").json().get("entries", [])
    return [e["message"][:120] for e in entries if e.get("level") == "error"]


def demo(f: Flow, proc: subprocess.Popen[bytes]) -> None:
    f.frame("idle")
    if f.wait_change(15):
        f.frame("incoming")  # THINKING (card.thinking + steps) or the card itself
        f.settle()
        f.frame("card_incoming", expect_change=False)  # the card opens by itself
    else:
        f.report("incoming card within 15 s", False)
        return
    for i in range(SEED_CARDS - 1):
        f.send("up")  # swipe up = previous card, the incoming one is last in the queue
        f.frame(f"card_{SEED_CARDS - 1 - i}_of_{SEED_CARDS}")
    f.send("up")
    f.frame("card_first_clamped", expect_change=False)  # edge: no wrap-around
    for _ in range(SEED_CARDS - 1):
        f.send("down")  # back to the incoming card
    f.frame("card_incoming_again", expect_change=True)
    f.send("click")  # approve
    f.frame("approved")
    if f.wait_change(3):
        f.frame("done")
    else:
        f.report("DONE screen after approve", False)
    time.sleep(1.5)
    f.frame("after_done", expect_change=False)
    f.skip("LISTENING / THINKING via hold", "automation API has no long press")
    f.skip("context menu (Command, Pause, Clear, Refresh)", "automation API cannot open the menu")
    for i in range(SEED_CARDS - 1):
        f.send("double_click")  # skip card
        f.frame(f"skip_{i + 1}")
    f.send("double_click")  # IDLE: system exit dialog
    f.frame("idle_double_click", need_lit=False)  # exit dialog takes the display: blank is expected
    f.report("simulator alive after double_click", proc.poll() is None)


def offline(f: Flow, proc: subprocess.Popen[bytes]) -> None:
    f.n = 50  # keep the demo frames
    f.frame("offline")
    f.report("simulator alive", proc.poll() is None)


def run(args: argparse.Namespace) -> int:
    exe = shutil.which("evenhub-simulator")
    if exe is None:
        print("FAIL evenhub-simulator not found on PATH")
        return 1
    for old in SCREENS.glob("[0-9][0-9]_*.png"):
        old.unlink()  # frames of a previous run
    failed = False
    for url, port, scenario in [
        (args.url, args.port, demo),
        (args.offline_url, args.port + 1, offline),
    ]:
        if not url:
            print("SKIP offline screen: pass --offline-url (dev server with VITE_NOD_MODE=live)")
            continue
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
                errors = console_errors(f)
                f.report(
                    f"console has no errors ({scenario.__name__})", not errors, "; ".join(errors)
                )
            except httpx.HTTPError as e:
                f.report("automation API", False, str(e))
            failed |= f.failed
    print("RESULT:", "FAILED" if failed else "ok")
    return int(failed)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--url", default="http://localhost:5173", help="plugin dev server URL")
    p.add_argument("--offline-url", default="", help="dev server in live mode (OFFLINE screen)")
    p.add_argument("--port", type=int, default=9898, help="simulator automation port")
    p.add_argument("--timeout", type=float, default=60)
    sys.exit(run(p.parse_args()))


if __name__ == "__main__":
    main()
