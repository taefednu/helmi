<p align="center"><img src="docs/readme/banner.png" alt="Helmi: a team of AI agents for Even G2" width="100%"></p>

<p align="center">
<img src="https://img.shields.io/badge/Even-G2-3DFF8A?labelColor=000" alt="Even G2">
<img src="https://img.shields.io/badge/Even%20Hub%20SDK-0.0.16-3DFF8A?labelColor=000" alt="Even Hub SDK">
<img src="https://img.shields.io/badge/TypeScript-strict-3DFF8A?labelColor=000" alt="TypeScript strict">
<img src="https://img.shields.io/badge/Python-3.12-3DFF8A?labelColor=000" alt="Python 3.12">
<img src="https://img.shields.io/badge/tests-1086%20%2B%201233%20passing-3DFF8A?labelColor=000" alt="tests passing">
<img src="https://img.shields.io/badge/e2e-EN%20%2B%20RU-3DFF8A?labelColor=000" alt="e2e EN + RU">
<img src="https://img.shields.io/badge/CI-passing-3DFF8A?labelColor=000" alt="CI passing">
<img src="https://img.shields.io/badge/license-MIT-3DFF8A?labelColor=000" alt="MIT">
</p>

<p align="center">
<b><a href="https://youtu.be/Wmf8QOUKtFo">▶ Demo video</a> · <a href="#try-it">Try in 2 min</a> · <a href="#live-setup">Live setup</a> · <a href="#how-it-works">How it works</a> · <a href="#built-for-heads-up">Judging</a></b>
</p>

## Everyone built an inbox. We built a team.

**Say what assistant you need. Helmi builds it, rehearses it on your real Telegram messages, and puts it to work. Your Even G2 approves every action with one tap.**

Most G2 apps do one job: triage your inbox, brief you before a meeting, catch a promise. In Helmi, each of those is one sentence. Agents pass work to each other. Inbox spots a meeting request, Errands negotiates the time around your calendar, and you see one card: tap, sent, booked.

*Your agent does the work. You just nod.*

<p align="center"><img src="docs/readme/hero.gif" alt="A card on the glasses: tap, undo window, done" width="720"></p>
<p align="center"><sub>Captured in the Even Hub simulator · replay and mock data</sub></p>

---

## Three ways to run Helmi

| Path | Time | What you need | What you get |
|---|---|---|---|
| 1. Demo mode (replay) | 2 min | Nothing — one command | Full product on recorded data, every screen |
| 2. Self-host — your Telegram + your Google | ~15 min | Anthropic key, Telegram API id/hash, your own Google OAuth client (step-by-step below) | Everything live on your own accounts |
| 3. Install helmi.ehpk on G2 | 1 min | Even app in Developer Mode | Connects to the hosted Helmi server: Telegram live. Google connects through your own self-hosted instance (path 2) |

New to Helmi? Start with path 1 — it shows the whole product in two minutes.

<a id="try-it"></a>
### Path 1: demo mode in 2 minutes (no keys)

Replay mode plays a recorded scenario: real plugin, real backend, real queue and executor. Telegram, Calendar and the model answers come from `tools/replay/cp-5.en.jsonl`; a "sent" message goes to a log.

