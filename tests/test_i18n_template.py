"""The i18n template interpreter must render exactly like @satorijs/element."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from dota2tracker.i18n.service import I18nService
from dota2tracker.i18n.template import parse_template, render_html, render_text, satori_trim

CASES = json.loads((Path(__file__).parent / "fixtures" / "satori_reference.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", CASES, ids=[c["src"][:24] for c in CASES])
def test_matches_satori_markup_and_plain(case):
    assert render_html(case["src"], case["ctx"]) == case["markup"]
    assert render_text(case["src"], case["ctx"]) == case["plain"]


def test_satori_trim_only_removes_newline_whitespace():
    assert satori_trim("  text  ") == "  text  "
    assert satori_trim("\n  text \n ") == "text"
    assert satori_trim("line1\nline2\n") == "line1\nline2"


def test_unknown_identifiers_are_falsy_and_safe():
    nodes = parse_template("{#if __import__}x{:else}y{/if}", {})
    assert [n.content for n in nodes] == ["y"]
    assert render_text("{#if a.b.c}x{/if}", {"a": None}) == ""
    assert render_text("{(1 + 2) * 3}", {}) == "9"


def test_non_ascii_and_escaped_string_literals_in_expressions():
    assert render_text('{name || "未知"}', {"name": ""}) == "未知"
    assert render_html('{name || "未知"}', {"name": ""}) == "未知"
    assert render_text("{#if tag === '冠绝一世'}升段{:else}普通{/if}", {"tag": "冠绝一世"}) == "升段"
    escaped = render_text(r'{"中文\n\"引号\"\'单引\'\\斜杠\t\r\b\f\v\0\x41\u4e2d\uD83D\uDE00"}', {})
    assert escaped == "中文\n\"引号\"'单引'\\斜杠\t\r\b\f\v\0A中😀"
    # Malformed escapes fail closed like JS SyntaxError rather than raising out of render_text.
    assert render_text(r'{"\uZZZZ"}', {}) == ""
    assert render_text(r'{"\xZZ"}', {}) == ""
    assert render_text(r'{"\uD800"}', {}) == ""


def test_t_html_escapes_constant_positional_params_while_keeping_raw_tags(tmp_path, i18n):
    for locale in ("zh-CN", "en-US"):
        (tmp_path / f"{locale}.json").write_text("{}", encoding="utf-8")
        (tmp_path / f"{locale}.constants.json").write_text(
            json.dumps({"custom": {"badge": "前缀<b>{0}</b>后缀"}}, ensure_ascii=False),
            encoding="utf-8",
        )
    svc = I18nService(locales_dir=tmp_path)
    payload = '<img src=x onerror="alert(1)">&\'x'
    assert svc.t("zh-CN", "custom.badge", [payload]) == f"前缀<b>{payload}</b>后缀"
    rendered = svc.t_html("zh-CN", "custom.badge", [payload])
    assert str(rendered) == "前缀<b>&lt;img src=x onerror=&#34;alert(1)&#34;&gt;&amp;&#39;x</b>后缀"
    assert str(svc.t_html("zh-CN", "custom.badge", [0])) == "前缀<b></b>后缀"
    # Built-in constant HTML tags remain raw when no untrusted param is injected.
    token = i18n.t_html("zh-CN", "dota2tracker.template.item_token.attack_range")
    assert "<font color='#7d7d7d'>" in str(token)
