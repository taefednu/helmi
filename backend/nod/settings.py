"""Backend settings: the only place that reads the environment (backend env file)."""

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

# Resolved relative to this file so it works from any cwd (and on Windows).
_ENV_FILE = Path(__file__).resolve().parent.parent / ".env"

CsvList = Annotated[list[str], NoDecode]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=_ENV_FILE, extra="ignore", populate_by_name=True, case_sensitive=False
    )

    mode: Literal["mock", "live", "replay"] = Field("live", validation_alias="NOD_MODE")
    port: int = Field(8787, validation_alias="NOD_PORT")
    timezone: str = Field("Asia/Tashkent", validation_alias="NOD_TIMEZONE")
    ui_lang: Literal["en", "ru"] = Field("en", validation_alias="NOD_LANG")  # names of base agents
    db_path: Path = Field(Path("./data/nod.sqlite"), validation_alias="NOD_DB_PATH")
    # Chat policy (docs/product/spec.md §6): all private chats except the blocklist,
    # groups only from the allowlist.
    group_allowlist: CsvList = Field(default_factory=list, validation_alias="NOD_GROUP_ALLOWLIST")
    chat_blocklist: CsvList = Field(default_factory=list, validation_alias="NOD_CHAT_BLOCKLIST")
    phone_dialogs_max: int = Field(200, validation_alias="NOD_PHONE_DIALOGS_MAX")  # F16 picker cap
    upload_max_mb: int = Field(25, validation_alias="NOD_UPLOAD_MAX_MB")  # one upload, all files
    card_ttl_minutes: int = Field(120, validation_alias="NOD_CARD_TTL_MINUTES")
    recent_result_minutes: int = Field(10, validation_alias="NOD_RECENT_RESULT_MINUTES")
    # INV-5: how long card, receipt and errand texts stay in SQLite before they are deleted
    text_retention_hours: int = Field(48, validation_alias="NOD_TEXT_RETENTION_HOURS")
    # INV-5 (27.11): an open errand or promise keeps its text at most this long, then it is closed
    open_text_max_days: int = Field(14, validation_alias="NOD_OPEN_TEXT_MAX_DAYS")
    # F28: a digest of one group at most this often; a group over the member limit is read only
    # when the user picked it by hand
    group_digest_hours: float = Field(2.0, validation_alias="NOD_GROUP_DIGEST_HOURS")
    group_max_members: int = Field(200, validation_alias="NOD_GROUP_MAX_MEMBERS")
    expiry_check_seconds: float = Field(30, validation_alias="NOD_EXPIRY_CHECK_SECONDS")
    pair_code_ttl_minutes: int = Field(10, validation_alias="NOD_PAIR_CODE_TTL_MINUTES")
    pair_max_live_codes: int = Field(5, validation_alias="NOD_PAIR_MAX_LIVE_CODES")
    # Hard ceiling over all clients: keeps the 6-digit space sparse, so a typo on /pair is
    # very unlikely to hit someone else's code. Above it pair/start answers 503.
    pair_max_live_codes_total: int = Field(50, validation_alias="NOD_PAIR_MAX_LIVE_CODES_TOTAL")
    pair_max_fails: int = Field(5, validation_alias="NOD_PAIR_MAX_FAILS")
    # F25-3: model tokens one user may spend per local day (0 = no limit);
    # users.spend_limit_tokens_day wins
    spend_limit_tokens_day: int = Field(2_000_000, validation_alias="NOD_SPEND_LIMIT_TOKENS_DAY")
    # Only the laptop that runs the backend may confirm a pairing code (the glasses get the
    # code from /api/pair/start over the network, so confirm must not be reachable from there).
    pair_confirm_hosts: CsvList = Field(
        default_factory=lambda: ["127.0.0.1", "::1"], validation_alias="NOD_PAIR_CONFIRM_HOSTS"
    )
    # Phone page (/m) over an HTTPS tunnel: address from NOD_PUBLIC_URL or, if empty,
    # from the file tools/tunnel.sh writes. A one-time link signs the phone in for 30 days.
    public_url: str = Field("", validation_alias="NOD_PUBLIC_URL")
    public_url_file: Path = Field(Path("./data/public_url"), validation_alias="NOD_PUBLIC_URL_FILE")
    phone_link_ttl_minutes: int = Field(10, validation_alias="NOD_PHONE_LINK_TTL_MINUTES")
    phone_session_days: int = Field(30, validation_alias="NOD_PHONE_SESSION_DAYS")
    audio_max_bytes: int = Field(1_920_000, validation_alias="NOD_AUDIO_MAX_BYTES")  # 60 s PCM
    replay_scenario: Path = Field(
        Path("../tools/replay/demo.jsonl"), validation_alias="NOD_REPLAY_SCENARIO"
    )
    replay_time_scale: float = Field(1.0, validation_alias="NOD_REPLAY_TIME_SCALE")  # 0 = no delays
    # empty = the origin of NOD_PUBLIC_URL when one is set, else "*" (local dev); see app.py
    cors_origins: CsvList = Field(default_factory=list, validation_alias="NOD_CORS_ORIGINS")
    # T14: new users the bot's /start may create per local day, and the model tokens all users
    # together may spend per local day (0 = no limit)
    new_users_per_day: int = Field(50, validation_alias="NOD_NEW_USERS_PER_DAY")
    # sign-ins the Even plugin may start per minute, all callers together (the endpoint is public)
    plugin_signin_per_minute: int = Field(10, validation_alias="NOD_PLUGIN_SIGNIN_PER_MINUTE")
    # plugin sign-ins per local day (0 = no limit, unset = NOD_NEW_USERS_PER_DAY; the bot's count
    # does not include them) and minutes a waiting plugin user may stay before it is erased
    plugin_signins_per_day: int | None = Field(None, validation_alias="NOD_PLUGIN_SIGNINS_PER_DAY")
    # Telegram codes a waiting plugin user may ask for (send_code is a real SMS), and all users
    # together per minute (the endpoint is reachable through the tunnel)
    plugin_send_code_per_user: int = Field(3, validation_alias="NOD_PLUGIN_SEND_CODE_PER_USER")
    plugin_send_code_per_minute: int = Field(10, validation_alias="NOD_PLUGIN_SEND_CODE_PER_MINUTE")
    plugin_pending_ttl_min: int = Field(60, validation_alias="NOD_PLUGIN_PENDING_TTL_MIN")
    # extra minutes past the TTL a user who is mid sign-in (code or password awaited) is spared
    plugin_pending_grace_min: int = Field(15, validation_alias="NOD_PLUGIN_PENDING_GRACE_MIN")
    spend_limit_tokens_day_total: int = Field(
        50_000_000, validation_alias="NOD_SPEND_LIMIT_TOKENS_DAY_TOTAL"
    )

    anthropic_api_key: SecretStr = Field(SecretStr(""), validation_alias="ANTHROPIC_API_KEY")
    triage_model: str = Field("claude-haiku-5-5", validation_alias="NOD_TRIAGE_MODEL")
    agent_model: str = Field("claude-sonnet-5-5", validation_alias="NOD_AGENT_MODEL")
    heavy_model: str = Field("claude-opus-5-5", validation_alias="NOD_HEAVY_MODEL")
    # Agent loop limits (agent.md section Надёжность).
    triage_timeout_seconds: float = Field(5.0, validation_alias="NOD_TRIAGE_TIMEOUT_SECONDS")
    promise_timeout_seconds: float = Field(20.0, validation_alias="NOD_PROMISE_TIMEOUT_SECONDS")
    agent_timeout_seconds: float = Field(20.0, validation_alias="NOD_AGENT_TIMEOUT_SECONDS")
    agent_max_iterations: int = Field(6, validation_alias="NOD_AGENT_MAX_ITERATIONS")
    # F15: Anthropic web search for agents; live mode only (replay/mock have no network).
    web_search: bool = Field(True, validation_alias="NOD_WEB_SEARCH")
    web_search_max_uses: int = Field(
        3, validation_alias="NOD_WEB_SEARCH_MAX_USES"
    )  # per model call
    # F11/F12: one Sonnet call that writes an agent spec or rewrites its instruction.
    agent_build_timeout_seconds: float = Field(
        30.0, validation_alias="NOD_AGENT_BUILD_TIMEOUT_SECONDS"
    )
    # Series of messages = one thought (spec.md section 9): close after this much silence while
    # the sender is not typing, but never later than ``max`` after the first message.
    series_silence_seconds: float = Field(15.0, validation_alias="NOD_SERIES_SILENCE_SECONDS")
    series_max_seconds: float = Field(90.0, validation_alias="NOD_SERIES_MAX_SECONDS")
    # Errands (F7-5, F17-1): a waiting errand gets a nudge card after this many hours of silence;
    # at most this many nudges a day (local day of NOD_TIMEZONE).
    errand_nudge_hours: float = Field(24.0, validation_alias="NOD_ERRAND_NUDGE_HOURS")
    nudges_per_day: int = Field(3, validation_alias="NOD_NUDGES_PER_DAY")
    # Promises (F9): a doubtful detection creates nothing; times of the day (local) when the
    # message gave a day but no time; a snoozed promise comes back after this many minutes.
    promise_min_confidence: float = Field(0.7, validation_alias="NOD_PROMISE_MIN_CONFIDENCE")
    promise_mine_hour: int = Field(10, validation_alias="NOD_PROMISE_MINE_HOUR")
    promise_theirs_hour: int = Field(18, validation_alias="NOD_PROMISE_THEIRS_HOUR")
    promise_snooze_minutes: int = Field(60, validation_alias="NOD_PROMISE_SNOOZE_MINUTES")
    # a search word of a promise is one short word: a longer one is an echo of the message (INV-5)
    promise_keyword_max: int = Field(30, validation_alias="NOD_PROMISE_KEYWORD_MAX")
    # Before a meeting (F10): the card comes this many minutes ahead; the calendar is asked no
    # more often than every poll seconds.
    meeting_lead_minutes: int = Field(10, validation_alias="NOD_MEETING_LEAD_MINUTES")
    meeting_poll_seconds: float = Field(60.0, validation_alias="NOD_MEETING_POLL_SECONDS")
    # Undo window (spec.md section 9): an approved card waits this long before the executor.
    undo_seconds: float = Field(5.0, validation_alias="NOD_UNDO_SECONDS")

    # Helmi bot (Bot API): notifies the owner when a card waits and Helmi is closed. No token = off.
    telegram_bot_token: SecretStr = Field(SecretStr(""), validation_alias="TELEGRAM_BOT_TOKEN")
    bot_timeout_seconds: float = Field(5.0, validation_alias="NOD_BOT_TIMEOUT_SECONDS")
    bot_poll_seconds: int = Field(25, validation_alias="NOD_BOT_POLL_SECONDS")
    # F26a: HMAC key of the bot buttons. Empty: generated once and kept next to the DB file, so
    # buttons of old messages keep working after a restart (the file is under backend/data/).
    bot_callback_secret: SecretStr = Field(
        SecretStr(""), validation_alias="NOD_BOT_CALLBACK_SECRET"
    )
    bot_receipt_wait_seconds: int = Field(90, validation_alias="NOD_BOT_RECEIPT_WAIT_SECONDS")
    notify_batch_seconds: float = Field(120.0, validation_alias="NOD_NOTIFY_BATCH_SECONDS")

    telegram_api_id: str = Field("", validation_alias="TELEGRAM_API_ID")
    telegram_api_hash: SecretStr = Field(SecretStr(""), validation_alias="TELEGRAM_API_HASH")
    telegram_session_path: Path = Field(
        Path("./secrets/nod.session"), validation_alias="TELEGRAM_SESSION_PATH"
    )
    # Anti-ban (architecture.md section Telegram): a human pause before every send, and a
    # FloodWait longer than the cap fails the card instead of waiting/retrying blindly.
    tg_send_delay_min_ms: int = Field(500, validation_alias="NOD_TG_SEND_DELAY_MIN_MS")
    tg_send_delay_max_ms: int = Field(1500, validation_alias="NOD_TG_SEND_DELAY_MAX_MS")
    # Telegram's QR token lives ~30 s; refresh a bit earlier so a scan never hits a dying code.
    tg_qr_refresh_seconds: float = Field(25.0, validation_alias="NOD_TG_QR_REFRESH_SECONDS")
    tg_floodwait_max_seconds: int = Field(30, validation_alias="NOD_TG_FLOODWAIT_MAX_SECONDS")
    # NF-1: a send that hangs fails the card (the user may retry); never re-sent automatically.
    tg_send_timeout_seconds: float = Field(15.0, validation_alias="NOD_TG_SEND_TIMEOUT_SECONDS")
    # Voice messages above these are not downloaded (STT providers cap uploads at 25 MB).
    voice_max_bytes: int = Field(25 * 1024 * 1024, validation_alias="NOD_VOICE_MAX_BYTES")
    voice_max_seconds: int = Field(600, validation_alias="NOD_VOICE_MAX_SECONDS")
    # "Look at photo": a larger photo is not downloaded (the model API takes images up to 5 MB).
    download_timeout_seconds: float = Field(20.0, validation_alias="NOD_DOWNLOAD_TIMEOUT_SECONDS")
    photo_max_bytes: int = Field(3 * 1024 * 1024, validation_alias="NOD_PHOTO_MAX_BYTES")

    # Style samples (spec.md section 6): the user's own latest texts in the one chat being answered.
    # ``scan`` caps how many latest messages (both sides) one read looks through.
    style_max_messages: int = Field(50, validation_alias="NOD_STYLE_MAX_MESSAGES")
    style_scan_messages: int = Field(200, validation_alias="NOD_STYLE_SCAN_MESSAGES")

    # STT: STT_PROVIDER picks the live one; both keys may be set to compare providers.
    stt_provider: Literal["", "groq", "openai"] = Field("", validation_alias="STT_PROVIDER")
    groq_api_key: SecretStr = Field(SecretStr(""), validation_alias="GROQ_API_KEY")
    openai_api_key: SecretStr = Field(SecretStr(""), validation_alias="OPENAI_API_KEY")
    stt_model_groq: str = Field("whisper-large-v3-turbo", validation_alias="STT_MODEL_GROQ")
    stt_model_openai: str = Field("gpt-4o-transcribe", validation_alias="STT_MODEL_OPENAI")
    stt_timeout_seconds: float = Field(30.0, validation_alias="STT_TIMEOUT_SECONDS")
    stt_language_hint: str = Field("ru", validation_alias="STT_LANGUAGE_HINT")
    # Glasses PCM quieter than this RMS (s16 units, max 32768) is silence: not sent to STT,
    # which invents words on silence. Room noise is ~50-150, speech is ~1000+.
    voice_min_rms: float = Field(200.0, validation_alias="NOD_VOICE_MIN_RMS")

    # OAuth client of type "Web application" (docs/product/setup-google.md); both in backend/.env.
    google_client_id: str = Field("", validation_alias="GOOGLE_CLIENT_ID")
    google_client_secret: SecretStr = Field(SecretStr(""), validation_alias="GOOGLE_CLIENT_SECRET")
    google_redirect_uri: str = Field(
        "http://localhost:8787/google/callback", validation_alias="GOOGLE_REDIRECT_URI"
    )
    google_timeout_seconds: float = Field(10.0, validation_alias="GOOGLE_TIMEOUT_SECONDS")
    google_state_ttl_seconds: float = Field(600.0, validation_alias="GOOGLE_STATE_TTL_SECONDS")
    google_token_path: Path = Field(
        Path("./secrets/google_token.json"), validation_alias="GOOGLE_TOKEN_PATH"
    )
    google_calendar_id: str = Field("primary", validation_alias="GOOGLE_CALENDAR_ID")
    # Gmail (29.11): poll the Inbox for new mail from people; a poll takes at most `limit` mails,
    # a mail text longer than `body_chars` is cut before it reaches the agent.
    gmail_poll_seconds: float = Field(60.0, validation_alias="NOD_GMAIL_POLL_SECONDS")
    gmail_poll_limit: int = Field(5, validation_alias="NOD_GMAIL_POLL_LIMIT")
    gmail_body_chars: int = Field(4000, validation_alias="NOD_GMAIL_BODY_CHARS")
    gmail_thread_limit: int = Field(5, validation_alias="NOD_GMAIL_THREAD_LIMIT")
    # F13: the longest memory text an agent gets from one section (the rest is cut)
    memory_read_max_chars: int = Field(8000, validation_alias="MEMORY_READ_MAX_CHARS")
    # F13-4: the longest fact phrase an agent may propose (INV-5: a short phrase, not a message)
    memory_fact_max_chars: int = Field(200, validation_alias="MEMORY_FACT_MAX_CHARS")

    @property
    def web_search_enabled(self) -> bool:
        """Replay and mock never reach the network, so the tool is only offered in live mode."""
        return self.web_search and self.mode == "live" and self.web_search_max_uses > 0

    @field_validator(
        "group_allowlist", "chat_blocklist", "cors_origins", "pair_confirm_hosts", mode="before"
    )
    @classmethod
    def _split_csv(cls, v: Any) -> Any:
        if isinstance(v, str):
            return [p.strip() for p in v.split(",") if p.strip()]
        return v


@lru_cache
def get_settings() -> Settings:
    return Settings()  # pyright: ignore[reportCallIssue]  # fields filled from env aliases
