"""Convert the archived Koishi locale files into the runtime JSON locales.

The archived project (``old/src/locales``) stores runtime texts in three YAML
files per language plus a constants JSON file. The AstrBot port keeps the same
nested key paths (``dota2tracker.*`` / ``commands.*``) so that translation keys
stored in historical data (e.g. match titles) stay valid.

Usage::

    python scripts/convert_locales.py
    python scripts/convert_locales.py --check

The script is idempotent: it rewrites ``dota2tracker/locales/*.json`` from the
archived sources plus ``ASTRBOT_OVERRIDES`` every time it runs.
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
TARGET_DIR = ROOT / "dota2tracker" / "locales"
LANGUAGES = ("zh-CN", "en-US")
MESSAGE_FILES = ("{lang}.yml", "{lang}.command.yml", "{lang}.template.yml")

#: Runtime keys added or intentionally overridden by the AstrBot port (see DEVELOPMENT.md §9).
ASTRBOT_OVERRIDES: dict[str, dict[str, Any]] = {
    "zh-CN": {
        "dota2tracker": {
            "logger": {
                "pending_expired": "比赛 {matchId} 已等待 {hours} 小时仍无法获取数据，放弃发布。",
                "publish_gave_up": "比赛 {matchId} 的战报连续 {attempts} 轮生成失败，已放弃向 {count} 个目标发布。",
            },
            "template": {
                "report": {
                    "daily": {
                        "plugin_name": "AstrBot Dota 2 Plugin",
                    }
                }
            },
            "platform_unsupported": "Dota2 Tracker 暂不支持当前平台。",
            "command_failed": "指令执行失败，请稍后再试。",
            "cli_help": {
                "command": "指令：{0}",
                "aliases": "别名：{0}。",
                "options": "可用的选项有：",
                "examples": "使用示例：",
                "subcommands": "可用的子指令有：",
            },
        },
        "commands": {
            "dota2tracker": {
                "common": {
                    "messages": {
                        "platform_not_supported": "当前平台（{platform}）暂不支持订阅。",
                    }
                }
            }
        },
    },
    "en-US": {
        "dota2tracker": {
            "logger": {
                "pending_expired": "Match {matchId} still has no data after {hours} hours; giving up.",
                "publish_gave_up": (
                    "Rendering the report of match {matchId} failed {attempts} times; "
                    "giving up on {count} destination(s)."
                ),
            },
            "template": {
                "report": {
                    "daily": {
                        "plugin_name": "AstrBot Dota 2 Plugin",
                    }
                }
            },
            "platform_unsupported": "Dota2 Tracker is not available on this platform.",
            "command_failed": "The command failed. Please try again later.",
            "cli_help": {
                "command": "Command: {0}",
                "aliases": "Aliases: {0}.",
                "options": "Available options:",
                "examples": "Examples:",
                "subcommands": "Available subcommands:",
            },
        },
        "commands": {
            "dota2tracker": {
                "common": {
                    "messages": {
                        "platform_not_supported": "Subscriptions are not available on this platform ({platform}).",
                    }
                }
            }
        },
    },
}


def _default_source_dir(root: Path = ROOT) -> Path:
    direct = root / "old" / "src" / "locales"
    if direct.is_dir():
        return direct
    git_marker = root / ".git"
    if git_marker.is_file():
        text = git_marker.read_text(encoding="utf-8").strip()
        if text.startswith("gitdir:"):
            gitdir = (root / text.split(":", 1)[1].strip()).resolve()
            if len(gitdir.parents) >= 3 and gitdir.parent.name == "worktrees":
                candidate = gitdir.parents[2] / "old" / "src" / "locales"
                if candidate.is_dir():
                    return candidate
    return direct


SOURCE_DIR = _default_source_dir()


def deep_merge(target: dict, source: dict) -> dict:
    for key, value in source.items():
        if isinstance(value, dict) and isinstance(target.get(key), dict):
            deep_merge(target[key], value)
        else:
            target[key] = value
    return target


def normalize(value):
    """Koishi stores every leaf as text; YAML may yield ints/bools."""
    if isinstance(value, dict):
        return {str(k): normalize(v) for k, v in value.items()}
    if isinstance(value, list):
        return [normalize(v) for v in value]
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value) if not isinstance(value, str) else value


def _overrides_match(actual: dict[str, Any], expected: dict[str, Any]) -> bool:
    for key, value in expected.items():
        if key not in actual:
            return False
        if isinstance(value, dict):
            if not isinstance(actual[key], dict) or not _overrides_match(actual[key], value):
                return False
        elif actual[key] != value:
            return False
    return True


def build_locale_payloads(source_dir: Path, lang: str) -> tuple[str, str]:
    messages: dict[str, Any] = {}
    for pattern in MESSAGE_FILES:
        path = source_dir / pattern.format(lang=lang)
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        deep_merge(messages, normalize(data))
    deep_merge(messages, copy.deepcopy(ASTRBOT_OVERRIDES.get(lang, {})))
    messages_text = json.dumps(messages, ensure_ascii=False, indent=2) + "\n"
    constants = json.loads((source_dir / f"{lang}.constants.json").read_text(encoding="utf-8"))
    constants_text = json.dumps(constants, ensure_ascii=False, indent=2) + "\n"
    return messages_text, constants_text


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Convert archived Koishi locales into AstrBot runtime JSON locales.")
    parser.add_argument("--check", action="store_true", help="Verify runtime JSON locales are up to date.")
    parser.add_argument("--source-dir", type=Path, default=None, help="Override old/src/locales directory.")
    parser.add_argument("--target-dir", type=Path, default=TARGET_DIR, help="Override dota2tracker/locales directory.")
    args = parser.parse_args(argv)

    explicit_source = args.source_dir is not None
    source_dir = args.source_dir if explicit_source else SOURCE_DIR
    target_dir: Path = args.target_dir

    if not source_dir.is_dir():
        if args.check and not explicit_source:
            stale: list[str] = []
            for lang in LANGUAGES:
                msg_path = target_dir / f"{lang}.json"
                const_path = target_dir / f"{lang}.constants.json"
                if not msg_path.is_file() or not const_path.is_file():
                    stale.append(lang)
                    continue
                data = json.loads(msg_path.read_text(encoding="utf-8"))
                json.loads(const_path.read_text(encoding="utf-8"))
                if not isinstance(data, dict) or not _overrides_match(data, ASTRBOT_OVERRIDES.get(lang, {})):
                    stale.append(lang)
            if stale:
                print("stale locales:", ", ".join(stale))
                return 1
            return 0
        print(f"source directory not found: {source_dir}", file=sys.stderr)
        return 1

    if args.check:
        stale = []
        for lang in LANGUAGES:
            expected_msg, expected_const = build_locale_payloads(source_dir, lang)
            msg_path = target_dir / f"{lang}.json"
            const_path = target_dir / f"{lang}.constants.json"
            if not msg_path.is_file() or msg_path.read_text(encoding="utf-8") != expected_msg:
                stale.append(f"{lang}.json")
            if not const_path.is_file() or const_path.read_text(encoding="utf-8") != expected_const:
                stale.append(f"{lang}.constants.json")
        if stale:
            print("stale locales:", ", ".join(stale))
            return 1
        return 0

    target_dir.mkdir(parents=True, exist_ok=True)
    for lang in LANGUAGES:
        messages_text, constants_text = build_locale_payloads(source_dir, lang)
        (target_dir / f"{lang}.json").write_text(messages_text, encoding="utf-8")
        (target_dir / f"{lang}.constants.json").write_text(constants_text, encoding="utf-8")
        print(f"converted {lang}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
