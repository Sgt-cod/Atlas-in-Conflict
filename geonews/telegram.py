"""Telegram: review notifications and an optional ✅/❌ approval gate. Uses the NEW channel's bot/chat only."""
from __future__ import annotations

import json
import time
import uuid
from pathlib import Path

import requests

from .config import Settings
from .logging_setup import get_logger

log = get_logger("telegram")
MAX_VIDEO_BYTES = 48 * 1024 * 1024


class Telegram:
    def __init__(self, settings: Settings):
        sec = settings.require("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID")
        self.base = f"https://api.telegram.org/bot{sec['TELEGRAM_BOT_TOKEN']}"
        self.chat = sec["TELEGRAM_CHAT_ID"]

    def _post(self, method: str, **kw) -> dict:
        r = requests.post(f"{self.base}/{method}", timeout=120, **kw)
        try:
            data = r.json()
        except ValueError:
            data = {"ok": False, "description": r.text[:120]}
        if not data.get("ok"):
            raise RuntimeError(f"telegram {method} failed: {data.get('description')}")
        return data

    def send(self, text: str, reply_markup: dict | None = None) -> dict:
        payload = {"chat_id": self.chat, "text": text[:4000], "parse_mode": "HTML", "disable_web_page_preview": True}
        if reply_markup:
            payload["reply_markup"] = json.dumps(reply_markup)
        return self._post("sendMessage", data=payload)

    def send_video(self, path: Path, caption: str) -> bool:
        if Path(path).stat().st_size > MAX_VIDEO_BYTES:
            return False
        with open(path, "rb") as f:
            self._post("sendVideo", data={"chat_id": self.chat, "caption": caption[:1000], "supports_streaming": "true"}, files={"video": f})
        return True

    def ask_approval(self, text: str, timeout_s: int = 1500, poll_s: int = 6) -> str:
        """Returns 'approve' | 'reject' | 'timeout'. Buttons carry a per-run token so old buttons are ignored."""
        token = uuid.uuid4().hex[:8]
        try:
            ups = self._post("getUpdates", data={"offset": -1, "timeout": 0}).get("result", [])
            offset = (ups[-1]["update_id"] + 1) if ups else 0
        except Exception:  # noqa: BLE001
            offset = 0
        self.send(text, {"inline_keyboard": [[{"text": "✅ Publish", "callback_data": f"ok:{token}"},
                                              {"text": "❌ Reject", "callback_data": f"no:{token}"}]]})
        deadline = time.time() + timeout_s
        while time.time() < deadline:
            try:
                ups = self._post("getUpdates", data={"offset": offset, "timeout": poll_s}).get("result", [])
            except Exception as e:  # noqa: BLE001
                log.warning("getUpdates failed: %s", e)
                time.sleep(poll_s)
                continue
            for u in ups:
                offset = u["update_id"] + 1
                cq = u.get("callback_query")
                if cq and str(cq.get("message", {}).get("chat", {}).get("id")) == str(self.chat) and cq.get("data", "").endswith(token):
                    try:
                        self._post("answerCallbackQuery", data={"callback_query_id": cq["id"], "text": "Recorded"})
                    except Exception:  # noqa: BLE001
                        pass
                    return "approve" if cq["data"].startswith("ok:") else "reject"
        return "timeout"
