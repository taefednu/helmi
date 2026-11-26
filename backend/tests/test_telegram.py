import asyncio
import logging
from typing import Any

import pytest

from nod.adapters.telegram import LiveTelegramPort, TelegramLink, TelegramNotConnected
from nod.adapters.tg_client import TgClient, TgFloodWait
from nod.chat_policy import ChatInfo
from nod.settings import Settings
from tests.fake_tg import FakeTg


def cfg(**kw: Any) -> Settings:
    return Settings(_env_file=None, **kw)  # pyright: ignore[reportCallIssue]


async def connected_port(fake: FakeTg, **kw: Any) -> tuple[LiveTelegramPort, list[float]]:
    link = TelegramLink(fake)
    await link.start()
    sleeps: list[float] = []

    async def sleep(s: float) -> None:
        sleeps.append(s)

    return LiveTelegramPort(link, cfg(**kw), sleep=sleep), sleeps


async def test_pause_before_every_send_within_bounds() -> None:
    fake = FakeTg(authorized=True)
    port, sleeps = await connected_port(fake, tg_send_delay_min_ms=500, tg_send_delay_max_ms=1500)
    for _ in range(20):
        await port.send_message("1", "hi", 5)
    assert len(sleeps) == 20 and all(0.5 <= s <= 1.5 for s in sleeps)
    assert fake.sent[0] == ("1", "hi", 5)


async def test_short_flood_wait_retries_once() -> None:
    fake = FakeTg(authorized=True)
    fake.floods = [7]
    port, sleeps = await connected_port(fake, tg_floodwait_max_seconds=30)
    await port.send_message("1", "hi")
    assert sleeps[1] == 7 and len(fake.sent) == 1  # paused, waited 7 s, sent


async def test_second_flood_wait_is_not_retried() -> None:
    fake = FakeTg(authorized=True)
    fake.floods = [3, 3]
    port, _ = await connected_port(fake)
    with pytest.raises(TgFloodWait):
        await port.send_message("1", "hi")
    assert fake.sent == []


async def test_long_flood_wait_raises_without_waiting() -> None:
    fake = FakeTg(authorized=True)
    fake.floods = [31]
    port, sleeps = await connected_port(fake, tg_floodwait_max_seconds=30)
    with pytest.raises(TgFloodWait):
        await port.send_message("1", "hi")
    assert len(sleeps) == 1  # only the human pause


async def test_not_connected_port_raises_a_clear_reason() -> None:
    port = LiveTelegramPort(TelegramLink(None), cfg())
    for call in (
        port.send_message("1", "x"),
        port.is_chat_allowed("1"),
        port.resolve_chat_title("1"),
    ):
        with pytest.raises(TelegramNotConnected, match="Telegram not connected"):
            await call
    fake = FakeTg()  # configured but not signed in
    with pytest.raises(TelegramNotConnected):
        await LiveTelegramPort(TelegramLink(fake), cfg()).send_message("1", "x")
    assert fake.sent == []


async def test_is_chat_allowed_uses_the_policy() -> None:
    fake = FakeTg(authorized=True)
    fake.infos = {
        "1": ChatInfo("private", 1, 1),
        "2": ChatInfo("group", 2, -2, ("team",)),
        "3": ChatInfo("private", 3, 3),
    }
    fake.archived = {"3"}
    port, _ = await connected_port(fake)
    assert await port.is_chat_allowed("1")
    assert not await port.is_chat_allowed("2")  # group not in the allowlist
    assert not await port.is_chat_allowed("3")  # archived


async def settle() -> None:
    for _ in range(5):
        await asyncio.sleep(0)


async def test_qr_flow_expiry_recreates_then_authorizes() -> None:
    fake = FakeTg()
    seen: list[TgClient] = []

    async def on_connected(c: TgClient) -> None:
        seen.append(c)

    link = TelegramLink(fake, on_connected)
    await link.start()
    assert link.state == "login"
    await link.begin_login()
    await link.begin_login()  # idempotent: still one task
    await settle()
    assert link.qr_url == "tg://login?token=T1"
    fake.outcomes.put_nowait("timeout")
    await settle()
    assert fake.qr.recreated == 1 and link.qr_url == "tg://login?token=T2"
    fake.outcomes.put_nowait("ok")
    await settle()
    assert link.connected and link.qr_url is None and seen == [fake]


