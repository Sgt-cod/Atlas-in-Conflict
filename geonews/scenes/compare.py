from __future__ import annotations

from PIL import Image, ImageDraw

from . import theme as T
from .base import BaseScene


class ComparisonScene(BaseScene):
    def setup(self) -> None:
        self.title = self.title_sprite(0.2, 58)
        cd = self.sc.comparison
        L = self.L
        x0, y0, x1, y1 = self.box
        self.colw = (x1 - x0 - L.px(24)) // 2
        self.hl = T.pill(cd.left_label, T.font(L.px(34)), T.ACCENT, px=L.px(24), py=L.px(10))
        self.hr = T.pill(cd.right_label, T.font(L.px(34)), (255, 140, 105), px=L.px(24), py=L.px(10))
        self.rows = []
        for r in cd.rows:
            cells = []
            for v in (r.left, r.right):
                f, lines, lh = T.fit(v, self.colw - L.px(36), L.px(110), L.px(46), L.px(24))
                cells.append(T.text_sprite(lines, f, T.INK, lh, align="center"))
            self.rows.append((T.text_sprite([r.metric.upper()], T.font(L.px(24)), T.MUTED, pad=1), cells))

    def render_content(self, img: Image.Image, t: float) -> None:
        L = self.L
        x0, y0, x1, y1 = self.box
        T.put(img, self.title, (x0, y0), T.ease_out(T.seg(t, 0.05, 0.4)))
        top = y0 + self.title.height + L.px(22)
        T.put(img, self.hl, (x0 + (self.colw - self.hl.width) // 2, top), T.ease_out(T.seg(t, 0.2, 0.4)))
        T.put(img, self.hr, (x0 + self.colw + L.px(24) + (self.colw - self.hr.width) // 2, top), T.ease_out(T.seg(t, 0.3, 0.4)))
        y = top + self.hl.height + L.px(26)
        n = len(self.rows)
        rh = min(L.px(190), int((y1 - y) / n) - L.px(10))
        for i, (m, cells) in enumerate(self.rows):
            a = T.ease_out(T.seg(t, 0.6 + 0.55 * i, 0.5))
            ry = y + i * (rh + L.px(10)) + int((1 - a) * L.px(30))
            T.put(img, m, (x0, ry - L.px(2)), a)
            ch = rh - m.height - L.px(4)
            for j, spr in enumerate(cells):
                cx = x0 + j * (self.colw + L.px(24))
                c = T.card(self.colw, ch, T.CARD, L.px(22))
                T.put(img, c, (cx, ry + m.height + L.px(2)), a)
                T.put(img, spr, (cx + (self.colw - spr.width) // 2, ry + m.height + L.px(2) + (ch - spr.height) // 2), a)
