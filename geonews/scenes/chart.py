from __future__ import annotations

from PIL import Image, ImageDraw

from . import theme as T
from .base import BaseScene


def _fmt(v: float) -> str:
    return f"{v:,.0f}" if abs(v) >= 100 or float(v).is_integer() else f"{v:,.1f}"


class ChartScene(BaseScene):
    def setup(self) -> None:
        self.cd = self.sc.chart
        self.title = self.title_sprite(0.2, 58)
        sub = T.fit(self.cd.title, self.box[2] - self.box[0], self.L.px(90), self.L.px(36), self.L.px(22), bold=False)
        self.sub = T.text_sprite(sub[1], sub[0], T.MUTED, sub[2])

    def render_content(self, img: Image.Image, t: float) -> None:
        L = self.L
        x0, y0, x1, y1 = self.box
        T.put(img, self.title, (x0, y0), T.ease_out(T.seg(t, 0.05, 0.4)))
        ty = y0 + self.title.height + L.px(6)
        T.put(img, self.sub, (x0, ty), T.ease_out(T.seg(t, 0.2, 0.4)))
        top = ty + self.sub.height + L.px(24)
        d = ImageDraw.Draw(img)
        pts = self.cd.points
        vmax = max(p.value for p in pts) or 1
        vmin = min(0.0, min(p.value for p in pts))
        span = (vmax - vmin) or 1
        lab_w = int(max(T.text_w(p.label, T.font(L.px(32))) for p in pts)) + L.px(24)
        val_w = L.px(190)
        if self.cd.kind == "bar":
            n = len(pts)
            gap = L.px(18)
            bh = min(L.px(96), (y1 - top - gap * (n - 1)) // n)
            for i, p in enumerate(pts):
                a = T.ease_out(T.seg(t, 0.35 + 0.12 * i, 0.9))
                y = top + i * (bh + gap)
                d.text((x0, y + bh // 2), p.label, font=T.font(L.px(32)), fill=T.INK, anchor="lm")
                bx0, bx1 = x0 + lab_w, x1 - val_w
                d.rounded_rectangle((bx0, y, bx1, y + bh), radius=bh // 4, fill=T.CARD)
                w = max(2, int((bx1 - bx0) * ((p.value - vmin) / span) * a))
                d.rounded_rectangle((bx0, y, bx0 + w, y + bh), radius=bh // 4, fill=self.color)
                if a > 0.5:
                    d.text((bx1 + L.px(14), y + bh // 2), f"{_fmt(p.value * (1 if a > 0.98 else a))}{(' ' + self.cd.unit) if self.cd.unit else ''}",
                           font=T.font(L.px(34)), fill=T.INK, anchor="lm")
        else:
            gx0, gx1, gy0, gy1 = x0 + L.px(10), x1 - L.px(10), top + L.px(20), y1 - L.px(70)
            for k in range(5):
                gy = gy0 + (gy1 - gy0) * k / 4
                d.line((gx0, gy, gx1, gy), fill=T.GRID, width=2)
            n = len(pts)
            xy = [(gx0 + (gx1 - gx0) * i / (n - 1), gy1 - (gy1 - gy0) * (p.value - vmin) / span) for i, p in enumerate(pts)]
            prog = T.ease_io(T.seg(t, 0.3, 1.6)) * (n - 1)
            for i in range(n - 1):
                if prog <= i:
                    break
                fr = min(1.0, prog - i)
                ax, ay = xy[i]
                bx, by = xy[i + 1]
                d.line((ax, ay, ax + (bx - ax) * fr, ay + (by - ay) * fr), fill=self.color, width=max(5, L.px(8)))
            for i, (px_, py_) in enumerate(xy):
                if prog >= i:
                    r = L.px(11)
                    d.ellipse((px_ - r, py_ - r, px_ + r, py_ + r), fill=T.INK, outline=self.color, width=4)
                    d.text((px_, py_ - L.px(34)), _fmt(pts[i].value), font=T.font(L.px(28)), fill=T.INK, anchor="mm")
                d.text((px_, gy1 + L.px(34)), pts[i].label, font=T.font(L.px(26), False), fill=T.MUTED, anchor="mm")
            if self.cd.unit:
                d.text((gx0, gy0 - L.px(22)), self.cd.unit, font=T.font(L.px(26), False), fill=T.MUTED, anchor="lm")