async def test_qr_flow_asks_for_2fa_password() -> None:
    fake = FakeTg()
    link = TelegramLink(fake)
    await link.start()
    await link.begin_login()
    fake.outcomes.put_nowait("password")
    await settle()
    assert link.state == "password"
    assert not await link.submit_password("wrong") and link.state == "password"
    assert await link.submit_password("right") and link.connected


async def test_already_authorized_session_connects_on_start() -> None:
    link = TelegramLink(FakeTg(authorized=True))
    await link.start()
    assert link.connected


async def test_password_and_qr_url_never_logged(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    fake = FakeTg()
    fake.password = "s3cret-pw"
    link = TelegramLink(fake)
    await link.start()
    await link.begin_login()
    fake.outcomes.put_nowait("password")
    await settle()
    await link.submit_password("s3cret-wrong")
    await link.submit_password("s3cret-pw")
    assert "s3cret" not in caplog.text and "token=T" not in caplog.text


def test_telethon_entities_map_to_chat_kinds() -> None:
    from telethon import types  # pyright: ignore[reportMissingTypeStubs]

    from nod.adapters.tg_client import chat_info_of

    def user(**kw: Any) -> ChatInfo:
        return chat_info_of(types.User(id=kw.pop("id", 5), **kw))

    assert user(username="amal").kind == "private" and user(username="amal").usernames == ("amal",)
    assert user(bot=True).kind == "bot"
    assert user(id=777000).kind == "service"
    assert user(is_self=True).is_self
    chan = types.Channel(id=9, title="c", photo=types.ChatPhotoEmpty(), date=None, broadcast=True)
    mega = types.Channel(id=9, title="g", photo=types.ChatPhotoEmpty(), date=None, megagroup=True)
    assert chat_info_of(chan).kind == "channel" and chat_info_of(chan).marked_id == -1000000000009
    assert chat_info_of(mega).kind == "group"  # event.is_channel would say True here
    old = types.Chat(
        id=4, title="o", photo=types.ChatPhotoEmpty(), participants_count=2, date=None, version=1
    )
    assert chat_info_of(old).kind == "group" and chat_info_of(old).marked_id == -4


def test_session_files_are_private(tmp_path: Any) -> None:
    import stat

    from nod.adapters.tg_client import lock_session

    d = tmp_path / "secrets"
    d.mkdir(mode=0o755)
    f = d / "nod.session"
    f.write_bytes(b"x")
    f.chmod(0o644)
    j = d / "nod.session-journal"
    j.write_bytes(b"x")
    j.chmod(0o644)
    lock_session(f)

    def mode(p: Any) -> int:
        return stat.S_IMODE(p.stat().st_mode)

    assert (mode(d), mode(f), mode(j)) == (0o700, 0o600, 0o600)
    fresh = tmp_path / "new" / "deep" / "a.session"
    lock_session(fresh)
    assert (mode(fresh.parent), mode(fresh)) == (0o700, 0o600)
    bare = tmp_path / "bare"  # Telethon appends the suffix itself
    lock_session(bare)
    assert mode(tmp_path / "bare.session") == 0o600


def test_qr_svg_scales_and_decodes() -> None:
    import io
    import re

    import segno
    import zxingcpp
    from PIL import Image

    from nod.tg_web import qr_svg

    url = "tg://login?token=AQAAAABn-abcdefghijklmnopqrstuvwxyz0123456789_ABCDEFG"
    svg = qr_svg(url)
    head = svg[: svg.index(">")]
    assert "viewBox" in head and "width=" not in head and "height=" not in head  # page sizes it
    side = segno.make(url, error="m").symbol_size(scale=1, border=4)[0]
    assert re.search(rf'viewBox="0 0 {side} {side}"', head)  # 4-module quiet zone included
    png = io.BytesIO()
    segno.make(url, error="m").save(png, kind="png", scale=8, border=4)
    found = zxingcpp.read_barcodes(Image.open(io.BytesIO(png.getvalue())))
    assert [b.text for b in found] == [url]


async def test_qr_refreshes_on_timer() -> None:
    fake = FakeTg()
    link = TelegramLink(fake, qr_refresh_seconds=25)
    await link.begin_login()
    await asyncio.sleep(0)
    assert link.qr_url is not None and 0 < link.qr_refresh_in() <= 25


async def test_phone_code_signs_in_and_stops_the_qr_flow() -> None:
    fake = FakeTg()
    link = TelegramLink(fake)
    await link.start()
    await link.begin_login()
    assert await link.submit_code(fake.phone, fake.code) == "failed"  # no code requested yet
    assert await link.send_code("+99") == "bad_phone"
    assert await link.send_code(fake.phone) is None
    assert await link.submit_code(fake.phone, "00000") == "wrong_code" and link.state == "login"
    fake.code_expired = True
    assert await link.submit_code(fake.phone, fake.code) == "expired"
    fake.code_expired = False
    assert await link.submit_code(fake.phone, fake.code) == "failed"  # the hash is spent: resend
    assert await link.send_code(fake.phone) is None
    assert await link.submit_code(fake.phone, fake.code) is None
    await settle()
    assert link.connected and link.qr_url is None and link._task is not None and link._task.done()  # pyright: ignore[reportPrivateUsage]


async def test_phone_code_then_2fa_password_and_flood() -> None:
    fake = FakeTg()
    fake.needs_2fa = True
    fake.code_floods = [30]
    link = TelegramLink(fake)
    await link.start()
    assert await link.send_code(fake.phone) == "flood"
    assert await link.send_code(fake.phone) is None
    assert await link.submit_code(fake.phone, fake.code) is None and link.state == "password"
    assert await link.submit_password("right") and link.connected


async def test_phone_and_code_never_logged(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    fake = FakeTg()
    fake.phone, fake.code = "+998901234567", "54321"
    link = TelegramLink(fake)
    await link.start()
    await link.send_code("+998900000000")
    await link.send_code(fake.phone)
    await link.submit_code(fake.phone, "11111")
    await link.submit_code(fake.phone, fake.code)
    assert not any(x in caplog.text for x in ("998901234567", "998900000000", "54321", "11111"))


# tz: NF-1
async def test_hanging_send_times_out_and_is_not_resent(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeTg(authorized=True)
    sent: list[int] = []

    async def hang(chat_id: str, text: str, reply_to: int | None) -> int:
        sent.append(1)
        await asyncio.Event().wait()
        return 0

    monkeypatch.setattr(fake, "send_text", hang)
    port, _ = await connected_port(fake, tg_send_timeout_seconds=0.01)
    with pytest.raises(TimeoutError):
        await port.send_message("1", "hi")
    assert sent == [1]  # a send is not idempotent: no automatic second try


# tz: INV-8
async def test_inv8_send_link_body_is_the_shared_link_body() -> None:
    from nod.adapters.tg_client import TelethonClient
    from nod.schemas import link_body

    got: list[str] = []

    class Stub:
        async def send_message(self, peer: Any, body: str, **kw: Any) -> Any:
            got.append(body)
            return type("M", (), {"id": 1})()

    c = TelethonClient.__new__(TelethonClient)
    c._c = Stub()  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage]
    await c.send_link("1", "https://x.y/z", "Как обещал:")
    await c.send_link("1", "https://x.y/z", None)
    assert got == [link_body("Как обещал:", "https://x.y/z"), "https://x.y/z"]
    assert got[0] == "Как обещал:\nhttps://x.y/z"


# tz: INV-8
@pytest.mark.parametrize(
    "text",
    [
        "**важно** и __так__",
        "`config` готов",
        "посмотри [тут](https://x.y)",
        "https://drive.google.com/file/d/1Ab__cD_e__F/view",
        "a * b * c, _x_, ~~y~~",
    ],
)
async def test_inv8_telethon_sends_text_without_markdown_parsing(text: str, tmp_path: Any) -> None:
    from nod.adapters.tg_client import TelethonClient

    s = cfg(
        TELEGRAM_API_ID="1",
        TELEGRAM_API_HASH="h",
        TELEGRAM_SESSION_PATH=str(tmp_path / "s" / "t.session"),
    )
    c = TelethonClient(s)
    assert c._c.parse_mode is None  # pyright: ignore[reportPrivateUsage]
    # the very call send_message makes with its default parse_mode
    sent: Any = await c._c._parse_message_text(text, ())  # pyright: ignore[reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]
    assert sent == (text, [])
