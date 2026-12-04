"""Smoke tests for ``main.py`` wiring with a fake AstrBot context and events."""

from __future__ import annotations

import importlib
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = "astrbot_plugin_dota2tracker_under_test"

pytest.importorskip("astrbot.api.star")


def load_main():
    """Import ``main.py`` the way AstrBot does: as a submodule of the plugin package."""
    if PACKAGE not in sys.modules:
        spec = importlib.util.spec_from_file_location(
            PACKAGE, ROOT / "__init__.py", submodule_search_locations=[str(ROOT)]
        )
        module = importlib.util.module_from_spec(spec)
        sys.modules[PACKAGE] = module
    return importlib.import_module(f"{PACKAGE}.main")


class FakePlatform:
    def __init__(self, platform_id: str, name: str) -> None:
        self._meta = SimpleNamespace(id=platform_id, name=name)

    def meta(self):
        return self._meta

    def get_client(self):
        return None


class FakeContext:
    def __init__(self) -> None:
        self.platform_manager = SimpleNamespace(platform_insts=[FakePlatform("napcat", "aiocqhttp")])
        self.registered_web_apis: list[tuple] = []
        self.sent: list[tuple] = []

    def register_web_api(self, route, handler, methods, desc):
        self.registered_web_apis.append((route, handler, methods, desc))

    def get_config(self, umo=None):
        return {}

    def get_platform_inst(self, platform_id):
        return next((p for p in self.platform_manager.platform_insts if p.meta().id == platform_id), None)

    async def send_message(self, umo, chain):
        self.sent.append((umo, chain))
        return True


class FakeResult:
    """Stands in for AstrBot's MessageEventResult (records ``use_t2i``)."""

    def __init__(self, kind, payload):
        self.kind, self.payload, self.t2i = kind, payload, None

    def use_t2i(self, value):
        self.t2i = value
        return self

    def __iter__(self):
        return iter((self.kind, self.payload))


class FakeEvent:
    def __init__(self, text: str, *, platform: str = "aiocqhttp", private: bool = False, user: str = "42") -> None:
        self.text = text
        self.platform = platform
        self.private = private
        self.user = user
        self.unified_msg_origin = (
            f"napcat:{'FriendMessage' if private else 'GroupMessage'}:{user if private else '100'}"
        )
        self.message_obj = SimpleNamespace(group=None, message_id="1")
        self.stopped = False
        self.sent: list = []

    def is_private_chat(self):
        return self.private

    def get_sender_id(self):
        return self.user

    def get_group_id(self):
        return "" if self.private else "100"

    def get_platform_id(self):
        return "napcat"

    def get_platform_name(self):
        return self.platform

    def get_sender_name(self):
        return "Alice"

    def get_self_id(self):
        return "1"

    def get_message_str(self):
        return self.text

    def plain_result(self, text):
        return FakeResult("plain", text)

    def chain_result(self, chain):
        return FakeResult("chain", chain)

    def stop_event(self):
        self.stopped = True

    async def send(self, chain):
        self.sent.append(chain)


@pytest.fixture
async def plugin(tmp_path, monkeypatch):
    from astrbot.api.star import StarTools

    main = load_main()
    monkeypatch.setattr(
        StarTools, "get_data_dir", classmethod(lambda cls, name=None: tmp_path / "data" / "plugin_data" / "x")
    )
    instance = main.Dota2TrackerPlugin(FakeContext(), {"stratz_api_token": "token"})
    await instance.initialize()
    yield instance
    await instance.terminate()


async def collect(gen):
    return [item async for item in gen]


def texts(results):
    out = []
    for kind, payload in results:
        out.append(payload if kind == "plain" else "".join(getattr(c, "text", "") for c in payload))
    return out


async def test_web_api_routes_registered(plugin):
    routes = {route for route, *_ in plugin.context.registered_web_apis}
    assert "/astrbot_plugin_dota2tracker/status" in routes
    assert "/astrbot_plugin_dota2tracker/templates/preview" in routes
    assert len(routes) == 17
    assert plugin.services.scheduler.running  # platforms already loaded -> started in initialize


