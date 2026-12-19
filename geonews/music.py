"""Quiet background music bed, mixed under the narration with FFmpeg.

Order of preference:
  1. any .mp3/.wav/.m4a/.ogg you drop in  assets/music/  (royalty-free tracks only! e.g. YouTube Audio Library)
  2. a built-in synthesized "newsroom" bed (generated here, no copyright, no download needed)
Any failure leaves the original video untouched.
"""
from __future__ import annotations

import json
import math
import random
import subprocess
import wave
from pathlib import Path

import numpy as np

from .config import Settings
from .logging_setup import get_logger

log = get_logger("music")
SR = 44100
EXTS = {".mp3", ".wav", ".m4a", ".ogg", ".aac", ".flac"}


def synth_bed(path: Path, bpm: float = 92.0) -> Path:
    """40-second seamless-ish loop: soft minor pads + muted pulse (Am – F – C – G, 4 bars each)."""
    beat = 60.0 / bpm
    bar = 4 * beat
    chords = [(110.00, 164.81, 220.00, 261.63),   # Am
              (87.31, 174.61, 220.00, 261.63),    # F
              (130.81, 196.00, 261.63, 329.63),   # C
              (98.00, 196.00, 246.94, 293.66)]    # G
    chord_len = 4 * bar
    total = chord_len * len(chords)
    n = int(total * SR)
    t = np.arange(n) / SR
    out = np.zeros((2, n), dtype=np.float64)
    fade = 0.9
    for ci, notes in enumerate(chords):
        t0, t1 = ci * chord_len, (ci + 1) * chord_len
        i0, i1 = int(t0 * SR), int(t1 * SR)
        tt = t[i0:i1]
        L = np.zeros_like(tt)
        R = np.zeros_like(tt)
        for k, f in enumerate(notes):
            lfo = 0.85 + 0.15 * np.sin(2 * math.pi * (0.11 + 0.03 * k) * tt)
            L += np.sin(2 * math.pi * f * 1.0015 * tt) * lfo
            R += np.sin(2 * math.pi * f * 0.9985 * tt + 0.7) * lfo
        env = np.minimum(1.0, np.minimum((tt - t0) / fade, (t1 - tt) / fade))
        env = np.clip(env, 0, 1) ** 1.5
        out[0, i0:i1] += L * env * 0.16
        out[1, i0:i1] += R * env * 0.16
    # muted pulse on every beat (root note) + soft tick on off-beats
    for b in range(int(total / beat)):
        tb = b * beat
        i0 = int(tb * SR)
        ci = min(int(tb // chord_len), len(chords) - 1)
        root = chords[ci][0]
        ln = int(0.45 * SR)
        seg_t = np.arange(min(ln, n - i0)) / SR
        pluck = np.sin(2 * math.pi * root * seg_t) * np.exp(-seg_t * 7.0) * (0.55 if b % 4 == 0 else 0.35)
        out[0, i0:i0 + len(seg_t)] += pluck
        out[1, i0:i0 + len(seg_t)] += pluck
        j0 = int((tb + beat / 2) * SR)
        if j0 < n:
            seg2 = np.arange(min(int(0.12 * SR), n - j0)) / SR
            tick = np.sin(2 * math.pi * 880 * seg2) * np.exp(-seg2 * 38.0) * 0.10
            out[0, j0:j0 + len(seg2)] += tick
            out[1, j0:j0 + len(seg2)] += tick * 0.7
    out /= max(1e-9, np.abs(out).max())
    out *= 0.9
    pcm = (out.T * 32767).astype("<i2")
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    return path


def _probe(path: Path) -> tuple[float, bool]:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type", "-of", "json", str(path)],
                       capture_output=True, text=True, timeout=60)
    d = json.loads(r.stdout or "{}")
    dur = float(d.get("format", {}).get("duration", 0) or 0)
    has_audio = any(s.get("codec_type") == "audio" for s in d.get("streams", []))
    return dur, has_audio


def _pick_track(folder: Path) -> Path | None:
    if not folder.is_dir():
        return None
    files = sorted(p for p in folder.iterdir() if p.suffix.lower() in EXTS)
    return random.choice(files) if files else None


def mix_music(video: Path, s: Settings, workdir: Path | None = None) -> None:
    if not s.flag("music_enabled"):
        return
    try:
        vol = float(s.get("audio.music_volume", 0.06))
        dur, has_audio = _probe(video)
        if dur <= 0 or not has_audio:
            log.info("music skipped (no audio track / unknown duration)")
            return
        work = workdir or video.parent
        track = _pick_track(Path(s.get("audio.music_dir", "assets/music")))
        src = "user track"
        if track is None:
            track = synth_bed(work / "music_bed.wav")
            src = "built-in bed"
        tmp = video.with_suffix(".mix.mp4")
        fo = max(0.0, dur - 2.5)
        flt = (f"[1:a]volume={vol},afade=t=in:st=0:d=1.5,afade=t=out:st={fo:.2f}:d=2.5[m];"
               f"[0:a][m]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[a]")
        cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(video), "-stream_loop", "-1", "-i", str(track), "-filter_complex", flt,
               "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest",
               "-movflags", "+faststart", str(tmp)]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
        if r.returncode != 0 or not tmp.exists() or tmp.stat().st_size < 1000:
            log.warning("music mix failed, keeping original: %s", r.stderr[-300:])
            tmp.unlink(missing_ok=True)
            return
        tmp.replace(video)
        log.info("music mixed (%s, volume %.2f)", src, vol)
    except Exception as e:  # noqa: BLE001
        log.warning("music step skipped: %s", e)
