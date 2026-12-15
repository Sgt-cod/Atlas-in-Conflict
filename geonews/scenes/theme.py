"""Layout, colours, fonts and tiny drawing helpers shared by all scene renderers."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFont

BG_TOP = (10, 17, 31)
BG_BOTTOM = (22, 33, 56)
INK = (240, 244, 250)
MUTED = (150, 163, 184)
CARD = (27, 39, 64)
GRID = (52, 68, 98)
ACCENT = (80, 170, 255)
SECTION = {
    "confirmed": ((46, 204, 113), "CONFIRMED"),
    "reported": ((243, 183, 40), "REPORTED"),
    "unverified": ((235, 87, 87), "UNVERIFIED"),
    "outlook": ((93, 173, 226), "WHAT TO WATCH"),
}
_BOLD = ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
         "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf", "/Library/Fonts/Arial Bold.ttf", "C:/Windows/Fonts/arialbd.ttf"]
_REG = ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf", "/Library/Fonts/Arial.ttf", "C:/Windows/Fonts/arial.ttf"]


@lru_cache(maxsize=256)
def font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    for p in (_BOLD if bold else _REG):
        try:
            return ImageFont.truetype(p, int(size))
        except OSError:
            continue
    return ImageFont.load_default(int(size))


@dataclass(frozen=True)
class Layout:
    w: int
    h: int

    @property
    def portrait(self) -> bool:
        return self.h > self.w

    @property
    def s(self) -> float:
        return min(self.w, self.h) / 1080

    def px(self, n: float) -> int:
        return max(1, int(round(n * self.s)))

    @property
    def margin(self) -> int:
        return self.px(56)

    def content_box(self, subtitles: bool) -> tuple[int, int, int, int]:
        m = self.margin
        if self.portrait:
            return (m, int(self.h * 0.105), self.w - m, int(self.h * (0.665 if subtitles else 0.80)))
        return (m, int(self.h * 0.15), self.w - m, int(self.h * 0.87))

    def subtitle_zone(self) -> tuple[int, int, int, int]:
        if self.portrait:
            return (self.margin, int(self.h * 0.765), self.w - self.margin, int(self.h * 0.845))
        return (self.margin * 2, int(self.h * 0.84), self.w - self.margin * 2, int(self.h * 0.93))


def clamp01(x: float) -> float:
    return 0.0 if x < 0 else 1.0 if x > 1 else x


def ease_out(x: float) -> float:
    x = clamp01(x)
    return 1 - (1 - x) ** 3


def ease_io(x: float) -> float:
    x = clamp01(x)
    return 3 * x * x - 2 * x ** 3


def seg(t: float, start: float, dur: float) -> float:
    """Progress 0..1 of an animation that starts at `start` and lasts `dur`."""
    return clamp01((t - start) / dur) if dur > 0 else float(t >= start)


@lru_cache(maxsize=8)
def vgradient(w: int, h: int, top=BG_TOP, bottom=BG_BOTTOM) -> Image.Image:
    y = np.linspace(0, 1, h)[:, None, None]
    arr = (np.array(top)[None, None, :] * (1 - y) + np.array(bottom)[None, None, :] * y)
    arr = np.repeat(arr, w, axis=1).astype(np.uint8)
    return Image.fromarray(arr)


def bottom_shade(w: int, h: int, start_frac: float = 0.45, max_alpha: int = 235) -> Image.Image:
    y = np.linspace(0, 1, h)
    a = np.clip((y - start_frac) / (1 - start_frac), 0, 1) ** 1.4 * max_alpha
    arr = np.zeros((h, w, 4), np.uint8)
    arr[..., 3] = a[:, None].astype(np.uint8)
    arr[..., :3] = (5, 9, 18)
    return Image.fromarray(arr)


def top_shade(w: int, h: int, frac: float = 0.16, max_alpha: int = 170) -> Image.Image:
    y = np.linspace(0, 1, h)
    a = np.clip(1 - y / frac, 0, 1) ** 1.5 * max_alpha
    arr = np.zeros((h, w, 4), np.uint8)
    arr[..., 3] = a[:, None].astype(np.uint8)
    arr[..., :3] = (5, 9, 18)
    return Image.fromarray(arr)


def text_w(text: str, f: ImageFont.FreeTypeFont) -> float:
    return f.getlength(text)


def wrap(text: str, f: ImageFont.FreeTypeFont, max_w: int) -> list[str]:
    words, lines, cur = text.split(), [], ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if text_w(trial, f) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def fit(text: str, max_w: int, max_h: int, max_size: int, min_size: int = 18, bold: bool = True,
        spacing: float = 1.18) -> tuple[ImageFont.FreeTypeFont, list[str], int]:
    size = max_size
    while True:
        f = font(size, bold)
        lines = wrap(text, f, max_w)
        lh = int(size * spacing)
        if (len(lines) * lh <= max_h and all(text_w(l, f) <= max_w for l in lines)) or size <= min_size:
            return f, lines, lh
        size -= 2


def text_sprite(lines: list[str], f: ImageFont.FreeTypeFont, fill=INK, lh: int | None = None,
                align: str = "left", stroke: int = 0, stroke_fill=(0, 0, 0), pad: int = 4) -> Image.Image:
    lh = lh or int(f.size * 1.18)
    w = int(max(text_w(l, f) for l in lines)) + pad * 2 + stroke * 2
    h = lh * len(lines) + pad * 2
    im = Image.new("RGBA", (max(w, 1), max(h, 1)), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for i, l in enumerate(lines):
        lw = text_w(l, f)
        x = pad + stroke + {"left": 0, "center": (w - pad * 2 - stroke * 2 - lw) / 2, "right": w - pad * 2 - stroke * 2 - lw}[align]
        d.text((x, pad + i * lh), l, font=f, fill=fill, stroke_width=stroke, stroke_fill=stroke_fill)
    return im


def pill(text: str, f: ImageFont.FreeTypeFont, bg, fg=(10, 17, 31), px: int = 18, py: int = 9, dot: bool = False) -> Image.Image:
    tw = int(text_w(text, f))
    h = int(f.size * 1.2) + py * 2
    w = tw + px * 2 + (int(f.size * 0.9) if dot else 0)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, w - 1, h - 1), radius=h // 2, fill=bg + (255,))
    x = px
    if dot:
        r = int(f.size * 0.28)
        d.ellipse((px, h // 2 - r, px + 2 * r, h // 2 + r), fill=fg)
        x += int(f.size * 0.9)
    d.text((x, py - 1), text, font=f, fill=fg)
    return im


def card(w: int, h: int, fill=CARD, radius: int = 24, outline=None, alpha: int = 255) -> Image.Image:
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(im).rounded_rectangle((0, 0, w - 1, h - 1), radius=radius, fill=fill + (alpha,),
                                         outline=outline, width=2 if outline else 0)
    return im


def put(img: Image.Image, sprite: Image.Image, xy: tuple[int, int], a: float = 1.0) -> None:
    if a <= 0.01:
        return
    if a >= 0.99:
        img.paste(sprite, xy, sprite)
        return
    alpha = sprite.getchannel("A").point(lambda v, a=a: int(v * a))
    img.paste(sprite, xy, alpha)


_NUM_RE = re.compile(r"(\d[\d,]*)(\.\d+)?")


def split_number(value: str) -> tuple[str, float | None, int, bool, str]:
    """'~1,200 km' → ('~', 1200.0, 0, True, ' km'); returns prefix, number, decimals, commas, suffix."""
    m = _NUM_RE.search(value)
    if not m:
        return value, None, 0, False, ""
    num = float(m.group(1).replace(",", "") + (m.group(2) or ""))
    return value[: m.start()], num, len(m.group(2)) - 1 if m.group(2) else 0, "," in m.group(1), value[m.end():]


def fmt_number(num: float, decimals: int, commas: bool) -> str:
    s = f"{num:,.{decimals}f}" if commas else f"{num:.{decimals}f}"
    return s
