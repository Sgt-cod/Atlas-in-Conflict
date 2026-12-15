from __future__ import annotations

from PIL import Image

from . import theme as T
from .base import BaseScene


class NumberScene(BaseScene):
    def setup(self) -> None:
        d = self.sc.number
        self.pre, self.num, self.dec, self.commas, self.suf = T.split_number(d.value)
        x0, y0, x1, y1 = self.box
        self.title = self.title_sprite(0.22, 62)
        self.unit = d.unit.strip()
        lab = T.fit(d.label, x1 - x0 - self.L.px(20), self.L.px(220), self.L.px(46), self.L.px(26), bold=False)
        self.label = T.text_sprite(lab[1], lab[0], (214, 222, 236), lab[2], align="center")
        self.asof = T.text_sprite([f"As of {d.as_of}"], T.font(self.L.px(28), False), T.MUTED, pad=2) if d.as_of else None
        cl = self.c.claims.get(d.claim_id)
        src = (cl.attribution if cl and cl.attribution else None)
        self.src = T.text_sprite([f"Source: {src}"], T.font(self.L.px(26), False), T.MUTED, pad=2) if src else None

    def render_content(self, img: Image.Image, t: float) -> None:
        x0, y0, x1, y1 = self.box
        L = self.L
        T.put(img, self.title, (x0, y0), T.ease_out(T.seg(t, 0.05, 0.4)))
        p = T.ease_out(T.seg(t, 0.25, 1.3))
        if self.num is None:
            txt = self.sc.number.value
        else:
            txt = f"{self.pre}{T.fmt_number(self.num * p, self.dec, self.commas)}{self.suf}"
        full = txt + (f" {self.unit}" if self.unit else "")
        f, lines, lh = T.fit(full, x1 - x0, L.px(400), L.px(300 if L.portrait else 260), L.px(60))
        spr = T.text_sprite(lines, f, self.color, lh, align="center", stroke=max(1, L.px(2)), stroke_fill=(0, 0, 0))
        cy = (y0 + y1) // 2 + (L.px(40) if L.portrait else 0)
        img.paste(spr, ((self.W - spr.width) // 2, cy - spr.height // 2 - L.px(40)), spr)
        T.put(img, self.label, ((self.W - self.label.width) // 2, cy + spr.height // 2 - L.px(10)), T.ease_out(T.seg(t, 0.9, 0.5)))
        yb = y1 - L.px(10)
        if self.asof is not None:
            T.put(img, self.asof, (x0, yb - self.asof.height), 0.9)
        if self.src is not None:
            T.put(img, self.src, (x1 - self.src.width, yb - self.src.height), 0.9)