You need Node 22 + pnpm 10, Python 3.12 + [uv](https://docs.astral.sh/uv/), and the Even Hub simulator:

```bash
npm i -g @evenrealities/evenhub-cli @evenrealities/evenhub-simulator
git clone https://github.com/taefednu/helmi helmi && cd helmi
pnpm install
uv run --directory tools python e2e_replay.py --scenario cp-5 --lang en --demo
```

The backend, Vite and the simulator start together, and the scenario's messages arrive on their own.

- Drive the glasses with the buttons under the simulator window: Up, Down, Click, Double Click.
- Open **Inbox**, tap the card, watch the 5-second countdown and the receipt.
- Go to **Errands**: one tap sends the reply and books the slot.
- The phone pages open from the link at `http://127.0.0.1:8799/m/link`.
- Close the simulator or press Ctrl+C to stop everything.

<p align="center"><img src="docs/readme/try_replay.png" alt="Helmi in replay mode in the simulator" width="576"></p>

Want it fully hands-free? Drop `--demo` and the script walks every scene itself, saves the glasses frames to `tools/out/e2e/` and ends with `RESULT: ok`. Russian: `--lang ru`.

---

## Hire an agent with one sentence

**What if the agent you need doesn't exist yet? Say it.**

| 1. Describe it | 2. Helmi asks | 3. Trial run | 4. Hire | 5. At work |
|---|---|---|---|---|
| <img src="docs/readme/create_prompt.png" width="180"> | <img src="docs/readme/question.png" width="180"> | <img src="docs/readme/trial_run.png" width="180"> | <img src="docs/readme/hire.png" width="180"> | <img src="docs/readme/agent_saved.png" width="180"> |
| "Answer clients about prices and deadlines" | on the glasses: swipe to pick, tap to answer — or tap "Enough, do it" | how many of your recent messages it would have acted on | "Got it" shows exactly what the agent understood | a new tile with its own pixel character |

- **Adaptive questions.** Tired of answering? Tap "Enough, do it" right on the glasses. Helmi fills the gaps itself and marks what it assumed.
- **A trial run is mandatory.** Before the agent touches anyone, it runs on your last messages and shows what it would have done.
- **Edit with one phrase.** "No apologies" rewrites the agent's rules and the open draft.
- **Every edit is kept.** Full edit history, and any version rolls back with one tap.

---

## A team, not a bot

**Agents pass work to each other. You only see the result.**

```mermaid
flowchart LR
  M["Telegram message<br/>'can we meet Saturday at 15?'"] --> I["Inbox"]
  I -->|"meeting request"| E["Errands"]
  E <-->|"free / busy"| C["Google Calendar"]
  E --> K["one card on G2"]
  K -->|"tap"| R["reply sent + event booked"]
```

| | Agent | What it does |
|---|---|---|
| <img src="docs/readme/avatar_postman.png" width="64"> | **Inbox** · Postman | reads people who wrote to you and drafts the reply in your voice |
| <img src="docs/readme/avatar_negotiator.png" width="64"> | **Errands** · Diplomat | agrees on times, checks your calendar, proposes a slot plus an event |
| <img src="docs/readme/avatar_owl.png" width="64"> | **Digest** · Digest Owl | turns a noisy group into a short digest of what concerns you |
| <img src="docs/readme/avatar_seller.png" width="64"> | **Clients** · Seller | answers prices and deadlines by your rules |
| <img src="docs/readme/avatar_secretary.png" width="64"> | **Promises** | catches "I'll send it tomorrow" and brings it back when it is due |
| <img src="docs/readme/avatar_rookie.png" width="64"> | **Your own** | whatever you describe in one sentence |

---

## What it does

**One sentence makes an agent. One tap makes it act.**

### Agents
<img src="docs/readme/home_with_clients.png" width="360" align="right">

- Create agents from plain words, by text on the phone or by voice on the glasses
- Mandatory trial run on your real messages before hiring
- A Telegram folder is the agent's boundary: it reads only that folder
- One-phrase edit, full history and rollback
- Agent temper: business, friendly or grumpy
- Share an agent by link: your friend gets the agent, never your chats or memory
- Suggested templates to start from
- A pixel character for every agent

<br clear="right">

### Replies
<img src="docs/readme/inbox_card.png" width="360" align="right">

- Drafts in your own style, learned from your last 50 texts in that chat
- One tap to send, 5 seconds to undo, then a receipt
- Group mentions become a card; the reply goes out as a quote-reply
- A card leaves by itself when you already answered from your phone
- Card menu: change, later, don't read this chat
- Web search for public facts inside a draft

<br clear="right">

### Errands & Calendar
<img src="docs/readme/errand_card.png" width="360" align="right">

- Agent-to-agent handoff: Inbox passes a meeting request to Errands
- Proposes a time from your real free slots
- One tap: the message goes out and the calendar event is created
- Promise detector: "I'll call tomorrow" becomes an errand when it is due
- A brief before a meeting with that person

<br clear="right">

### Memory
<img src="docs/readme/memory.png" width="360" align="right">

- Helmi Memory, a folder on your own Google Drive; each agent reads its own sections
- Learned facts are saved only after you approve them
- Drop files into memory from the phone
- An MCP endpoint, so your other AI tools can add to the same memory

<br clear="right">

### Glasses
<img src="docs/readme/home.png" width="360" align="right">

- Home screen with one tile per agent; a bright tile means it needs you
- Prompter mode for reading text on the go
- Hold to speak, release to send

<br clear="right">

### Control & privacy
<img src="docs/readme/paused.png" width="360" align="right">

- The agent never sends by itself
- The same cards in a Telegram bot when the glasses are off
- Pause with catch-up: nothing is lost while Helmi rests
- Read modes per chat and folder, and "What Helmi read today"
- Multi-user, with a daily AI spend limit per person
- Interface in English, Russian and Uzbek, picked automatically

<br clear="right">

---

## Built for a glance

**One thing on screen. One tap to act.**

| | | | |
|---|---|---|---|
| <img src="docs/readme/home.png" width="200"> | <img src="docs/readme/inbox_card.png" width="200"> | <img src="docs/readme/errand_card.png" width="200"> | <img src="docs/readme/done.png" width="200"> |
| <img src="docs/readme/digest.png" width="200"> | <img src="docs/readme/thinking.png" width="200"> | <img src="docs/readme/pitcher.png" width="200"> | <img src="docs/readme/paused.png" width="200"> |

Everything is drawn for the 576×288 green display.

1. **One card = one decision.** Who wrote, the gist, the exact reply, one action.
2. **Hold to speak, release to send.** No keyboard, no menus to dig through.
3. **A reply is never truncated.** A long reply pages, and the action unlocks only after you have seen the whole text.

A new agent needs no new screen: every agent is a list of items, one item, one ready action.

---

## Trust & privacy

**Zero messages leave without your tap.**

- Agents only have `read_*` and `propose_*` tools. One executor (`backend/nod/executor.py`) writes to Telegram, Gmail and Calendar, and only for a card you approved.
- 5-second undo after every tap, and a receipt that links to the real message or event.
- A Telegram folder is a hard boundary. A blocked chat is cut on the first line of the handler, before any AI call, database row or log line. A test plants marker strings and looks for them everywhere.
- Your style comes from the current chat only. Nothing is stored for it.
- Photos never go to the AI unless you ask on the card.
- "What Helmi read today" shows counters per chat, never text.
- Pause any time from the glasses, the bot or the phone.
- Telegram through the official user API (Telethon), with paced sends and no bulk actions.
- No keys in the repository or in the plugin package; a secret scan of the full history is clean.

---

<a id="live-setup"></a>
## Path 2: self-host with your Telegram and your Google

**From clone to your first approved reply.**

### 1. Requirements

| Tool | Version |
|---|---|
| Python + [uv](https://docs.astral.sh/uv/) | 3.12 |
| Node + pnpm | 22 + 10 |
| Even Hub simulator and CLI | `npm i -g @evenrealities/evenhub-cli @evenrealities/evenhub-simulator` |
| or Even G2 | the Even app with Developer Mode on |
| A public https address | an ngrok static domain, your own domain, or `tools/tunnel.sh` (cloudflared, no account) |

### 2. Clone and install

```bash
git clone https://github.com/taefednu/helmi helmi && cd helmi
pnpm install
uv sync --directory backend
cp .env.example backend/.env          # keep the backend block
cp .env.example glasses/.env.local    # keep the VITE_NOD_* block
```

### 3. Fill in `backend/.env`

| Variable | What for | Where to get it | Example |
|---|---|---|---|
| `NOD_MODE` | `live` talks to real services | | `live` |
| `NOD_PORT` | backend port | | `8787` |
| `NOD_PUBLIC_URL` | your public https address; phone links, Google callback and bot buttons use it | ngrok / your domain | `https://helmi.example.com` |
| `NOD_TIMEZONE` | your time zone for calendar and promises | | `Asia/Tashkent` |
| `NOD_DB_PATH` | SQLite file | | `./data/nod.sqlite` |
| `ANTHROPIC_API_KEY` | triage, agents, drafts | console.anthropic.com → API Keys | `sk-ant-…` |
| `NOD_TRIAGE_MODEL` | triage, promises, voice command sorting | | `claude-haiku-5-5` |
| `NOD_AGENT_MODEL` | agents, drafts, building agents | | `claude-sonnet-5-5` |
| `NOD_HEAVY_MODEL` | heavy model, used only when switched on | | `claude-opus-5-5` |
| `TELEGRAM_API_ID`, `TELEGRAM_API_HASH` | your Telegram app | my.telegram.org → API development tools → create app | `1234567`, `abcd…` |
| `TELEGRAM_SESSION_PATH` | where the Telegram session is kept | | `./secrets/nod.session` |
| `TELEGRAM_BOT_TOKEN` | cards in a bot when the glasses are off | @BotFather → `/newbot` | `123:ABC…` |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | Calendar, Gmail, Drive | see step 3a | `…apps.googleusercontent.com` |
| `GOOGLE_REDIRECT_URI` | local OAuth callback | | `http://localhost:8787/google/callback` |
| `GOOGLE_TOKEN_PATH` | where the Google token is kept | | `./secrets/google_token.json` |
| `GOOGLE_CALENDAR_ID` | calendar for events | | `primary` |
| `STT_PROVIDER` | speech to text: `groq` or `openai` | | `groq` |
| `GROQ_API_KEY` / `OPENAI_API_KEY` | key of that provider | console.groq.com / platform.openai.com | |
| `NOD_GROUP_ALLOWLIST`, `NOD_CHAT_BLOCKLIST` | groups allowed, chats never read (comma-separated usernames or ids) | | |
| `NOD_PAIR_CONFIRM_HOSTS` | machines allowed to confirm a pairing code | | `127.0.0.1,::1` |
| `NOD_CORS_ORIGINS` | origins of the plugin | | `*` |

Every other setting has a working default; the full list is in `backend/nod/settings.py`.

#### 3a. Google OAuth

1. [Google Cloud Console](https://console.cloud.google.com/) → create a project.
2. APIs & Services → Library → enable **Gmail API**, **Google Calendar API**, **Google Drive API**.
3. OAuth consent screen → External. Add your Google account to Test users on the OAuth consent screen — Google requires this for apps in testing mode. Scopes:
   `calendar.events`, `calendar.readonly`, `drive.file`, `gmail.readonly`, `gmail.send` (all under `https://www.googleapis.com/auth/`).
4. Credentials → Create OAuth client ID → Web application. Authorized redirect URIs:
   - `http://localhost:8787/google/callback`
   - `<NOD_PUBLIC_URL>/google/callback`
5. Copy the client ID and secret into `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`.

### 4. Start the backend

```bash
uv run --directory backend uvicorn nod.app:app --host 0.0.0.0 --port 8787
curl -s http://localhost:8787/api/health
```

Then point your public address at port 8787 (for example `ngrok http 8787 --url <your static domain>`).

### 5. Start the plugin

**Simulator.** In `glasses/.env.local` set `VITE_NOD_MODE=live`, then:

```bash
pnpm -C glasses dev
pnpm sim
```

**Even G2.** Build a package that knows your backend address and install it through the Even app (Developer Mode):

```bash
cd glasses && HELMI_PUBLIC_URL=https://<your-domain> pnpm run pack   # writes glasses/helmi.ehpk
```

The address must be https. `pack` writes the API and WebSocket URLs and the network whitelist into a temporary manifest; `glasses/app.json` stays as it is. The package holds no keys.

### 6. First run

| # | Step | What you see |
|---|---|---|
| 1 | Open `http://localhost:8787/m/link` on the laptop, scan the QR with your phone | A QR code on the page |
| 2 | Connect Telegram: phone number and code, or QR plus cloud password | <img src="docs/readme/run_telegram.png" width="160"> |
| 3 | Pair the glasses: enter the code from the glasses on the phone | <img src="docs/readme/run_pair.png" width="160"> |
| 4 | Connect Google: Calendar, Gmail and Drive in one consent | <img src="docs/readme/run_google.png" width="160"> |
| 5 | The first minute: Helmi shows what it already found in your chats | <img src="docs/readme/run_onboarding.png" width="160"> |
| 6 | Create an agent in words and pick its Telegram folder | <img src="docs/readme/create_prompt.png" width="160"> |
| 7 | Watch the trial run, then Hire | <img src="docs/readme/hire.png" width="160"> |
| 8 | A message arrives → a card on the glasses → tap → 5-second undo → receipt | <img src="docs/readme/inbox_card.png" width="160"> |
| 9 | Someone asks to meet → Inbox hands it to Errands → one tap: reply + calendar event | <img src="docs/readme/errand_card.png" width="160"> |
| 10 | Edit the agent with one phrase, share it by link, pause Helmi | <img src="docs/readme/run_agent_page.png" width="160"> |

### 7. Troubleshooting

- **If Google answers 403** → enable Gmail API, Calendar API and Drive API in the same Cloud project, then connect Google again.
- **If Google says redirect_uri_mismatch** → add the exact `<NOD_PUBLIC_URL>/google/callback` to the OAuth client.
- **If you can't scan the Telegram QR because it is on the same phone** → sign in with your number and code instead.
- **If `/pair` answers 403** → confirm from the backend machine, or add your browser's address to `NOD_PAIR_CONFIRM_HOSTS`.
- **If the glasses show "offline"** → check `curl <NOD_PUBLIC_URL>/api/health` and that the package was built with that address.

---

<a id="how-it-works"></a>
## How it works

**Our own multi-agent runtime on the Anthropic SDK. Agents read and propose. A single executor acts, on approval.**

```mermaid
flowchart LR
  G2["Even G2"] <--> EA["Even app<br/>WebView + Even Hub SDK<br/>plugin: Vite + TypeScript"]
  EA <-->|"WebSocket + REST"| B
  P["Phone page /m"] <-->|"HTTPS"| B
  BOT["Telegram bot"] <--> B
  subgraph B["Helmi backend: FastAPI + SQLite"]
    I["ingest"] --> T["triage<br/>claude-haiku-5-5"] --> A["agent runtime<br/>claude-sonnet-5-5"] --> Q["card queue"]
    Q -->|"approved"| E["executor"]
  end
  TG["Telegram<br/>Telethon, your account"] --> I
  GM["Gmail"] --> I
  A <--> GO["Google Calendar + Drive"]
  A <--> STT["Speech to text<br/>Groq / OpenAI"]
  E -->|"after your tap"| TG
  E -->|"after your tap"| GM
  E -->|"after your tap"| GO
```

| Folder | Role |
|---|---|
| `glasses/` | the Even Hub plugin: screens, input, voice, network in `glasses/src/api/` only |
| `backend/` | FastAPI, Telethon, agent runtime, executor, bot, phone pages |
| `phone/` | the phone page assets |
| `tools/` | replay scenarios, end-to-end runner, sprite pipeline, tunnel |
| `docs/product/` | product spec and screen specs |

The queue lives in SQLite, so cards survive a backend restart and a sleeping WebView. An approved card runs once, even if the tap arrives twice.

| Role | Model |
|---|---|
| Triage, promises, sorting voice commands | `claude-haiku-5-5` |
| Agents, drafts, building and editing agents | `claude-sonnet-5-5` |
| Heavy reasoning, by flag `NOD_HEAVY_MODEL` | `claude-opus-5-5` |

---

## Quality

**The send rule, the privacy cut and the demo path are all under test.**

| Area | How it's verified | Number |
|---|---|---|
| Backend | pytest | 1086 tests |
| Glasses plugin | vitest | 1233 tests |
| End to end | replay of the whole demo path in the simulator, EN and RU | `RESULT: ok` × 2 |
| Types and lint | `tsc` strict + `noUncheckedIndexedAccess`, eslint, prettier, ruff, pyright | 0 errors |
| Secrets | secret scan over the full history | 0 findings |
| CI | GitHub Actions on every push | passing |

```bash
pnpm -C glasses typecheck && pnpm -C glasses lint && pnpm -C glasses test
uv run --directory backend ruff check . && uv run --directory backend pyright && uv run --directory backend pytest -q
```

---

<a id="built-for-heads-up"></a>
## Built for Heads Up 2026: judging map

**Track: AI Assistants & Work + Messaging & News. Also entered for Best Telegram integration.**

| Criterion | Weight | How Helmi answers it | Where to look |
|---|---|---|---|
| Usefulness on G2 | 30% | everyday moments (client chats, meeting negotiation, group noise) solved in a glance | [A team, not a bot](#a-team-not-a-bot), [video](https://youtu.be/Wmf8QOUKtFo) |
| Read & write | 25% | one sentence creates an agent; one tap sends a reply **and** books the meeting; drafts in your voice | [Hire an agent](#hire-an-agent-with-one-sentence) |
| Technical | 20% | own multi-agent runtime, executor-only writes, 1086 + 1233 tests, e2e EN/RU, CI | [How it works](#how-it-works), [Quality](#quality) |
| UX | 15% | one card = one decision, pixel characters, hold to speak | [Built for a glance](#built-for-a-glance) |
| Business & safety | 10% | approve-before-send, folder boundary, growth through shared agents | [Business](#business), [Trust](#trust--privacy) |
| **Best Telegram integration** | | your own account through the user API, a bot for cards without glasses, Telegram folders as agent scope, group quote-replies, agents shared by link | [What it does](#what-it-does) |

---

## Business

**Telegram runs the work of a huge number of people. Their glasses should run it too.**

- **Who:** founders, sales, freelancers and small businesses that sell and support clients in Telegram.
- **Early signal:** three early testers got Helmi as a zip, set it up in the simulator by themselves, and didn't want to stop using it.
- **Growth loop:** every shared agent is an invite. A friend taps the link and gets the agent, and Helmi with it.
- **Model (planned):** a free personal tier → Pro (more agents, Gmail, memory) → Teams (shared agents, admin rules) → an agent store with revenue share for creators.
- **Why now:** G2 and Even Hub opened a new surface next to your eyes, and agents became reliable enough to act after a single approval.

---

## Roadmap

| | |
|---|---|
| **Now** | A team you hire with a sentence |
| **Next** | Agent gallery: hire what others built · voice-triggered agents · scheduled agents · public Even Hub release |
| **Then** | Helmi for teams: shared agents, shared memory and tone, admin rules · Slack, Discord, WhatsApp |
| **Vision** | An agent store for G2: creators publish, users hire, revenue share · an open agent spec |

---

## Feature requests for Even

We built deep into the platform, and these five would let us go further:

1. **Background push for plugins.** A message from the plugin's server that G2 shows while the plugin is closed.
2. **Home-screen widgets.** A small dim block (next meeting, a counter) without opening an app.
3. **`openUrl` from the plugin WebView**, including `tg://`, to connect services on the same phone.
4. **A written WebView capability list:** `iframe` and `srcdoc`, `window.open`, cookies, `localStorage`, and storage that survives a simulator restart.
5. **Phone WebView input in the simulator automation API** (tap, type), so phone flows can be tested next to the glasses.

---

## What existed before Nov 23

- The official Even Hub SDK and the `evenhub-templates` skeleton: we kept `index.html`, the Vite and tsconfig setup, and rewrote the rest.
- Open-source libraries: Even Hub SDK, Telethon, FastAPI, the Anthropic SDK, pydantic, zod, Vite (full lists in `glasses/package.json` and `backend/pyproject.toml`).
- Pieces of the author's development tooling from earlier personal repositories: Claude Code hooks, skills and a base `CLAUDE.md`. These are development tools, not product code.

All product code (plugin, backend, agents, phone pages, replay, characters) was written from 23 to 29 November 2026. The commit history starts on 25 November.

---

## Team · Credits · License

**Ilian Turtygin**, solo founder & builder · [linkedin.com/in/ilianturtygin](https://linkedin.com/in/ilianturtygin)

Built with [Claude Code](https://claude.com/claude-code). Runs on Claude by Anthropic.

[MIT](LICENSE)
