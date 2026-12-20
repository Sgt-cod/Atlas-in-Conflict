"""Per-scene narration. Fish Audio (if FISH_API_KEY + FISH_VOICE_ID) → Edge TTS fallback. 'silent' for tests."""
from __future__ import annotations

import asyncio
import math
import os
import struct
import time
import wave
from pathlib import Path

import requests

from .config import Settings
from .logging_setup import get_logger
from .textutil import word_count

log = get_logger("tts")


class TTSError(RuntimeError):
    pass


def audio_duration(path: str | Path) -> float:
    p = str(path)
    if p.endswith(".wav"):
        with wave.open(p) as w:
            return w.getnframes() / w.getframerate()
    from moviepy import AudioFileClip
    c = AudioFileClip(p)
    try:
        return float(c.duration)
    finally:
        c.close()


def _silent(text: str, out: Path) -> Path:
    out = out.with_suffix(".wav")
    secs = max(1.5, word_count(text) / 2.6)
    sr = 16000
    with wave.open(str(out), "w") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        n = int(secs * sr)
        w.writeframes(b"".join(struct.pack("<h", int(300 * math.sin(2 * math.pi * 220 * i / sr))) if i % 40000 < 200 else struct.pack("<h", 0) for i in range(n)))
    return out


def _fish(text: str, out: Path, key: str, voice: str, model: str | None, speed: float) -> Path:
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    if model:
        headers["model"] = model
    payload = {"text": text, "reference_id": voice, "format": "mp3", "prosody": {"speed": speed}}
    last = "unknown"
    for attempt in range(3):
        try:
            r = requests.post("https://api.fish.audio/v1/tts", json=payload, headers=headers, timeout=180)
            if r.status_code == 200 and len(r.content) > 2000:
                out.write_bytes(r.content)
                if audio_duration(out) >= 0.8:
                    return out
                last = "invalid audio"
            elif r.status_code in (400, 401, 402, 403, 422):
                raise TTSError(f"Fish Audio HTTP {r.status_code}: {r.text[:160]}")  # retrying will not help
            else:
                last = f"HTTP {r.status_code}"
        except TTSError:
            raise
        except Exception as e:  # noqa: BLE001
            last = type(e).__name__
        time.sleep(4 * (attempt + 1))
    raise TTSError(f"Fish Audio failed ({last})")


def _edge(text: str, out: Path, voice: str, rate: str) -> Path:
    import edge_tts

    async def go():
        await edge_tts.Communicate(text, voice, rate=rate).save(str(out))

    last = "unknown"
    for attempt in range(4):            # Microsoft's endpoint drops connections now and then; a retry usually works
        try:
            out.unlink(missing_ok=True)
            asyncio.run(go())
            last = ""
            break
        except Exception as e:  # noqa: BLE001
            last = type(e).__name__
            log.warning("Edge TTS attempt %d/4 failed (%s)", attempt + 1, last)
            time.sleep(3 * (attempt + 1))
    if last:
        raise TTSError(f"Edge TTS failed ({last})")
    if not out.exists() or out.stat().st_size < 1000 or audio_duration(out) < 0.8:
        raise TTSError("Edge TTS produced invalid audio")
    return out


class Narrator:
    def __init__(self, settings: Settings, provider: str | None = None):
        self.s = settings
        self.provider = provider or settings.get("tts.provider", "auto")
        self.fish_key, self.fish_voice = settings.secret("FISH_API_KEY"), settings.secret("FISH_VOICE_ID")
        self.fish_model = settings.secret("FISH_MODEL") or os.environ.get("FISH_MODEL") or settings.get("tts.fish_model") or None
        self.fish_ok = bool(self.fish_key and self.fish_voice)
        self.fish_dead = False          # set after a key/credit/voice error so we stop calling Fish for the rest of the run

    def _order(self) -> list[str]:
        p = self.provider
        if p == "silent":
            return ["silent"]
        if p == "fish":
            return ["fish"]
        if p == "edge":
            return ["edge"]
        return ["fish", "edge"] if self.fish_ok else ["edge"]

    def say(self, text: str, out_base: Path) -> tuple[Path, float, str]:
        errs = []
        for prov in self._order():
            try:
                if prov == "silent":
                    p = _silent(text, out_base)
                elif prov == "fish":
                    if not self.fish_ok or self.fish_dead:
                        raise TTSError("Fish Audio not configured" if not self.fish_ok else "Fish Audio disabled for this run (earlier error)")
                    p = _fish(text, out_base.with_suffix(".mp3"), self.fish_key, self.fish_voice, self.fish_model,
                              self.s.get("tts.fish_speed", 1.0))
                else:
                    p = _edge(text, out_base.with_suffix(".mp3"), self.s.get("tts.edge_voice"), self.s.get("tts.edge_rate", "+0%"))
                return p, audio_duration(p), prov
            except TTSError as e:
                if prov == "fish" and any(f"HTTP {c}" in str(e) for c in (400, 401, 402, 403, 422)):
                    self.fish_dead = True
                errs.append(str(e))
                log.warning("TTS provider %s failed: %s", prov, e)
        raise TTSError("all TTS providers failed: " + "; ".join(errs))