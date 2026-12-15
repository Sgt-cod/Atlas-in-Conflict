"""Assemble scene renderers + per-scene audio into one MP4 (MoviePy + FFmpeg)."""
from __future__ import annotations

import bisect
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from moviepy import AudioFileClip, CompositeAudioClip, VideoClip

from .logging_setup import get_logger
from .scenes.base import SceneCtx
from .scenes.factory import build_scene

log = get_logger("video")


@dataclass
class TimedScene:
    ctx: SceneCtx        # ctx.duration is filled in by assemble()
    audio: Path | None
    audio_seconds: float


def chunk_subtitles(text: str, duration: float, max_words: int = 6) -> list[tuple[float, float, str]]:
    words = text.split()
    if not words or duration <= 0:
        return []
    chunks, cur = [], []
    for w in words:
        cur.append(w)
        if len(cur) >= max_words or re.search(r"[.!?;:]$", w) and len(cur) >= 3:
            chunks.append(" ".join(cur))
            cur = []
    if cur:
        chunks.append(" ".join(cur))
    weights = [max(8, len(c)) for c in chunks]
    tot, t, out = sum(weights), 0.0, []
    for c, wgt in zip(chunks, weights):
        d = duration * wgt / tot
        out.append((t, t + d, c))
        t += d
    return out


def probe(path: str | Path) -> dict:
    cmd = ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,codec_name:format=duration,size",
           "-of", "default=noprint_wrappers=1", str(path)]
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=60).stdout
    d = dict(l.split("=", 1) for l in out.splitlines() if "=" in l)
    return {"width": int(d.get("width", 0)), "height": int(d.get("height", 0)),
            "duration": float(d.get("duration", 0) or 0), "size": int(d.get("size", 0) or 0), "codec": d.get("codec_name")}


def assemble(scenes: list[TimedScene], out_path: Path, fps: int, pad: float = 0.35, preset: str = "veryfast",
             crf: int = 23, threads: int = 2) -> Path:
    starts, t = [], 0.0
    for ts in scenes:
        ts.ctx.duration = ts.audio_seconds + pad
        starts.append(t)
        t += ts.ctx.duration
    total = t
    state: dict = {"i": -1, "r": None}

    def renderer(i: int):
        if state["i"] != i:          # one renderer alive at a time keeps RAM flat on long videos
            state["r"] = build_scene(scenes[i].ctx)
            state["i"] = i
        return state["r"]

    def make_frame(tt: float):
        i = max(0, min(bisect.bisect_right(starts, tt) - 1, len(scenes) - 1))
        return renderer(i).frame(tt - starts[i])

    clip = VideoClip(make_frame, duration=total).with_fps(fps)
    clips = []
    for ts, st in zip(scenes, starts):
        if ts.audio:
            clips.append(AudioFileClip(str(ts.audio)).with_start(st + pad / 2))
    audio = CompositeAudioClip(clips).with_duration(total) if clips else None
    if audio is not None:
        clip = clip.with_audio(audio)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    log.info("rendering %d scenes, %.1fs @ %dfps → %s", len(scenes), total, fps, out_path.name)
    clip.write_videofile(str(out_path), fps=fps, codec="libx264", audio_codec="aac", preset=preset, threads=threads,
                         ffmpeg_params=["-pix_fmt", "yuv420p", "-crf", str(crf), "-movflags", "+faststart"], logger=None)
    for c in clips:
        c.close()
    clip.close()
    return out_path


def render_frame(ts: TimedScene, t: float) -> np.ndarray:
    return build_scene(ts.ctx).frame(t)
