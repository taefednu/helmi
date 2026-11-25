"""Send every `incoming` record of a scenario to POST /api/dev/inject, in order."""

import argparse
import json
import time
from pathlib import Path

import httpx

ap = argparse.ArgumentParser()
ap.add_argument("scenario", nargs="?", type=Path, default=Path(__file__).with_name("demo.jsonl"))
ap.add_argument("--url", default="http://127.0.0.1:8787")
ap.add_argument("--auto", action="store_true", help="no Enter; pause --pause seconds instead")
ap.add_argument("--pause", type=float, default=4.0)
args = ap.parse_args()

recs = [json.loads(ln) for ln in args.scenario.read_text(encoding="utf-8").splitlines() if ln]
for r in (r for r in recs if r["t"] == "incoming"):
    body = {"chat": r["chat"] or "any"} | {k: r[k] for k in ("text", "voice_fixture") if k in r}
    if args.auto:
        time.sleep(args.pause)
    else:
        input(f"Enter: inject {r['card']['from']} ")
    print(httpx.post(f"{args.url}/api/dev/inject", json=body, timeout=60).status_code)
