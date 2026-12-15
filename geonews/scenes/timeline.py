from __future__ import annotations

from PIL import Image, ImageDraw

from . import theme as T
from .base import BaseScene


class TimelineScene(BaseScene):
    def setup(self) -> None:
        self.title = self.title_sprite(0.2, 58)
        L = self.L
        x0, y0, x1, y1 = self.box
        self.items = []
        n = len(self.sc.timeline.events)
        for e in self.sc.timeline.events:
            tw = (x1 - x0 - L.px(190)) if L.portrait else int((x1 - x0) / n) - L.px(40)
            f, lines, lh = T.fit(e.text, tw, L.px(150), L.px(40 if L.portrait else 34), L.px(22), bold=False)
            self.items.append((T.text_sprite([e.date], T.font(L.px(34)), self.color, pad=2),
                               T.text_sprite(lines, f, T.INK, lh, align="left" if L.portrait else "center")))

    def render_content(self, img: Image.Image, t: float) -> None:
        L = self.L
        x0, y0, x1, y1 = self.box
        T.put(img, self.title, (x0, y0), T.ease_out(T.seg(t, 0.05, 0.4)))
        d = ImageDraw.Draw(img)
        n = len(self.items)
        top = y0 + self.title.height + L.px(30)
        if L.portrait:
            lx = x0 + L.px(24)
            step = (y1 - top) / n
            p = T.seg(t, 0.3, 0.5 * n + 0.6)
            d.line((lx, top, lx, top + (y1 - top) * p), fill=T.GRID, width=L.px(6))
            for i, (dt, tx) in enumerate(self.items):
                a = T.ease_out(T.seg(t, 0.4 + 0.5 * i, 0.5))
                y = top + i * step
                r = L.px(16)
                if a > 0:
                    d.ellipse((lx - r, y - r + L.px(14), lx + r, y + r + L.px(14)), fill=self.color if i == n - 1 else T.INK)
                T.put(img, dt, (lx + L.px(48), int(y)), a)
                T.put(img, tx, (lx + L.px(48), int(y) + dt.height + L.px(2)), a)
        else:
            ly = (top + y1) // 2
            p = T.seg(t, 0.3, 0.5 * n + 0.6)
            d.line((x0, ly, x0 + (x1 - x0) * p, ly), fill=T.GRID, width=L.px(6))
            step = (x1 - x0) / n
            for i, (dt, tx) in enumerate(self.items):
                a = T.ease_out(T.seg(t, 0.4 + 0.5 * i, 0.5))
                cx = int(x0 + step * (i + 0.5))
                r = L.px(14)
                if a > 0:
                    d.ellipse((cx - r, ly - r, cx + r, ly + r), fill=self.color if i == n - 1 else T.INK)
                T.put(img, dt, (cx - dt.width // 2, ly - dt.height - L.px(28)), a)
                T.put(img, tx, (cx - tx.width // 2, ly + L.px(28)), a)