async def test_subscribe_via_alias_and_koishi_name(plugin):
    event = FakeEvent("订阅本群")
    results = await collect(plugin.cmd_subscribe(event))
    # AstrBot's text-to-image option must not replace the plugin's own replies/images.
    assert results and all(r.t2i is False for r in results)
    result = texts(results)
    assert result and event.stopped
    again = texts(await collect(plugin.cmd_subscribe(FakeEvent("dota2tracker.subscribe"))))
    assert again != result  # "already subscribed" text
    channel = (await plugin.services.db.list_channels())[0]
    assert channel.umo == "napcat:GroupMessage:100" and channel.platform == "napcat"

    status = await plugin.admin.status()
    assert status["platforms"] == {"onebot": True, "running": ["aiocqhttp"]}
    assert status["counts"]["subscribed_channels"] == 1


def _command_filters():
    from astrbot.core.star.filter.command import CommandFilter
    from astrbot.core.star.filter.command_group import CommandGroupFilter
    from astrbot.core.star.star_handler import star_handlers_registry

    module = f"{PACKAGE}.main"
    found = []
    for metadata in star_handlers_registry:
        if metadata.handler_module_path != module:
            continue
        for event_filter in metadata.event_filters:
            assert not isinstance(event_filter, CommandGroupFilter)
            if isinstance(event_filter, CommandFilter):
                found.append((metadata.handler_name, event_filter))
    return found


async def test_each_command_has_a_single_handler(plugin):
    from dota2tracker.commands.registry import COMMANDS

    names = [name for _, f in _command_filters() for name in f.get_complete_command_names()]
    assert len(names) == len(set(names))
    for spec in COMMANDS:
        assert names.count(spec.legacy_name) == 1
        assert all(names.count(alias) == 1 for alias in spec.aliases)
    assert "dota2tracker" in names  # root overview


async def test_renamed_command_still_parses_arguments(plugin):
    event_filter = dict(_command_filters())["cmd_bind"]
    original = (event_filter.command_name, set(event_filter.alias))
    try:
        event_filter.command_name, event_filter.alias = "bd", {"绑"}
        event_filter._cmpl_cmd_names = None
        assert sorted(plugin._command_names("bind")) == ["bd", "绑"]
        captured = {}

        async def fake_run(key, chat, raw, tips):
            captured["raw"] = raw
            return
            yield

        plugin.services.commands.run = fake_run
        await collect(plugin.cmd_bind(FakeEvent("bd 123 小明")))
        assert captured["raw"] == "123 小明"
    finally:
        event_filter.command_name, event_filter.alias = original
        event_filter._cmpl_cmd_names = None


async def test_help_option_and_root_overview(plugin):
    [text] = texts(await collect(plugin.cmd_bind(FakeEvent("绑定 -h"))))
    assert text.startswith("指令：dota2tracker.bind <steam_id> [nick_name]")
    assert "使用示例：" in text and "    绑定 123456789" in text
    [text] = texts(await collect(plugin.cmd_query_match(FakeEvent("查询比赛 --help"))))
    assert "可用的选项有：" in text and "-p, --parse" in text
    [text] = texts(await collect(plugin.cmd_root(FakeEvent("dota2tracker"))))
    assert "可用的子指令有：" in text and "dota2tracker.hero-of-the-day" in text


async def test_storage_failure_is_not_leaked_to_chat(plugin):
    await plugin.services.db.close()
    [text] = texts(await collect(plugin.cmd_unbind(FakeEvent("取消绑定"))))
    assert text == "指令执行失败，请稍后再试。"
    assert "database" not in text


async def test_other_platforms_work(plugin):
    event = FakeEvent("订阅本群", platform="discord")
    result = texts(await collect(plugin.cmd_subscribe(event)))
    assert result and event.stopped
    [channel] = await plugin.services.db.list_channels()
    assert channel.platform_type == "discord"


async def test_denylisted_platform_is_rejected(plugin, monkeypatch):
    binding = sys.modules[f"{PACKAGE}.dota2tracker.application.binding"]
    monkeypatch.setattr(binding, "UNSUPPORTED_PLATFORM_TYPES", ("webchat",))
    [(kind, text)] = await collect(plugin.cmd_subscribe(FakeEvent("订阅本群", platform="webchat")))
    assert kind == "plain" and text
    assert await plugin.services.db.list_channels() == []


async def test_web_api_wrapper_maps_errors(plugin):
    view = plugin._wrap(plugin._api_subscriptions)
    response = await view()
    assert response.status_code == 200

    async def broken():
        raise RuntimeError("secret token")

    response = await plugin._wrap(broken)()
    assert response.status_code == 500 and b"secret" not in response.body


