# tools/replay: scenarios for `NOD_MODE=replay`

`demo.jsonl` is the demo path (`docs/product/spec.md` §7). One JSON object per line; models and
validation: `backend/nod/replay.py` (a bad line stops startup with `<file>:<line>: <what>`).

| Line | Fields |
|---|---|
| first | `{"t":"meta","now":"2026-11-25T10:00:00+05:00"}`: app clock start (needs an offset); time then runs on |
| incoming | `{"t":"incoming","chat":"100200300"\|null,"text"\|"voice_fixture":"...","match":"..."\|null,"steps":["..."],"delay_ms":900,"card":{from,gist,proposal,preview,actions}}` `text`/`voice_fixture` is what play.py injects; answers `POST /api/dev/inject` |
| command | `{"t":"command","match":null,"steps":[...],"delay_ms":900,"cards":[{...},{...}]}` answers `POST /api/command` |
| voice | `{"t":"voice","purpose":"command","steps":[...],"cards":[...]}` or `"purpose":"edit","edit":{preview?,gist?,proposal?,actions?}`; PCM is ignored |
| agent_draft | `{"t":"agent_draft","say":"...","draft":{spec,understood,assumed,questions},"created":{items,cards}}` hold on the main screen (`context:"home"`): `say` is what STT returns (PCM ignored); `created` rows appear under the new agent (item `agent_id` is replaced by it) |
| agent_edit | `{"t":"agent_edit","say":"...","edit":{new_instruction,new_rules,toast},"card":{gist?,proposal?,preview,actions}}` hold inside an agent: history entry, and the agent's pending card is drafted again (same id) |
| seed | `{"t":"seed","items":[{id,agent_id,title,with,line,state,was,now,ask,card_id,on_done:{line,now}}],"cards":[{id,agent_id,from,...}]}` exists before the first client; `on_done` is how the item ends after its card is sent (receipt id attached) |

Card extras: `incoming` (series text for the glasses, memory only), `agent_id` (`errands`), `id` (seed only).
`cp-5.en.jsonl` / `cp-5.ru.jsonl` = cp-4 plus step 6 (the phone): one more record `{"t":"files","names":["..."]}`
puts those files into «Files» of Helmi Memory (FakeDrive) before the first client, so P6 lists the deck
that step 4 sends; the phone pages in replay show the agents and the base, not the first-run steps.
`cp-4.en.jsonl` / `cp-4.ru.jsonl` = cp-3 plus step 5 (the agent "Clients" by voice, then "no apologies").
`cp-3.en.jsonl` / `cp-3.ru.jsonl` = cp-2 plus step 4 (the promise item `item-amal-deck`, card sends the Drive link).
`cp-2.en.jsonl` / `cp-2.ru.jsonl` are demo steps 1-3 (`spec-v2.md` §4); the bot message goes to a recorded
outbox, never to Telegram.

Rules: each record plays once, the first unused one that matches (`chat` equal, `match` is a
case-insensitive substring of the text, or of `voice_fixture` for voice). `steps` are `agent.step`
texts (up to 32 characters), `delay_ms` is the pause before each step and before the card. Card text
budgets are the contract's. `NOD_REPLAY_TIME_SCALE=0` removes delays.

Play the incoming records against a running backend (`NOD_MODE=replay`):
`uv run --directory tools python replay/play.py [--auto] [--url http://127.0.0.1:8787]`
