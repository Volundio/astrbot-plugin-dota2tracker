"""Static checks for the WebUI views and their i18n files."""

from __future__ import annotations

import importlib.util
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from dota2tracker.presentation.renderer import TEMPLATES

ROOT = Path(__file__).resolve().parent.parent
I18N = ROOT / ".astrbot-plugin" / "i18n"
VIEWS = ("overview", "subscriptions", "templates", "diagnostics")

_spec = importlib.util.spec_from_file_location("d2t_convert_locales", ROOT / "scripts" / "convert_locales.py")
convert_locales = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(convert_locales)


def _load(locale: str) -> dict:
    return json.loads((I18N / f"{locale}.json").read_text(encoding="utf-8"))


def _get(data, key):
    for part in key.split("."):
        if not isinstance(data, dict) or part not in data:
            return None
        data = data[part]
    return data


def _leaves(data, prefix=""):
    for key, value in data.items():
        if isinstance(value, dict):
            yield from _leaves(value, f"{prefix}{key}.")
        else:
            yield prefix + key


def test_generated_views_are_up_to_date():
    result = subprocess.run([sys.executable, str(ROOT / "scripts/views/build.py"), "--check"], capture_output=True)
    assert result.returncode == 0, result.stdout.decode()


def test_i18n_locales_have_same_keys():
    assert set(_leaves(_load("zh-CN"))) == set(_leaves(_load("en-US")))


@pytest.mark.parametrize("view", VIEWS)
def test_view_keys_exist(view):
    html = (ROOT / "views" / view / "index.html").read_text(encoding="utf-8")
    literal = set(re.findall(r'["\'](views\.[A-Za-z0-9_.\-]+)["\']', html))
    dynamic = set(re.findall(r"`(views\.[A-Za-z0-9_.]+)\.\$\{", html))
    assert literal
    for locale in ("zh-CN", "en-US"):
        data = _load(locale)
        assert isinstance(_get(data, f"views.{view}.title"), str)
        assert [k for k in literal if not isinstance(_get(data, k), str)] == []
        assert [k for k in dynamic if not isinstance(_get(data, k), dict)] == []


@pytest.mark.parametrize("view", VIEWS)
def test_views_do_not_touch_parent_or_storage(view):
    html = (ROOT / "views" / view / "index.html").read_text(encoding="utf-8")
    for forbidden in ("localStorage", "sessionStorage", "document.cookie", "window.parent", "window.top", "innerHTML"):
        assert forbidden not in html


def test_config_schema_is_translated():
    schema = json.loads((ROOT / "_conf_schema.json").read_text(encoding="utf-8"))
    for locale in ("zh-CN", "en-US"):
        config = _load(locale).get("config") or {}
        for key, item in schema.items():
            assert isinstance(_get(config, f"{key}.description"), str), (locale, key)
            if item["type"] == "object":
                for child in item["items"]:
                    assert isinstance(_get(config, f"{key}.{child}.description"), str), (locale, key, child)


def test_all_template_kinds_are_translated():
    kinds = {spec.kind for spec in TEMPLATES.values()} | {"misc"}
    assert {"help", "members", "hero_of_the_day"} <= kinds
    for locale in ("zh-CN", "en-US"):
        data = _load(locale)
        for kind in kinds:
            label = _get(data, f"views.templates.kinds.{kind}")
            assert isinstance(label, str) and label.strip(), (locale, kind)
            if kind in ("members", "hero_of_the_day"):
                assert label != kind, (locale, kind)


@pytest.mark.parametrize("view", VIEWS)
def test_all_view_banner_variants_have_css_rules(view):
    html = (ROOT / "views" / view / "index.html").read_text(encoding="utf-8")
    style = re.search(r"<style>([\s\S]*?)</style>", html).group(1)
    root_block = re.search(r":root\s*\{([^}]*)\}", style).group(1)
    dark_block = re.search(r'html\[data-theme="dark"\]\s*\{([^}]*)\}', style).group(1)
    for var in ("--info:", "--info-bg:"):
        assert var in root_block, (view, "light", var)
        assert var in dark_block, (view, "dark", var)
    for variant in set(re.findall(r'class:\s*"banner\s+([a-z0-9_-]+)"', html)):
        assert re.search(rf"\.banner\.{re.escape(variant)}\s*\{{", style), (view, variant)


