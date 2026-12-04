"""AstrBot adapter layer (``dota2tracker/platform.py``): events, message chains, sending, tips."""

from __future__ import annotations

import logging
from types import SimpleNamespace

import pytest

from dota2tracker.application.models import OutgoingMessage, RenderedImage

pytest.importorskip("astrbot.api.event")

LOG = logging.getLogger("dota2tracker.tests.platform")


def test_to_chain_and_chat_context():
    from dota2tracker.platform import chat_context, to_chain

    chain = to_chain(OutgoingMessage.of("hi", RenderedImage(b"png")))
    assert [type(c).__name__ for c in chain.chain] == ["Plain", "Image"]

    event = SimpleNamespace(
        unified_msg_origin="napcat:GroupMessage:100",
        is_private_chat=lambda: False,
        get_sender_id=lambda: "42",
        get_group_id=lambda: "100",
        get_platform_id=lambda: "napcat",
        get_platform_name=lambda: "aiocqhttp",
        get_sender_name=lambda: "Alice",
        get_self_id=lambda: "1",
        message_obj=SimpleNamespace(group=SimpleNamespace(group_name="G"), message_id=5),
    )
    chat = chat_context(event)
    assert (chat.umo, chat.platform_id, chat.channel_id, chat.user_id, chat.is_private) == (
        "napcat:GroupMessage:100",
        "napcat",
        "100",
        "42",
        False,
    )
    event.is_private_chat = lambda: True
    assert chat_context(event).channel_id == "private:42"


async def test_sender_and_tips_recall():
    from dota2tracker.platform import AstrBotSender, EventTips

    class Ctx:
        def __init__(self, fail=False):
            self.fail = fail
            self.sent = []

        async def send_message(self, umo, chain):
            if self.fail:
                raise RuntimeError("down")
            self.sent.append((umo, chain))
            return True

    ok = AstrBotSender(Ctx(), LOG)
    assert await ok.send("u", OutgoingMessage.of("x")) is True
    assert await ok.send("u", OutgoingMessage.of()) is False
    assert await AstrBotSender(Ctx(fail=True), LOG).send("u", OutgoingMessage.of("x")) is False

    actions = []

    class Bot:
        async def call_action(self, action, **kwargs):
            actions.append((action, kwargs))
            return {"message_id": 77} if action.startswith("send") else None

    event = SimpleNamespace(
        bot=Bot(),
        get_platform_name=lambda: "aiocqhttp",
        is_private_chat=lambda: False,
        get_group_id=lambda: "100",
        get_sender_id=lambda: "42",
    )
    tips = EventTips(event, recall=True, logger=LOG)
    await tips.send("wait")
    await tips.finish()
    assert actions == [("send_group_msg", {"group_id": 100, "message": "wait"}), ("delete_msg", {"message_id": 77})]

    plain = []

    async def send(chain):
        plain.append(chain)

    event = SimpleNamespace(get_platform_name=lambda: "aiocqhttp", send=send)
    tips = EventTips(event, recall=False, logger=LOG)
    await tips.send("wait")
    await tips.finish()
    assert len(plain) == 1


async def test_failed_tip_does_not_fail_the_command():
    from dota2tracker.platform import EventTips

    async def broken_send(chain):
        raise RuntimeError("rate limited")

    event = SimpleNamespace(get_platform_name=lambda: "telegram", send=broken_send)
    tips = EventTips(event, recall=True, logger=LOG)
    await tips.send("wait")  # must not raise
    await tips.finish()


async def test_chat_context_and_tips_treat_empty_group_id_as_private():
    from dota2tracker.platform import EventTips, chat_context

    actions = []

    class Bot:
        async def call_action(self, action, **kwargs):
            actions.append((action, kwargs))
            return {"message_id": 88} if action.startswith("send") else None

    event = SimpleNamespace(
        unified_msg_origin="kook:OtherMessage:42",
        bot=Bot(),
        is_private_chat=lambda: False,
        get_sender_id=lambda: "42",
        get_group_id=lambda: "",
        get_platform_id=lambda: "kook",
        get_platform_name=lambda: "aiocqhttp",
        get_sender_name=lambda: "Bob",
        get_self_id=lambda: "1",
        message_obj=SimpleNamespace(group=None, message_id=9),
    )
    chat = chat_context(event)
    assert chat.is_private is True
    assert chat.channel_id == "private:42"

    tips = EventTips(event, recall=True, logger=LOG)
    await tips.send("wait")
    await tips.finish()
    assert actions == [("send_private_msg", {"user_id": 42, "message": "wait"}), ("delete_msg", {"message_id": 88})]