# --------------------------------------------------------- 1.1.2 (low priority)
async def test_terminate_removes_routes_and_closed_service_answers_503(tmp_path, monkeypatch):
    from astrbot.api.star import StarTools

    main = load_main()
    monkeypatch.setattr(StarTools, "get_data_dir", classmethod(lambda cls, name=None: tmp_path / "d" / "p" / "x"))
    context = FakeContext()
    context.registered_web_apis.append(("/other_plugin/x", object(), ["GET"], ""))
    instance = main.Dota2TrackerPlugin(context, {"stratz_api_token": "token"})
    await instance.initialize()
    status_view = next(api[1] for api in context.registered_web_apis if api[0].endswith("/status"))
    await instance.terminate()
    assert [api[0] for api in context.registered_web_apis] == ["/other_plugin/x"]
    response = await status_view()  # a request that raced the unload
    assert response.status_code == 503 and b"plugin_unavailable" in response.body


async def test_oversized_upload_is_rejected_before_parsing(plugin, monkeypatch):
    main = sys.modules[f"{PACKAGE}.main"]

    class HugeRequest:
        def __init__(self):
            self.headers = {"content-length": str(50 * 1024 * 1024)}

        async def files(self):
            raise AssertionError("the body must not be parsed")

    monkeypatch.setattr(main, "request", HugeRequest())
    with pytest.raises(main.AdminError, match="import_too_large"):
        await plugin._read_upload()


async def test_tracking_starts_when_the_first_platform_loads(tmp_path, monkeypatch):
    from astrbot.api.star import StarTools

    main = load_main()
    monkeypatch.setattr(StarTools, "get_data_dir", classmethod(lambda cls, name=None: tmp_path / "d" / "p" / "y"))
    context = FakeContext()
    context.platform_manager.platform_insts = []  # reloaded while no adapter runs
    instance = main.Dota2TrackerPlugin(context, {"stratz_api_token": "token"})
    try:
        await instance.initialize()
        assert not instance.services.scheduler.running
        context.platform_manager.platform_insts.append(FakePlatform("napcat", "aiocqhttp"))
        await instance.on_platform_loaded()
        assert instance.services.scheduler.running
    finally:
        await instance.terminate()


# ------------------------------------------ DATA-1, DATA-2, DATA-5, RT-1/7/9
async def test_unsupported_platform_stops_event_propagation(plugin, monkeypatch):
    binding = sys.modules[f"{PACKAGE}.dota2tracker.application.binding"]
    monkeypatch.setattr(binding, "UNSUPPORTED_PLATFORM_TYPES", ("webchat",))

    sub_event = FakeEvent("订阅本群", platform="webchat")
    await collect(plugin.cmd_subscribe(sub_event))
    assert sub_event.stopped

    root_event = FakeEvent("dota2tracker", platform="webchat")
    await collect(plugin.cmd_root(root_event))
    assert root_event.stopped


async def test_services_proxy_password_redaction_and_invalid_proxy_fallback(tmp_path, monkeypatch):
    import httpx
    from astrbot.api.star import StarTools

    main = load_main()
    monkeypatch.setattr(StarTools, "get_data_dir", classmethod(lambda cls, name=None: tmp_path / "d" / "p" / "s"))
    config_cls = sys.modules[f"{PACKAGE}.dota2tracker.config"].PluginConfig
    services_cls = sys.modules[f"{PACKAGE}.dota2tracker.plugin"].Services
    platform_cls = sys.modules[f"{PACKAGE}.dota2tracker.plugin"].Platform

    cfg = config_cls(stratz_api_token="tok1234", proxy_address="http://user:MyP%40ssword99@127.0.0.1:7890")
    s = services_cls(cfg, [], tmp_path / "s1", main.PLUGIN_LOGGER, platform_cls(None, FakeContext()))
    try:
        assert "MyP%40ssword99" not in s.reporter.redact("err MyP%40ssword99")
        assert "MyP@ssword99" not in s.reporter.redact("err MyP@ssword99")
    finally:
        await s.close()

    # Bypass load_config to hit Services.__post_init__ with an httpx.InvalidURL proxy directly.
    bad_cfg = config_cls(stratz_api_token="tok1234", proxy_address="http://user:SecretPort")
    issues = []
    s2 = services_cls(bad_cfg, issues, tmp_path / "s2", main.PLUGIN_LOGGER, platform_cls(None, FakeContext()))
    try:
        assert [(i.field, i.code) for i in issues] == [("proxy_address", "rejected")]
    finally:
        await s2.close()

    # Non-proxy error when proxy_address is empty must NOT be misattributed to proxy_address.
    def boom_build(self, proxy):
        raise ValueError("not a proxy error")

    monkeypatch.setattr(services_cls, "_build_clients", boom_build)
    no_proxy_issues = []
    with pytest.raises(ValueError, match="not a proxy error"):
        services_cls(
            config_cls(stratz_api_token="tok1234", proxy_address=""),
            no_proxy_issues,
            tmp_path / "s3",
            main.PLUGIN_LOGGER,
            platform_cls(None, FakeContext()),
        )
    assert no_proxy_issues == []
    assert httpx.InvalidURL is not None