def test_runtime_locales_are_up_to_date():
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts/convert_locales.py"), "--check"],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_convert_locales_preserves_astrbot_overrides_and_check_mode(tmp_path):
    src = tmp_path / "src"
    dst = tmp_path / "dst"
    src.mkdir()
    for lang in ("zh-CN", "en-US"):
        (src / f"{lang}.yml").write_text(
            yaml.safe_dump({"dota2tracker": {"existing": f"base-{lang}"}}, allow_unicode=True),
            encoding="utf-8",
        )
        (src / f"{lang}.command.yml").write_text("{}", encoding="utf-8")
        (src / f"{lang}.template.yml").write_text(
            yaml.safe_dump(
                {"dota2tracker": {"template": {"report": {"daily": {"plugin_name": "Koishi Dota 2 Plugin"}}}}},
                allow_unicode=True,
            ),
            encoding="utf-8",
        )
        (src / f"{lang}.constants.json").write_text(
            json.dumps({"dota2tracker": {"const": lang}}, ensure_ascii=False),
            encoding="utf-8",
        )

    assert convert_locales.main(["--source-dir", str(src), "--target-dir", str(dst)]) == 0
    assert convert_locales.main(["--check", "--source-dir", str(src), "--target-dir", str(dst)]) == 0

    for lang in ("zh-CN", "en-US"):
        generated = json.loads((dst / f"{lang}.json").read_text(encoding="utf-8"))
        assert generated["dota2tracker"]["existing"] == f"base-{lang}"
        assert generated["dota2tracker"]["template"]["report"]["daily"]["plugin_name"] == "AstrBot Dota 2 Plugin"
        for leaf in _leaves(convert_locales.ASTRBOT_OVERRIDES[lang]):
            assert _get(generated, leaf) == _get(convert_locales.ASTRBOT_OVERRIDES[lang], leaf), (lang, leaf)

    # Drift in a generated locale file must cause --check to fail.
    drifted = json.loads((dst / "zh-CN.json").read_text(encoding="utf-8"))
    drifted["dota2tracker"]["template"]["report"]["daily"]["plugin_name"] = "Koishi Dota 2 Plugin"
    (dst / "zh-CN.json").write_text(json.dumps(drifted, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    assert convert_locales.main(["--check", "--source-dir", str(src), "--target-dir", str(dst)]) == 1


def test_subscriptions_view_rank_and_post_import_banner(tmp_path):
    html = (ROOT / "views" / "subscriptions" / "index.html").read_text(encoding="utf-8")
    # Static structure checks (always run even without node).
    render_import_body = re.search(r"function renderImport\(\)\s*\{([\s\S]*?)\n\}", html).group(1)
    assert render_import_body.index("!state.preview.dryRun") < render_import_body.index("if (!state.importFile)")

    node = shutil.which("node")
    if not node:
        pytest.skip("node binary unavailable for JS VM behavioral check")

    inline_script = re.findall(r"<script>([\s\S]*?)</script>", html)[-1]
    harness = r"""
const fs = require("fs");
const vm = require("vm");

const i18nZh = JSON.parse(fs.readFileSync(process.argv[1], "utf8"));
const i18nEn = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const scriptSource = fs.readFileSync(process.argv[3], "utf8");

function lookup(obj, path) {
  let cur = obj;
  for (const part of path.split(".")) {
    if (!cur || typeof cur !== "object" || !(part in cur)) return "";
    cur = cur[part];
  }
  return typeof cur === "string" ? cur : "";
}

class FakeNode {
  constructor(tag) {
    this.tag = tag;
    this.className = "";
    this.textContent = "";
    this.value = "";
    this.checked = false;
    this.disabled = false;
    this.attrs = {};
    this.children = [];
    this.listeners = {};
  }
  get firstChild() { return this.children[0] || null; }
  appendChild(child) { this.children.push(child); return child; }
  append(...items) { for (const c of items) this.appendChild(c); }
  removeChild(child) {
    const i = this.children.indexOf(child);
    if (i >= 0) this.children.splice(i, 1);
    return child;
  }
  remove() {}
  focus() {}
  click() {}
  setAttribute(k, v) { this.attrs[k] = v; }
  addEventListener(type, fn) { (this.listeners[type] = this.listeners[type] || []).push(fn); }
  querySelectorAll() { return []; }
}

function createEnv(dict, localeName) {
  const elements = {};
  const getEl = (id) => (elements[id] = elements[id] || new FakeNode("div"));
  const bridge = {
    t: (key, fallback) => lookup(dict, key) || fallback || "",
    getLocale: () => localeName,
    ready: async () => {},
    onContext: () => {},
    apiGet: async () => ({ channels: [], orphanPlayers: [], locales: ["zh-CN", "en-US"] }),
    apiPost: async () => ({ channels: [], orphanPlayers: [], locales: ["zh-CN", "en-US"] }),
    upload: async () => ({
      dryRun: false,
      channelsAdded: 2,
      channelsSkipped: 1,
      playersAdded: 3,
      playersSkipped: 0,
      invalid: 4,
    }),
    download: async () => {},
  };
  const ctx = {
    window: { AstrBotPluginView: bridge },
    document: {
      documentElement: { lang: localeName },
      body: new FakeNode("body"),
      activeElement: null,
      getElementById: getEl,
      createElement: (tag) => new FakeNode(tag),
      createTextNode: (text) => { const n = new FakeNode("#text"); n.textContent = text; return n; },
      addEventListener: () => {},
      removeEventListener: () => {},
    },
    Node: FakeNode,
    Intl,
    Number,
    String,
    Boolean,
    Object,
    Math,
    Date,
    Promise,
    setTimeout: () => 0,
  };
  vm.createContext(ctx);
  const exportCode = "\n;globalThis.__exports = { rankText, renderImport, resetImport, state, elements: null };";
  vm.runInContext(scriptSource + exportCode, ctx);
  ctx.__exports.elements = elements;
  return ctx.__exports;
}

const zh = createEnv(i18nZh, "zh-CN");
const en = createEnv(i18nEn, "en-US");

const out = {
  zhUnknownNull: zh.rankText(null),
  zhUnknownEmpty: zh.rankText({}),
  zhUnknownUncal: zh.rankText({ rank: null, leader: null }),
  zhUnknownZero: zh.rankText({ rank: 0, leader: null }),
  zhUnknownBad: zh.rankText({ rank: 95, leader: null }),
  zhUnknownNeg: zh.rankText({ rank: -54, leader: null }),
  zhLegend4: zh.rankText({ rank: 54, leader: null }),
  zhImmortal: zh.rankText({ rank: 80, leader: null }),
  zhImmortalTop: zh.rankText({ rank: 80, leader: 125 }),
  zhFallbackObj: zh.rankText({ medal: 6, star: 2 }),
  zhFallbackTop: zh.rankText({ medal: 8, leaderboard: 42 }),
  enUnknownUncal: en.rankText({ rank: null, leader: null }),
  enLegend4: en.rankText({ rank: 54, leader: null }),
  enImmortal: en.rankText({ rank: 80, leader: null }),
  enImmortalTop: en.rankText({ rank: 80, leader: 125 }),
};

// Simulate post-applyImport state: importFile cleared to null, preview holds dryRun: false result.
zh.state.importFile = null;
zh.state.preview = {
  dryRun: false,
  channelsAdded: 2,
  channelsSkipped: 1,
  playersAdded: 3,
  playersSkipped: 0,
  invalid: 4,
};
zh.renderImport();
const box = zh.elements.importResult;
out.bannerCount = box.children.length;
out.bannerClass = box.children[0] ? box.children[0].className : "";
out.bannerText = box.children[0] ? box.children[0].textContent : "";

zh.resetImport();
out.afterResetCount = box.children.length;

process.stdout.write(JSON.stringify(out));
"""
    temp_js = tmp_path / "subscriptions_inline.js"
    temp_js.write_text(inline_script, encoding="utf-8")
    proc = subprocess.run(
        [node, "-e", harness, str(I18N / "zh-CN.json"), str(I18N / "en-US.json"), str(temp_js)],
        capture_output=True,
        text=True,
        check=True,
    )
    out = json.loads(proc.stdout)
    assert out["zhUnknownNull"] == "未知"
    assert out["zhUnknownEmpty"] == "未知"
    assert out["zhUnknownUncal"] == "未知"
    assert out["zhUnknownZero"] == "未知"
    assert out["zhUnknownBad"] == "未知"
    assert out["zhUnknownNeg"] == "未知"
    assert out["zhLegend4"] == "传奇 4 星"
    assert out["zhImmortal"] == "冠绝一世"
    assert out["zhImmortalTop"] == "冠绝一世 #125"
    assert out["zhFallbackObj"] == "万古流芳 2 星"
    assert out["zhFallbackTop"] == "冠绝一世 #42"
    assert out["enUnknownUncal"] == "Unknown"
    assert out["enLegend4"] == "Legend 4★"
    assert out["enImmortal"] == "Immortal"
    assert out["enImmortalTop"] == "Immortal #125"
    assert out["bannerCount"] == 1
    assert out["bannerClass"] == "banner ok"
    assert "导入完成：新增频道 2，跳过 1；新增绑定 3，跳过 0。" in out["bannerText"]
    assert "另有 4 条记录格式无效，已忽略。" in out["bannerText"]
    assert out["afterResetCount"] == 0
