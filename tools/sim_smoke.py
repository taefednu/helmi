"""Smoke test of the glasses plugin in evenhub-simulator via its automation API.

Needs the dev server running (`pnpm dev`). Starts the simulator, waits for the
`[nod] ready` console mark, checks the frame is lit, sends a double click and
checks the frame changed and the simulator process is still alive.
Exit 0 = ok, 1 = failed. Frames go to tools/out/.
"""

import argparse
import io
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import httpx
from PIL import Image

OUT_DIR = Path(__file__).resolve().parent / "out"
READY_MARK = "[nod] ready"


def fail(msg: str) -> int:
    print(f"FAIL: {msg}")
    return 1


def lit_alpha(png: bytes) -> tuple[Image.Image, bytes]:
    """Return the RGBA image and its alpha plane (lit pixel = alpha > 0)."""
    im = Image.open(io.BytesIO(png)).convert("RGBA")
    return im, im.getchannel("A").tobytes()


def grab(client: httpx.Client, name: str) -> tuple[bytes, bytes]:
    r = client.get("/api/screenshot/glasses")
    r.raise_for_status()
    im, alpha = lit_alpha(r.content)
    OUT_DIR.mkdir(exist_ok=True)
    im.save(OUT_DIR / f"{name}.png")
    return r.content, alpha


def wait_ready(client: httpx.Client, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    since: int | None = None  # since_id is exclusive; omit it on the first poll
    while time.monotonic() < deadline:
        try:
            data = client.get(
                "/api/console", params={} if since is None else {"since_id": since}
            ).json()
        except httpx.HTTPError:
            data = {"entries": []}  # automation API is not up yet
        for e in data.get("entries", []):
            since = e["id"] if since is None else max(since, e["id"])
            if READY_MARK in e.get("message", ""):
                return True
        time.sleep(0.5)
    return False


def stop(proc: subprocess.Popen[bytes]) -> None:
    """Kill the whole process tree: the npm shim spawns the native simulator as a child."""
    if sys.platform == "win32":
        subprocess.run(
            ["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, check=False
        )
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass  # simulator already exited (the liveness check reports it)
    proc.wait()


def run(args: argparse.Namespace) -> int:
    try:
        httpx.get(args.url, timeout=3)
    except httpx.HTTPError:
        return fail(f"dev server is not reachable at {args.url}; start it with `pnpm dev`")
    exe = shutil.which("evenhub-simulator")
    if exe is None:
        return fail(
            "evenhub-simulator not found on PATH (npm i -g @evenrealities/evenhub-simulator)"
        )

    proc = subprocess.Popen(
        [exe, args.url, "--automation-port", str(args.port)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=sys.platform != "win32",  # own process group for killpg
    )
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{args.port}", timeout=10) as client:
            if not wait_ready(client, args.timeout):
                return fail(f"no '{READY_MARK}' in simulator console within {args.timeout:g} s")
            time.sleep(1)  # input before the capture container exists is dropped
            _, before = grab(client, "frame_before")
            if not any(before):
                return fail("frame is empty (no pixel with alpha > 0)")
            r = client.post("/api/input", json={"action": "double_click"})
            r.raise_for_status()
            time.sleep(1)
            _, after = grab(client, "frame_after")
            if after == before:
                return fail("frame did not change after double_click")
            if proc.poll() is not None:
                return fail(f"simulator exited after double_click (code {proc.returncode})")
            lit = sum(1 for a in before if a)
            print(f"OK: ready, frame lit ({lit} px), changed after double_click, simulator alive")
            return 0
    except httpx.HTTPError as e:
        return fail(f"automation API error: {e}")
    finally:
        stop(proc)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--url", default="http://localhost:5173", help="plugin dev server URL")
    p.add_argument("--port", type=int, default=9898, help="simulator automation port")
    p.add_argument("--timeout", type=float, default=60, help="seconds to wait for the ready mark")
    sys.exit(run(p.parse_args()))


if __name__ == "__main__":
    main()
