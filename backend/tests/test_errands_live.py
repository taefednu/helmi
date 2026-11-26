"""CP2 C5: errands wired into LiveIngest: spoken errand routing and replies (no triage)."""

from collections.abc import Callable, Generator, Sequence
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from nod.agent.inbox import InboxInput
from nod.agent.runtime import Draft, Image, Limits, StepHook, Tool
from nod.agent.triage import TriageResult, VoiceRoute
from nod.app import create_app
from nod.chat_policy import ChatInfo
from nod.live import LiveIngest
from nod.settings import Settings
from tests.fake_tg import FakeTg
from tests.test_live import FakeStt, msg
from tests.test_series import Clock


class ErrandRuntime:
    """Proposes one message through the errands tools; the inbox tool set is never used here."""

    def __init__(self) -> None:
        self.users: list[str] = []

    async def run(
        self, *, system: str, user: str, tools: Sequence[Tool], limits: Limits,
        on_step: StepHook | None = None, images: Sequence[Image] = (), agent: str = "",
    ) -> Draft | None:  # fmt: skip
        self.users.append(user)
        names = {t.name for t in tools}
        assert "propose_message" in names and "propose_reply" not in names
        out = await next(t for t in tools if t.name == "propose_message").run({"text": "Hi Alina"})
        assert out.action is not None
        return Draft("Errand", "Send it", [out.action])


@pytest.fixture
def live(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Generator[Callable[..., Any]]:
    stack: list[TestClient] = []
    monkeypatch.chdir(tmp_path)

    def make(kind: str) -> tuple[TestClient, LiveIngest, FakeTg, ErrandRuntime, list[str]]:
        s = Settings(
            _env_file=None, mode="live", db_path=":memory:", expiry_check_seconds=3600,  # pyright: ignore[reportCallIssue]
            tg_send_delay_min_ms=0, tg_send_delay_max_ms=0,
        )  # fmt: skip
        tg = FakeTg(authorized=True)
        tg.dialogs = [("7", "Amal")]
        tg.infos = {"7": ChatInfo("private", 7, 7, ("amal",))}
        rt, triaged = ErrandRuntime(), list[str]()

        async def triage_fn(inp: InboxInput) -> TriageResult:
            triaged.append(inp.chat_id)
            return TriageResult(needs_action=True, reason="r", kind="question")

        async def route_fn(text: str) -> VoiceRoute:
            return VoiceRoute(kind=kind, counterpart="Amal", goal="agree")  # type: ignore[arg-type]

        app = create_app(
            s,
            ingest_factory=lambda hub: LiveIngest(
                hub, FakeStt(), rt, triage_fn, route_fn, Clock(), False
            ),
            tg_client=tg,
        )
        c = TestClient(app, base_url="http://localhost:8787", client=("127.0.0.1", 50000))
        c.__enter__()
        stack.append(c)
        return c, app.state.hub.ingest, tg, rt, triaged

    yield make
    for c in stack:
        c.__exit__(None, None, None)


def test_f7_1_spoken_errand_becomes_item_with_first_message_card(live: Callable[..., Any]) -> None:
    c, ingest, _, rt, _ = live("errand")
    c.portal.call(ingest.command, "agree with Amal on Saturday")  # pyright: ignore[reportOptionalMemberAccess]
    hub = c.app.state.hub  # type: ignore[attr-defined]
    (item,) = c.portal.call(hub.items.by_agent, "errands")  # pyright: ignore[reportOptionalMemberAccess]
    assert item.state == "needs_you" and item.card_id and len(rt.users) == 1
    card = c.portal.call(hub.queue.get, item.card_id)  # pyright: ignore[reportOptionalMemberAccess]
    assert card.agent_id == "errands" and card.actions[0].chat_id == "7"


def test_plain_command_stays_a_command_card(live: Callable[..., Any]) -> None:
    c, ingest, _, rt, _ = live("command")
    c.portal.call(ingest.command, "what is the time")  # pyright: ignore[reportOptionalMemberAccess]
    hub = c.app.state.hub  # type: ignore[attr-defined]
    assert c.portal.call(hub.items.by_agent, "errands") == []  # pyright: ignore[reportOptionalMemberAccess]
    assert rt.users == []


def test_f7_2_reply_in_the_errand_chat_goes_to_errands_not_triage(live: Callable[..., Any]) -> None:
    c, ingest, tg, rt, triaged = live("errand")
    hub = c.app.state.hub  # type: ignore[attr-defined]
    c.portal.call(ingest.command, "agree with Amal")  # pyright: ignore[reportOptionalMemberAccess]
    for h in tg.handlers:
        c.portal.call(h, msg(msg_id=50, text="ok"))  # pyright: ignore[reportOptionalMemberAccess]
    c.portal.call(ingest.close_due)  # pyright: ignore[reportOptionalMemberAccess]
    ingest._clock = lambda: 1e9  # pyright: ignore[reportPrivateUsage]
    c.portal.call(ingest.close_due)  # pyright: ignore[reportOptionalMemberAccess]
    assert triaged == [] and len(rt.users) == 2 and 'kind="reply"' in rt.users[1]
    assert c.portal.call(hub.items.by_agent, "errands")  # pyright: ignore[reportOptionalMemberAccess]


# tz: INV-7
def test_paused_command_makes_no_route_call(live: Callable[..., Any]) -> None:
    c, ingest, _, rt, triaged = live("errand")
    routed: list[str] = []

    async def spy(text: str) -> VoiceRoute:
        routed.append(text)
        return VoiceRoute(kind="errand", counterpart="Amal", goal="agree")

    ingest.route_fn = spy
    ingest.hub.agent = "paused"
    c.portal.call(ingest.command, "agree with Amal on Saturday")  # type: ignore[union-attr]
    assert routed == [] and rt.users == [] and triaged == []
