# Helmi

> Your agent does the work. You just nod.

Helmi is a set of personal AI agents that live in your Telegram account and are driven from Even G2 smart glasses. You describe an agent in plain words ("answer clients about prices and deadlines"). The agent reads incoming messages, drafts replies in your style, finds files, checks your calendar, and puts the finished action on the glasses as a card. You tap once to approve. Nothing leaves your account without that tap, and after the tap you get 5 seconds to cancel.

Built for the Heads Up hackathon by Even Realities (DoraHacks). Main track: AI Assistants & Work. Second track: Messaging & News. Also entered for Best Telegram integration.

The internal package is still called `nod` (paths, `package_id`). The product name is Helmi.

*Коротко по-русски: Helmi — система ИИ-агентов в твоём Telegram с управлением с очков Even G2. Агент готовит действие, ты подтверждаешь тапом, без тапа ничего не уходит. Запуск и детали ниже, на английском.*

![Helmi on the glasses and on the phone](docs/submission/screens/hero.png)

## Highlights

- **Agents from plain words.** Describe the job in one sentence. Helmi asks up to three short questions, one at a time, runs the agent on your real recent chats, shows how often it would have acted, and creates it with its own pixel character.
- **One tap, nothing else.** Every agent ends in a card: who wrote, the gist, the exact reply. Tap to send, tap again within 5 seconds to cancel. No agent has a tool that writes; only the executor does, and only for an approved card.
- **Telegram and Gmail.** Messages from people in Telegram and new mail in Gmail both become cards. Replies go out in the same chat or the same mail thread.
- **Calendar, Drive and the web.** An errand checks your free time and proposes a slot plus a calendar event in one card. Agents read your Helmi Memory folder on Drive and can search the web for public facts.
- **Speaks your language.** The interface follows the language of your Telegram and your browser; an agent described in Russian answers in Russian. English and Russian today.
- **The phone lives in the plugin.** The plugin's phone screen carries the whole app: agents, privacy, memory, connections, and Telegram sign-in without a pairing code.
- **Privacy you can check.** You pick the chats. A chat that is not allowed is dropped on the first line of the handler, before any model call, database row or log line. Texts of closed cards are erased after 48 hours.
- **Try it without accounts.** One command starts a recorded demo with the simulator, no keys needed.

## Video

Video: soon. The link will be added here and in the DoraHacks submission.

## How it works

The demo path, in order:

1. The glasses are closed. The Helmi bot sends one Telegram message that the glasses show as a notification: "Amal: meeting Thursday, reply is ready".
2. Open Helmi on the glasses. The home screen has one tile per agent; a bright tile means the agent needs you. Open Inbox, read the card (who wrote, the gist, the exact reply), tap to approve. The screen counts down 5 seconds, then the reply goes out and a receipt shows what was sent.
3. In Errands, Alina proposes Saturday 14:00, which clashes with the gym in your calendar. The agent offers 16:30 and a calendar event in one card. One tap sends the reply and creates the event.
4. Promises: you wrote to Amal "I'll send the deck tomorrow". The next day Helmi finds the file on your Drive and offers to send it. One tap.
5. Hold the temple on the home screen and say "Make an agent that answers clients about prices and deadlines". Helmi repeats what it understood, you tap, and a "Clients" tile appears with its first card. Inside the agent, hold and say "no apologies": Helmi answers "Remembered", and the draft is rewritten.
6. On the phone page: the agent's behaviour, how it looks on the glasses, what it may access, and the knowledge base on your Google Drive.

Every agent looks the same on the glasses: a list of its items, one item, one ready action. A new agent needs no new screen.

What else is in the build: default agents Inbox and Errands; reading voice messages (transcribed, audio discarded); message series merged into one card; a "Helmi Memory" folder on your Drive that agents read from; pause and chat exclusions on the phone; interface in English and Russian; an MCP endpoint so your other AI tools can add files to the knowledge base.

## Run it