async def test_tips_and_gateway_forward_self_id_for_multi_account_onebot():
    from dota2tracker.platform import EventTips, OneBotGateway

    actions = []

    class Bot:
        def __init__(self, clients=None):
            if clients is not None:
                self._wsr_api_clients = clients

        async def call_action(self, action, **kwargs):
            actions.append((action, kwargs))
            return {"message_id": 91} if action.startswith("send") else None

    # 1) raw_message["self_id"] present -> routed explicitly on send and recall.
    raw_event = SimpleNamespace(
        bot=Bot(),
        get_platform_name=lambda: "aiocqhttp",
        is_private_chat=lambda: False,
        get_group_id=lambda: "100",
        get_sender_id=lambda: "42",
        get_self_id=lambda: "2002",
        message_obj=SimpleNamespace(raw_message={"self_id": 2002}),
    )
    tips = EventTips(raw_event, recall=True, logger=LOG)
    await tips.send("wait")
    await tips.finish()
    assert actions == [
        ("send_group_msg", {"group_id": 100, "message": "wait", "self_id": 2002}),
        ("delete_msg", {"message_id": 91, "self_id": 2002}),
    ]

    # 2) Multi-bot _wsr_api_clients fallback via get_self_id(); single-bot omits self_id.
    actions.clear()
    multi_event = SimpleNamespace(
        bot=Bot({"1001": object(), "2002": object()}),
        get_platform_name=lambda: "aiocqhttp",
        is_private_chat=lambda: True,
        get_group_id=lambda: "",
        get_sender_id=lambda: "42",
        get_self_id=lambda: "2002",
    )
    tips = EventTips(multi_event, recall=True, logger=LOG)
    await tips.send("wait")
    await tips.finish()
    assert actions == [
        ("send_private_msg", {"user_id": 42, "message": "wait", "self_id": "2002"}),
        ("delete_msg", {"message_id": 91, "self_id": "2002"}),
    ]

    actions.clear()
    single_event = SimpleNamespace(
        bot=Bot({"1001": object()}),
        get_platform_name=lambda: "aiocqhttp",
        is_private_chat=lambda: False,
        get_group_id=lambda: "100",
        get_sender_id=lambda: "42",
        get_self_id=lambda: "1001",
    )
    tips = EventTips(single_event, recall=True, logger=LOG)
    await tips.send("wait")
    await tips.finish()
    assert actions == [("send_group_msg", {"group_id": 100, "message": "wait"}), ("delete_msg", {"message_id": 91})]

    # 3) OneBotGateway keeps direct call_action for <=1 client and iterates self_ids when >1.
    gw_calls = []

    class MultiClient:
        def __init__(self, clients, responses):
            self._wsr_api_clients = clients
            self._responses = responses

        async def call_action(self, action, **kwargs):
            gw_calls.append((action, kwargs))
            key = kwargs.get("self_id")
            outcome = self._responses[key]
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

    def make_ctx(client):
        platform = SimpleNamespace(meta=lambda: SimpleNamespace(name="aiocqhttp"), get_client=lambda: client)
        return SimpleNamespace(get_platform_inst=lambda pid: platform if pid == "qq" else None)

    single_client = MultiClient({"1001": object()}, {None: [{"user_id": 42}]})
    gw_single = OneBotGateway(make_ctx(single_client), LOG)
    assert await gw_single.group_member_ids("qq", "100") == {"42"}
    assert gw_calls == [("get_group_member_list", {"group_id": 100})]

    gw_calls.clear()
    multi_client = MultiClient(
        {"1001": object(), "2002": object()},
        {"1001": RuntimeError("not in group"), "2002": [{"user_id": 42}]},
    )
    gw_multi = OneBotGateway(make_ctx(multi_client), LOG)
    assert await gw_multi.group_member_ids("qq", "100") == {"42"}
    assert gw_calls == [
        ("get_group_member_list", {"group_id": 100, "self_id": "1001"}),
        ("get_group_member_list", {"group_id": 100, "self_id": "2002"}),
    ]

    profile_client = MultiClient(
        {"1001": object(), "2002": object()},
        {"1001": {}, "2002": {"card": "Alice", "nickname": "A"}},
    )
    profile = await OneBotGateway(make_ctx(profile_client), LOG).member_profile("qq", "100", "42")
    assert profile == {"nick": "Alice", "avatar": "https://q1.qlogo.cn/g?b=qq&nk=42&s=640"}

    # Empty list on non-member bot + exception on member bot propagates error so caller fails open.
    failing_client = MultiClient(
        {"1001": object(), "2002": object()},
        {"1001": [], "2002": RuntimeError("ws timeout")},
    )
    with pytest.raises(RuntimeError, match="ws timeout"):
        await OneBotGateway(make_ctx(failing_client), LOG).group_member_ids("qq", "100")
