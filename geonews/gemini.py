"""Gemini over plain REST (no SDK drift). Returns parsed JSON; callers validate it."""
from __future__ import annotations

import base64
import json
import re
import time
from typing import Any, Protocol

import requests

from .logging_setup import get_logger

log = get_logger("gemini")
BASE = "https://generativelanguage.googleapis.com/v1beta"


class GeminiError(RuntimeError):
    pass


class GeminiFatal(GeminiError):
    """Non-retryable API error (bad key, model removed, quota, ...). Must fail the run loudly, not skip stories."""


class LLM(Protocol):
    def generate_json(self, system: str, user: str, schema: dict | None = None, *,
                      images: list[bytes] | None = None) -> Any: ...


def _extract_json(text: str) -> Any:
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t, flags=re.I)
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", t, re.S)
        if m:
            return json.loads(m.group(0))
        raise


class GeminiClient:
    def __init__(self, api_key: str, model: str = "gemini-3.5-flash", temperature: float = 0.3,
                 max_output_tokens: int = 8192, thinking_budget: int | None = None, timeout: int = 150,
                 fallback_model: str | None = None):
        self.api_key, self.model = api_key, model
        self.temperature, self.max_output_tokens = temperature, max_output_tokens
        self.thinking_budget, self.timeout = thinking_budget, timeout
        self.calls = 0
        self.fallback_model = fallback_model or None
        self._fb_until = 0.0     # while now < this, use the fallback model

    def _payload(self, system: str, user: str, schema: dict | None, images: list[bytes] | None) -> dict:
        parts: list[dict] = [{"text": user}]
        for img in images or []:
            parts.append({"inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(img).decode()}})
        gen: dict[str, Any] = {"temperature": self.temperature, "maxOutputTokens": self.max_output_tokens,
                               "responseMimeType": "application/json"}
        if schema:
            gen["responseSchema"] = schema
        if self.thinking_budget is not None:
            gen["thinkingConfig"] = {"thinkingBudget": int(self.thinking_budget)}
        return {"systemInstruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": parts}], "generationConfig": gen}

    def generate_json(self, system: str, user: str, schema: dict | None = None, *,
                      images: list[bytes] | None = None) -> Any:
        headers = {"x-goog-api-key": self.api_key, "Content-Type": "application/json"}
        use_schema = schema
        last = "unknown"
        for attempt in range(5):
            self.calls += 1
            model = self.fallback_model if (self.fallback_model and time.time() < self._fb_until) else self.model
            url = f"{BASE}/models/{model}:generateContent"
            try:
                r = requests.post(url, headers=headers, json=self._payload(system, user, use_schema, images),
                                  timeout=self.timeout)
            except requests.RequestException as e:
                last = type(e).__name__
                time.sleep(2 ** attempt * 2)
                continue
            if r.status_code == 200:
                data = r.json()
                if data.get("promptFeedback", {}).get("blockReason"):
                    raise GeminiError(f"prompt blocked: {data['promptFeedback']['blockReason']}")
                cands = data.get("candidates") or []
                text = "".join(p.get("text", "") for p in (cands[0].get("content", {}).get("parts", []) if cands else []))
                if not text.strip():
                    last = f"empty response (finish={cands[0].get('finishReason') if cands else 'none'})"
                    continue
                try:
                    return _extract_json(text)
                except json.JSONDecodeError:
                    last = "invalid JSON from model"
                    continue
            if r.status_code == 400 and use_schema and "schema" in r.text.lower():
                log.warning("Gemini rejected responseSchema; retrying with JSON mode only")
                use_schema = None
                continue
            if r.status_code == 429:
                last = "HTTP 429"
                if self.fallback_model and model != self.fallback_model:
                    log.warning("Gemini 429 on %s → using fallback model %s for the next 90s", model, self.fallback_model)
                    self._fb_until = time.time() + 90   # quotas are per model; then go back to the stronger model
                    continue
                m = re.search(r"retry in ([0-9.]+)s", r.text)
                time.sleep(min(float(m.group(1)) + 2, 70) if m else 20 * (attempt + 1))
                continue
            if r.status_code in (500, 502, 503, 504):
                last = f"HTTP {r.status_code}"
                time.sleep(min(2 ** attempt * 3, 30))
                continue
            raise GeminiFatal(f"HTTP {r.status_code}: {r.text[:300]}")
        raise GeminiError(f"Gemini failed after retries ({last})")