Requirements: Node 22 and pnpm 10, Python 3.12 and [uv](https://docs.astral.sh/uv/), the Even Hub CLI and simulator (`npm i -g @evenrealities/evenhub-cli @evenrealities/evenhub-simulator`).

### Replay mode (no keys, no accounts)

Replay plays a recorded scenario from `tools/replay/`. Telegram and Calendar are fake adapters; a "sent" message goes to a log, never to Telegram.

The quickest way to try it, one command after `pnpm install` (backend, Vite and the simulator start together, and the scenario's messages arrive by themselves):

```bash
pnpm install
uv run --directory tools python e2e_replay.py --scenario cp-5 --lang en --demo
```

Drive the glasses with the buttons under the simulator's glasses window (Up, Down, Click, Double Click). The phone pages open from the link that `http://127.0.0.1:8799/m/link` gives. Closing the simulator or Ctrl+C stops everything. The same by hand, in separate terminals:

```bash
pnpm install
cp .env.example backend/.env           # keep the backend block, set NOD_MODE=replay
                                       # and NOD_REPLAY_SCENARIO=../tools/replay/cp-5.en.jsonl (the whole demo path;
                                       # without it the short demo.jsonl plays)
cp .env.example glasses/.env.local     # keep the VITE_NOD_* block, set VITE_NOD_MODE=replay
uv run --directory backend uvicorn nod.app:app --port 8787
pnpm -C glasses dev                    # second terminal
pnpm sim                               # third terminal: the Even Hub simulator (dev and sim use port 5173; free it first)
uv run --directory tools python replay/play.py --auto   # feeds the scenario's incoming messages
```

To walk a whole scenario in one command (backend, Vite and simulator are started and killed for you):

```bash
uv run --directory tools python e2e_replay.py --scenario cp-5 --lang en
```

`cp-2` covers demo steps 1 to 3, `cp-3` adds step 4, `cp-4` adds step 5, `cp-5` adds step 6, the phone pages, checked in a browser with Playwright. That step needs Node Playwright and `NOD_E2E_NODE_MODULES` pointing at the `node_modules` folder that has it (`npm i playwright && npx playwright install chromium` in any folder); without it the step is reported as NOT RUN. Scenario format: `tools/replay/README.md`.

### Mock mode (glasses only)

`VITE_NOD_MODE=mock` (the default) never touches the network. Every screen is filled from `glasses/src/mocks/seed.ts`.

### Live mode

Copy `.env.example` to `backend/.env` and fill in the keys. The names, from `backend/nod/settings.py`:

| Name | What for |
|---|---|
| `ANTHROPIC_API_KEY` | triage, agents, drafts |
| `TELEGRAM_API_ID`, `TELEGRAM_API_HASH` | your Telegram app key from my.telegram.org |
| `TELEGRAM_BOT_TOKEN` | the Helmi notification bot (create it with @BotFather) |
| `STT_PROVIDER` and `GROQ_API_KEY` or `OPENAI_API_KEY` | voice to text |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | Calendar and Drive (OAuth client, app in Testing mode) |
| `NOD_GROUP_ALLOWLIST`, `NOD_CHAT_BLOCKLIST` | which groups the agent may read, which chats never |

Set `NOD_MODE=live` and start the backend as above. Then:

- Connect Telegram by QR on `http://localhost:8787/telegram`, or from the phone page.
- Connect Google from the phone page (`/m`). The Google app stays in Testing mode, so the token lives 7 days: reconnect before a long session.
- Phone page: run `tools/tunnel.sh` (a cloudflared quick tunnel, no account), open `http://localhost:8787/m/link` on the laptop and follow the link on the phone.

### Install from Even Hub / build for your server

The plugin has no server of its own. It talks to a Helmi backend that you run, so a store build has to know that backend's address at build time. The store listing text, tagline and icon are in [`docs/submission/store-listing.md`](docs/submission/store-listing.md).

```bash
HELMI_PUBLIC_URL=https://your-host pnpm -C glasses run pack   # writes glasses/helmi.ehpk
pnpm -C glasses run pack:dev                                  # simulator build, localhost:8787
```

Use `run pack`: a bare `pnpm pack` is a built-in pnpm command. `pack` builds in `live` mode and writes the API and WebSocket URLs and the network whitelist from `HELMI_PUBLIC_URL` into a temporary manifest (`glasses/app.json` stays untouched). It refuses a missing, `http` or `localhost` address. `pack:dev` is for the simulator: it uses the `localhost:8787` default from `glasses/src/config.ts`. Neither package holds keys. To reach your laptop backend from a phone, start a tunnel (`tools/tunnel.sh`) and use its `https` address as `HELMI_PUBLIC_URL`; CORS on the backend is `NOD_CORS_ORIGINS`. We tested the plugin in the simulator; no G2 hardware was used.

### Tests

```bash
pnpm -C glasses typecheck && pnpm -C glasses lint && pnpm -C glasses test
uv run --directory backend ruff check . && uv run --directory backend pyright && uv run --directory backend pytest -q
```

## Architecture

```mermaid
flowchart LR
  G2["Even G2 / simulator<br/>plugin: Vite + TypeScript"] <-->|"WebSocket + REST"| B
  P["Phone side /m<br/>in the Even plugin or a browser"] <-->|HTTPS| B
  subgraph B["Backend: Python, FastAPI, SQLite"]
    I["ingest"] --> T["triage"] --> A["agent runtime"] --> Q["queue: cards"]
    Q --> E["executor"]
  end
  TG["Telegram (Telethon, your account)"] --> I
  A --> AN["Anthropic API"]
  GM["Gmail"] --> I
  A --> GO["Google Calendar + Drive"]
  A --> WS["web search"]
  E -->|"only after a tap"| TG
  E -->|"only after a tap"| GM
  E -->|"only after a tap"| GO
```

- The plugin never holds keys. All network calls go through `glasses/src/api/`; all strings are in `glasses/src/copy.ts`; settings are in `glasses/src/config.ts` and `backend/nod/settings.py`.
- Agents have `read_*` tools and `propose_*` tools. There is no write tool. A proposal becomes a card; only `backend/nod/executor.py` writes to Telegram or Calendar, and only for a card in the `approved` state. A hook and tests guard this.
- The queue is in SQLite, so cards survive a backend restart and a sleeping WebView.
- The agent engine is our own `AgentRuntime`. We tried Hermes in a spike and dropped it: it needs Python 3.14 and added 1.6 s per card (`docs/research/spike-hermes-phone-2026-11-25.md`).

More: `docs/product/architecture.md`, `docs/product/spec-v2.md`.

## Live vs replay

| Mode | What is real | What is not |
|---|---|---|
| `live` | Telegram messages, Anthropic calls, speech to text, Google Calendar and Drive, the Telegram bot (see below for what we have run end to end) | the glasses: the plugin runs in the Even Hub simulator |
| `replay` | the plugin, the backend, the queue, the executor, the approve and undo timing | Telegram, Calendar, Drive, the bot and the model answers are recorded in `tools/replay/*.jsonl`; sends go to a log; the phone page shows Telegram and Google as connected |
| `mock` | the screens only | everything behind them |

Replay exists so the demo path runs the same way every time and so tests need no network. Nothing in `live` is faked: a feature that is not ready is marked "soon" in the interface.

What is live, replay or soon, as of 29.11 (live means run on a real Telegram account with real models; the last live run on record is 29.11):

| Feature | Status |
|---|---|
| Telegram sign-in (QR and cloud password), pairing the glasses | live |
| Inbox: a burst of messages and voice notes becomes one card, the reply is sent on tap | live |
| Google sign-in from the laptop and from the phone | live |
| Phone page opened on a phone through a tunnel | live |
| Gmail: a new mail from a person becomes a card with a draft reply; the reply goes out on tap, in the same thread (added 29.11) | tests with a fake Gmail only. Needs Google to be connected again (new scopes) and the Gmail API switched on in the Google Cloud project. Not run against a real mailbox yet |
| Phone pages inside the Even plugin: the plugin loads `/m` with its own token and shows it on its phone screen, no pairing code (added 29.11) | Even Hub simulator only, against a live backend. Not tried in the Even app on a real phone: we do not know yet whether its WebView opens an outside browser for Google |
| Telegram sign-in from inside the plugin (phone number, code, cloud password or QR) | tests and the simulator; a live sign-in has not been run yet |
| Voice on the glasses: hold, speak, the backend transcribes it (Windows simulator with a real microphone) | live on 26.11. On 29.11 the same laptop's simulator sent only background noise, so the run fell back to the phone |
| Undo window: tap, cancel, tap again, the reply arrives in Telegram | live (29.11) |
| An agent made on the phone: one question at a time, a trial run on your recent chats, then "Create" | live (29.11) |
| Bot notifications, the errand with a calendar event, promises, the meeting card, knowledge base on Drive, agents made by voice, pause and exclusions | replay and tests; live run not recorded yet |
| Real G2 glasses | not tested: the simulator only |
| Hosting for other people | soon: the backend runs on the author's laptop behind a tunnel |
| Demo video | soon |

This table is updated after each live run. In the video every scene will be labelled live or replay, and the glasses are always the Even Hub simulator: we have no G2 hardware. A scene that has not been run live is filmed in replay.

## Privacy

- You choose what Helmi may read, and you can change it at any time: everything, everything except some chats or Telegram folders, only what you pick, or only a separate Telegram folder called "Helmi". A new user starts with "only what you pick", so nothing is read before you say what. Groups are read only if you allowed them. Bots, channels, service chats and archived chats are never read. A paused Helmi sees nothing.
- The check runs on the first line of the message handler, before any AI call, database row or log line: [`backend/nod/live.py:313`](backend/nod/live.py). A chat that is not allowed leaves nothing behind, and a test sends a marker string from such a chat and looks for it in model calls, the database and the logs.
- "What Helmi read today" on the phone page shows a number per chat, never text. "Stop reading this chat" (on the glasses menu, in the bot and on the phone) works at once: the chat is blocked, its open cards close, and facts Helmi learned from it are deleted from Helmi and from your Drive document.
- A new incoming message starts the work. To understand it, the agent reads up to 30 earlier messages of that same chat, from both sides.
- Messages from allowed chats go to a cloud model (Anthropic). We do not promise full privacy; we promise that you decide which chats, and that nothing goes out without your tap.
- To write in your style, the drafting model gets up to 50 of your own recent messages in that one chat. Nothing is kept.
- Sent to Anthropic: the new message, up to 30 earlier messages of that chat, up to 50 of your own messages there (for your style), your instruction for the agent, the Helmi Memory sections that agent is allowed to read, and your calendar's busy and free times when an errand needs them. Two smaller calls go to `claude-haiku-5-5`: each text you send in a private chat, to spot a promise like "I'll send it tomorrow", and your voice commands after transcription, to sort them. Voice messages go to the speech-to-text provider you chose (Groq or OpenAI), are transcribed, and the audio is dropped. A photo goes to the model only when you ask for it on the card.
- Gmail (added 29.11, off until you connect Google again with the two Gmail scopes: read and send): Helmi checks the Inbox about once a minute for unread mail from people. Newsletters and automatic mail (`List-Unsubscribe`, bulk headers, Promotions, Social, Updates and Forums) are skipped. For a mail from a person, Anthropic gets the sender's name, the subject, the text of the mail (cut at 4000 characters), up to 5 earlier mails of that thread, and up to 5 of your own sent mails for your style. The sender's address, the recipient, the subject of the reply and the thread are never taken from the model: the reply is sent to the sender of that one mail. There is no exclusion list for senders yet, so Gmail has no per-sender "stop reading". Mail text is not written to logs, and the card stores only the draft you approve. The first poll after connecting reads nothing old.
- Web search (on by default, `NOD_WEB_SEARCH=0` turns it off): when an agent needs a public fact, the search query goes through Anthropic, and the agent is told to keep names, numbers and private details out of it. Query texts are not logged; only the number of searches is.
- Incoming messages and audio are never written to logs or to the database; a test plants marker strings in text, voice and photo and checks logs and DB for them.
- What the database does keep: the gist of each card, the reply you approved and the receipt. Without them a crash would lose your queue and you could not check what was sent. They are deleted 48 hours after the card or task is closed (`NOD_TEXT_RETENTION_HOURS`); a test checks the database at 47 and 49 hours. An errand or promise that is still open keeps its text until it closes, at most 14 days; then it is closed and erased. The phone page shows how many open tasks hold text and has an "Erase" button.
- Nothing is sent without your tap. After the tap you have 5 seconds to cancel. An approved card runs once, even if the tap arrives twice.
- A reply written in your name is never cut on the glasses. If it does not fit, you page through it, and the action unlocks only when the whole text has been shown.
- Every finished action has a receipt that links to the real message or event.
- Keys live in `backend/.env` only. The plugin and `app.json` have none, because an `.ehpk` can be unpacked. Telegram session files and Google tokens are in `.gitignore`.
- You use your own Telegram account. Sends are paced (0.5 to 1.5 s), there are no bulk actions, and a FloodWait longer than the limit fails the card instead of waiting it out.

## Business

Our bet, and the next step after the hackathon is to test it with paying users.

- **Who:** people whose Telegram is their work: founders, freelancers, community managers, anyone with dozens of work chats and clients. Everyone has a different Telegram, so a single generic auto-reply fits nobody. Agents made from your own words do.
- **Why they would pay:** the pain is "I read it on my glasses, cannot answer, reach for the phone". Helmi turns many notifications into a few cards where your tap is needed. Approve-before-send is what makes it safe enough to hand an agent your Telegram.
- **Why glasses:** one glance, hands free, a tap that others do not notice. An agent that acts needs a place to ask "do this?" that is next to your eyes.
- **Where it can go:** more connectors through MCP (Gmail, Notion and others), more agent templates, and later an interface for Telegram's own agent if it opens an API. Telegram's agent (Dictator) is unannounced and has no public API, so today Helmi is the agent itself.
- **Multi-user:** one backend serves several people, each with their own Telegram session, Google token, cards and daily AI budget; their data never mix (a test plants a marker for each user and checks every output). For the hackathon the backend runs on the author's laptop behind a tunnel; real hosting is the next step. Not yet run live with a second person.

## Models

| Role | Model |
|---|---|
| Triage of incoming messages | `claude-haiku-5-5` |
| Sorting a voice command (agent, errand or plain command) | `claude-haiku-5-5` |
| Agents, drafts, building and editing an agent | `claude-sonnet-5-5` |

IDs and timeouts are settings (`NOD_TRIAGE_MODEL`, `NOD_AGENT_MODEL`). `NOD_HEAVY_MODEL` (`claude-opus-5-5`) exists as a setting but nothing calls it yet.

## What existed before 23.11

The first commit of this repository is dated 25.11.2026. Before that:

- the agent tooling from the author's earlier repositories: hooks and skills for Claude Code (`.claude/`) and the base of `CLAUDE.md`;
- the official `evenhub-templates` skeleton (`asr`): from it we kept `index.html`, the Vite and tsconfig setup and the scripts, and rewrote the rest;
- open-source libraries: Even Hub SDK, Telethon, FastAPI, the Anthropic SDK, zod, Vite and others (see `glasses/package.json`, `backend/pyproject.toml`).

All product code (plugin screens, backend, agents, phone page, replay) was written during the hackathon. The product documents (concept, spec, screen specs, plan) were written on 24–26.11 and came in with the first commit.

## Feature requests to Even

1. Background notifications for plugins: a push from the plugin's server that G2 shows while the plugin is closed. Today the only way in from a closed state is a Telegram message that the system shows.
2. Home-screen widgets: a small dim block (time, next meeting, a counter) without an open app.
3. Opening external links from the plugin WebView (`openUrl`, including `tg://`), so that services on the same phone can be connected.
4. A written list of what the plugin WebView allows: `iframe` and `srcdoc`, `window.open`, cookies, `localStorage`. We moved the whole phone UI into the plugin on 29.11 and had to guess. The simulator also forgets the plugin's storage on every restart, so a saved sign-in cannot be tested there.
5. Input for the phone WebView in the simulator automation API (tap, type). Today it takes a screenshot of the phone screen but cannot press a button on it, so our phone flows are checked in a separate browser.

## Roadmap

- Hosting for other people, so anyone can install Helmi from Even Hub and sign in with Telegram in the plugin.
- A first run on real G2 glasses.
- More connectors through MCP: Notion, Slack, the user's own MCP servers.
- Agents on a schedule and on command, an evening summary, and a catalog of agents to import with one tap.
- Pricing and pilots with freelancers and small teams who live in Telegram.

The day-by-day log, what was run live and how it was checked: `docs/STATUS.md`.
