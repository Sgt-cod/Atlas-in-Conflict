from __future__ import annotations

from PIL import Image

from . import theme as T
from .base import BaseScene


class WatchNextScene(BaseScene):
    def setup(self) -> None:
        self.title = self.title_sprite(0.2, 60)
        L = self.L
        x0, y0, x1, y1 = self.box
        self.items = []
        for i, it in enumerate(self.sc.watch_next.items, 1):
            tw = x1 - x0 - L.px(150)
            f, lines, lh = T.fit(it.what, tw, L.px(130), L.px(42 if L.portrait else 38), L.px(24))
            when = T.pill(it.when, T.font(L.px(26)), T.CARD, fg=self.color, px=L.px(16), py=L.px(6)) if it.when else None
            num = T.text_sprite([str(i)], T.font(L.px(60)), self.color, pad=0)
            self.items.append((num, T.text_sprite(lines, f, T.INK, lh), when))
        self.cta = T.text_sprite([f"Follow {self.c.channel} for daily verified briefings"], T.font(L.px(30), False), T.MUTED, pad=2)

    def render_content(self, img: Image.Image, t: float) -> None:
        L = self.L
        x0, y0, x1, y1 = self.box
        T.put(img, self.title, (x0, y0), T.ease_out(T.seg(t, 0.05, 0.4)))
        y = y0 + self.title.height + L.px(30)
        n = len(self.items)
        rh = min(L.px(230), int((y1 - L.px(60) - y) / n) - L.px(14))
        for i, (num, txt, when) in enumerate(self.items):
            a = T.ease_out(T.seg(t, 0.5 + 0.6 * i, 0.5))
            ry = y + i * (rh + L.px(14)) + int((1 - a) * L.px(30))
            T.put(img, T.card(x1 - x0, rh, T.CARD, L.px(24)), (x0, ry), a)
            T.put(img, num, (x0 + L.px(28), ry + (rh - num.height) // 2), a)
            ty = ry + (rh - txt.height - (when.height + L.px(8) if when else 0)) // 2
            T.put(img, txt, (x0 + L.px(110), ty), a)
            if when:
                T.put(img, when, (x0 + L.px(110), ty + txt.height + L.px(8)), a)
        T.put(img, self.cta, (x0, y1 - self.cta.height), T.ease_out(T.seg(t, 0.5 + 0.6 * n, 0.5)))
