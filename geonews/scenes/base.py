from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from PIL import Image, ImageDraw

from ..entities import Registry
from ..schemas import Claim, Scene
from . import theme as T


@dataclass
class SceneCtx:
    scene: Scene
    layout: T.Layout
    duration: float
    channel: str
    claims: dict[str, Claim]
    registry: Registry
    index: int = 1
    total: int = 1
    image: object | None = None          # media.resolver.Resolved | None
    subtitles: list[tuple[float, float, str]] = field(default_factory=list)
    show_subtitles: bool = True
    label_override: str | None = None
    color_override: tuple | None = None


class BaseScene:
    """Renders RGB frames (numpy HxWx3 uint8) for t ∈ [0, duration]."""

    def __init__(self, ctx: SceneCtx):
        self.c, self.L, self.d, self.sc = ctx, ctx.layout, ctx.duration, ctx.scene
        self.W, self.H = self.L.w, self.L.h
        self.box = self.L.content_box(bool(ctx.show_subtitles and ctx.subtitles))
        self.color, self.label = T.SECTION[self.sc.section]
        if ctx.label_override:
            self.label = ctx.label_override
        if ctx.color_override:
            self.color = ctx.color_override
        self.bg = T.vgradient(self.W, self.H)
        self._build_chrome()
        self._build_subtitles()
        self.setup()

    # ── hooks ────────────────────────────────────────────────────────────────
    def setup(self) -> None: ...
    def base_image(self, t: float) -> Image.Image:
        return self.bg.copy()
    def render_content(self, img: Image.Image, t: float) -> None: ...

    # ── chrome ───────────────────────────────────────────────────────────────
    def _build_chrome(self) -> None:
        L, m = self.L, self.L.margin
        top = int(self.H * 0.035) if L.portrait else int(self.H * 0.04)
        self.chrome = Image.new("RGBA", (self.W, self.H), (0, 0, 0, 0))
        name = T.text_sprite([self.c.channel.upper()], T.font(L.px(30)), T.INK, pad=0)
        dot = L.px(14)
        d = ImageDraw.Draw(self.chrome)
        d.ellipse((m, top + L.px(10), m + dot, top + L.px(10) + dot), fill=self.color)
        self.chrome.paste(name, (m + dot + L.px(12), top), name)
        badge = T.pill(self.label, T.font(L.px(27)), self.color, px=L.px(22), py=L.px(10), dot=True)
        self.chrome.paste(badge, (self.W - m - badge.width, top - L.px(6)), badge)
        self.top_y = top + badge.height

        # status footnote for anything that isn't plain confirmed fact
        self.note = None
        cl = [self.c.claims[i] for i in self.sc.claim_ids if i in self.c.claims]
        weak = [c for c in cl if c.status != "confirmed"]
        if weak and self.sc.section != "outlook":
            w = weak[0]
            who = w.attribution or "a single source"
            txt = (f"Unverified claim by {who}" if w.status == "unverified" else f"Reported by {who} — not independently confirmed")
            f, lines, lh = T.fit(txt, self.W - 2 * m - L.px(40), L.px(90), L.px(30), L.px(20), bold=True)
            spr = T.text_sprite(lines, f, self.color, lh, pad=2)
            self.note = spr

    def _build_subtitles(self) -> None:
        self.subs = []
        if not (self.c.show_subtitles and self.c.subtitles):
            return
        x0, y0, x1, y1 = self.L.subtitle_zone()
        for (a, b, txt) in self.c.subtitles:
            f, lines, lh = T.fit(txt, x1 - x0, y1 - y0, self.L.px(58 if self.L.portrait else 52), self.L.px(30), bold=True)
            spr = T.text_sprite(lines, f, (255, 255, 255), lh, align="center", stroke=max(3, self.L.px(5)))
            self.subs.append((a, b, spr, (x0 + (x1 - x0 - spr.width) // 2, y0 + (y1 - y0 - spr.height) // 2)))

    # ── frame ────────────────────────────────────────────────────────────────
    def frame(self, t: float) -> np.ndarray:
        t = min(max(t, 0.0), self.d)
        img = self.base_image(t)
        self.render_content(img, t)
        img.paste(self.chrome, (0, 0), self.chrome)
        if self.note is not None:
            y = self.box[3] + self.L.px(14)
            T.put(img, self.note, (self.L.margin, min(y, self.H - self.note.height - self.L.px(20))), T.ease_out(T.seg(t, 0.2, 0.4)))
        for a, b, spr, xy in self.subs:
            if a <= t < b:
                img.paste(spr, xy, spr)
                break
        d = ImageDraw.Draw(img)
        p = t / self.d if self.d else 0
        bh = self.L.px(8)
        d.rectangle((0, self.H - bh, int(self.W * p), self.H), fill=self.color)
        return np.asarray(img)

    # convenience for subclasses
    def title_sprite(self, max_h_frac: float = 0.16, size: int = 64, align="left") -> Image.Image:
        x0, y0, x1, y1 = self.box
        f, lines, lh = T.fit(self.sc.headline, x1 - x0, int((y1 - y0) * max_h_frac) + self.L.px(60), self.L.px(size), self.L.px(34))
        return T.text_sprite(lines, f, T.INK, lh, align=align)
