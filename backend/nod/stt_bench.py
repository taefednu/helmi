"""STT bench: latency and transcripts per provider.

    uv run --directory backend python -m nod.stt_bench a.ogg b.wav [--runs 3]

Use our own test recordings only (not real chats). Transcripts go to stdout on purpose.
"""

import argparse
import asyncio
import statistics
import sys
import time
from pathlib import Path

from nod.settings import Settings
from nod.stt import SttError, make_all_stt


def _out(line: str) -> None:
    sys.stdout.write(line + "\n")


async def _bench(files: list[Path], runs: int) -> int:
    settings = Settings()  # pyright: ignore[reportCallIssue]
    providers = make_all_stt(settings)
    if not providers:
        _out("No STT keys set: put GROQ_API_KEY and/or OPENAI_API_KEY in backend/.env.")
        return 2
    rows: list[tuple[str, str, str, str]] = []
    for name, stt in providers.items():
        for f in files:
            audio = f.read_bytes()
            times: list[float] = []
            text = ""
            for i in range(runs):
                t0 = time.monotonic()
                try:
                    text = await stt.transcribe(audio, f.name)
                except SttError as e:
                    _out(f"[{name}] {f.name} run {i + 1}: ERROR {e}")
                    continue
                times.append(time.monotonic() - t0)
                _out(f"[{name}] {f.name} run {i + 1}: {times[-1]:.2f}s")
            if text:
                _out(f"[{name}] {f.name} transcript: {text}")
            med = f"{statistics.median(times):.2f}s" if times else "-"
            rows.append((name, f.name, med, f"{len(times)}/{runs}"))
    _out(f"\n{'provider':<10}{'file':<30}{'median':<10}ok")
    for name, fname, med, ok in rows:
        _out(f"{name:<10}{fname:<30}{med:<10}{ok}")
    return 0


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("files", nargs="+", type=Path)
    ap.add_argument("--runs", type=int, default=3)
    args = ap.parse_args()
    sys.exit(asyncio.run(_bench(args.files, args.runs)))


if __name__ == "__main__":
    main()
