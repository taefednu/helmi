# tools/replay: scenarios for `NOD_MODE=replay`

`demo.jsonl` is the demo path (`docs/product/spec.md` §7). One JSON object per line; models and
validation: `backend/nod/replay.py` (a bad line stops startup with `<file>:<line>: <what>`).

| Line | Fields |
|---|---|
| first | `{"t":"meta","now":"2026-11-25T10:00:00+05:00"}`: app clock start (needs an offset); time then runs on |
| incoming | `{"t":"incoming","chat":"100200300"\|null,"text"\|"voice_fixture":"...","match":"..."\|null,"steps":["..."],"delay_ms":900,"card":{from,gist,proposal,preview,actions}}` `text`/`voice_fixture` is what play.py injects; answers `POST /api/dev/inject` |
| command | `{"t":"command","match":null,"steps":[...],"delay_ms":900,"cards":[{...},{...}]}` answers `POST /api/command` |
| voice | `{"t":"voice","purpose":"command","steps":[...],"cards":[...]}` or `"purpose":"edit","edit":{preview?,gist?,proposal?,actions?}`; PCM is ignored |

Rules: each record plays once, the first unused one that matches (`chat` equal, `match` is a
case-insensitive substring of the text, or of `voice_fixture` for voice). `steps` are `agent.step`
texts (up to 32 characters), `delay_ms` is the pause before each step and before the card. Card text
budgets are the contract's. `NOD_REPLAY_TIME_SCALE=0` removes delays.

Play the incoming records against a running backend (`NOD_MODE=replay`):
`uv run --directory tools python replay/play.py [--auto] [--url http://127.0.0.1:8787]`