async def test_services_open_concurrency_early_command_and_closing_guards(tmp_path, monkeypatch):
    import asyncio

    from astrbot.api.star import StarTools

    main = load_main()
    monkeypatch.setattr(StarTools, "get_data_dir", classmethod(lambda cls, name=None: tmp_path / "d" / "p" / "r"))
    instance = main.Dota2TrackerPlugin(FakeContext(), {"stratz_api_token": "token"})
    status_view = next(api[1] for api in instance.context.registered_web_apis if api[0].endswith("/status"))

    # Before initialize() completes, WebUI gets 503 while early commands await open() cleanly.
    assert (await status_view()).status_code == 503
    restore_calls = 0
    orig_restore = instance.services.polling.restore

    async def counted_restore():
        nonlocal restore_calls
        restore_calls += 1
        await asyncio.sleep(0.02)
        await orig_restore()

    instance.services.polling.restore = counted_restore
    cmd_event = FakeEvent("订阅本群")
    _, _, cmd_out = await asyncio.gather(
        instance.initialize(),
        instance.on_platform_loaded(),
        collect(instance.cmd_subscribe(cmd_event)),
    )
    assert restore_calls == 1
    assert texts(cmd_out) and cmd_event.stopped
    assert (await status_view()).status_code == 200

    # Once closing starts (even before db.close runs), _wrap returns 503 and commands bail cleanly.
    instance.services.closing = True
    assert (await status_view()).status_code == 503
    closing_event = FakeEvent("dota2tracker")
    assert await collect(instance.cmd_root(closing_event)) == []
    assert closing_event.stopped
    await instance.terminate()
    assert instance.services.static_data._stopped is True


async def test_web_api_int_rejects_bool_and_upload_closes_handles(plugin, monkeypatch):
    main = sys.modules[f"{PACKAGE}.main"]
    for bad in (True, False, 1.5, float("inf"), None, "abc"):
        with pytest.raises(main.AdminError, match="invalid_id"):
            plugin._int({"id": bad}, "id")
    assert plugin._int({"id": 7}, "id") == 7
    assert plugin._int({"id": "7"}, "id") == 7

    class BrokenFormRequest:
        def __init__(self):
            self.headers = {}

        async def files(self):
            raise RuntimeError("not multipart")

    monkeypatch.setattr(main, "request", BrokenFormRequest())
    with pytest.raises(main.AdminError, match="import_missing_file") as exc_info:
        await plugin._read_upload()
    assert exc_info.value.status == 400

    class FakeUpload:
        def __init__(self, filename: str, content: bytes = b"{}") -> None:
            self.filename = filename
            self._content = content
            self.closed = False

        async def read(self, size: int = -1) -> bytes:
            return self._content[:size] if size >= 0 else self._content

        async def close(self) -> None:
            self.closed = True

    bad_file = FakeUpload("notes.txt")
    extra_file = FakeUpload("extra.json")

    class MultiFiles:
        def keys(self):
            return ["file", "extra"]

        def getlist(self, key):
            return [bad_file] if key == "file" else [extra_file]

        def get(self, key):
            return bad_file if key == "file" else None

    class BadExtRequest:
        def __init__(self):
            self.headers = {}

        async def files(self):
            return MultiFiles()

    monkeypatch.setattr(main, "request", BadExtRequest())
    with pytest.raises(main.AdminError, match="import_invalid_extension"):
        await plugin._read_upload()
    assert bad_file.closed and extra_file.closed
