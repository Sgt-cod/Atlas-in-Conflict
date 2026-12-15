"""Settings, feature flags and secret access.

Precedence for any value: env GN_<PATH> > config/settings.yaml.
Feature flags: env FF_<NAME> (empty string = unset) > settings.yaml `flags:`.
Secrets are read ONLY from the environment; their values are never logged.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Mapping

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
DATA_DIR = ROOT / "data"

_TRUE = {"1", "true", "yes", "on", "y"}
_FALSE = {"0", "false", "no", "off", "n"}

# Every secret name the code can read (used for log redaction + docs).
SECRET_NAMES = [
    "GEMINI_API_KEY", "PEXELS_API_KEY", "FISH_API_KEY", "FISH_VOICE_ID",
    "YOUTUBE_CREDENTIALS", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID",
    "CANAL_YOUTUBE_URL", "OPENVERSE_CLIENT_ID", "OPENVERSE_CLIENT_SECRET",
    "WIKIMEDIA_CONTACT",
]


class MissingSecret(RuntimeError):
    pass


def _to_bool(v: Any) -> bool | None:
    if isinstance(v, bool):
        return v
    s = str(v).strip().lower()
    if s in _TRUE:
        return True
    if s in _FALSE:
        return False
    return None


def _cast(raw: str, like: Any) -> Any:
    if isinstance(like, bool):
        b = _to_bool(raw)
        return like if b is None else b
    if isinstance(like, int):
        return int(raw)
    if isinstance(like, float):
        return float(raw)
    if isinstance(like, (list, dict)):
        return json.loads(raw)
    if raw.lower() in ("null", "none"):
        return None
    return raw


def load_yaml(name: str, config_dir: Path | None = None) -> Any:
    with open((config_dir or CONFIG_DIR) / name, encoding="utf-8") as f:
        return yaml.safe_load(f)


class Settings:
    def __init__(self, data: dict, env: Mapping[str, str] | None = None,
                 config_dir: Path | None = None):
        self.data = data
        self.env = os.environ if env is None else env
        self.config_dir = config_dir or CONFIG_DIR

    @classmethod
    def load(cls, env: Mapping[str, str] | None = None,
             config_dir: Path | None = None) -> "Settings":
        return cls(load_yaml("settings.yaml", config_dir), env, config_dir)

    # ── values ────────────────────────────────────────────────────────────
    def get(self, dotted: str, default: Any = None) -> Any:
        node: Any = self.data
        for part in dotted.split("."):
            if isinstance(node, dict) and part in node:
                node = node[part]
            else:
                node = default
                break
        raw = self.env.get("GN_" + dotted.upper().replace(".", "__"))
        if raw not in (None, ""):
            try:
                return _cast(raw, node)
            except (ValueError, json.JSONDecodeError):
                return node
        return node

    def flag(self, name: str) -> bool:
        raw = self.env.get("FF_" + name.upper())
        if raw not in (None, ""):
            b = _to_bool(raw)
            if b is not None:
                return b
        return bool(self.data.get("flags", {}).get(name, False))

    def fmt(self, name: str) -> dict:
        d = dict(self.data["formats"][name])
        for key, val in list(d.items()):
            d[key] = self.get(f"formats.{name}.{key}", val)
        return d

    # ── secrets ───────────────────────────────────────────────────────────
    def secret(self, name: str) -> str | None:
        v = self.env.get(name)
        return v.strip() if v and v.strip() else None

    def require(self, *names: str) -> dict[str, str]:
        missing = [n for n in names if not self.secret(n)]
        if missing:
            raise MissingSecret("Missing required secrets/env: " + ", ".join(missing))
        return {n: self.secret(n) for n in names}  # type: ignore[misc]

    # ── runtime switches ──────────────────────────────────────────────────
    def pipeline_enabled(self) -> bool:
        """Global kill switch: repo Variable PIPELINE_ENABLED=false stops every run."""
        raw = self.env.get("PIPELINE_ENABLED", "")
        b = _to_bool(raw) if raw else None
        return True if b is None else b

    def publish_enabled(self) -> bool:
        return self.flag("publish_enabled")
