"""Telegram: review notifications and an optional ✅/❌ approval gate. Uses the NEW channel's bot/chat only."""
from __future__ import annotations

import html
import json
import re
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
        """POST with retries: Telegram answers 429 (flood control) when several messages go out within a second."""
        last = "unknown"
        for attempt in range(4):
            for fp in (kw.get("files") or {}).values():
                if hasattr(fp, "seek"):
                    fp.seek(0)
            try:
                r = requests.post(f"{self.base}/{method}", timeout=120, **kw)
            except (requests.ConnectionError, requests.Timeout) as e:
                last = type(e).__name__
                time.sleep(2 * (attempt + 1))
                continue
            try:
                data = r.json()
            except ValueError:
                data = {"ok": False, "description": r.text[:120]}
            if data.get("ok"):
                return data
            last = str(data.get("description"))
            if r.status_code == 429 or r.status_code >= 500:
                wait = (data.get("parameters") or {}).get("retry_after", 2 * (attempt + 1))
                log.warning("telegram %s: %s (retry in %ss)", method, last, wait)
                time.sleep(min(float(wait) + 1, 35))
                continue
            break
        raise RuntimeError(f"telegram {method} failed: {last}")

    def send(self, text: str, reply_markup: dict | None = None) -> dict:
        payload = {"chat_id": self.chat, "text": text[:4000], "parse_mode": "HTML", "disable_web_page_preview": True}
        if reply_markup:
            payload["reply_markup"] = json.dumps(reply_markup)
        try:
            return self._post("sendMessage", data=payload)
        except RuntimeError as e:
            if "parse entities" not in str(e):
                raise
            log.warning("HTML parse error, resending as plain text")
            payload.pop("parse_mode")
            payload["text"] = html.unescape(re.sub(r"</?[a-z][^>]*>", "", text))[:4000]
            return self._post("sendMessage", data=payload)

    def send_video(self, path: Path, caption: str) -> bool:
        if Path(path).stat().st_size > MAX_VIDEO_BYTES:
            return False
        with open(path, "rb") as f:
            self._post("sendVideo", data={"chat_id": self.chat, "caption": html.unescape(caption.replace("<b>", "").replace("</b>", ""))[:1000], "supports_streaming": "true"}, files={"video": f})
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
                if cq and cq.get("data", "").endswith(token):
                    try:
                        self._post("answerCallbackQuery", data={"callback_query_id": cq["id"], "text": "Recorded"})
                    except Exception:  # noqa: BLE001
                        pass
                    return "approve" if cq["data"].startswith("ok:") else "reject"
        return "timeout"