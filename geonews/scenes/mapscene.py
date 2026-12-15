from __future__ import annotations

import math

from PIL import Image, ImageDraw

from . import geo, theme as T
from .base import BaseScene


class MapScene(BaseScene):
    def setup(self) -> None:
        md = self.sc.map
        reg = self.c.registry
        L = self.L
        x0, y0, x1, y1 = self.box
        self.title = self.title_sprite(0.2, 56)
        self.mx0 = x0
        self.my0 = y0 + self.title.height + L.px(14)
        mw, mh = x1 - x0, y1 - self.my0 - L.px(40)
        self.mw, self.mh = mw, mh
        iso = {reg.get(e).iso3 for e in md.highlight_ids if reg.get(e) and reg.get(e).iso3}
        places = [(e, reg.get(e)) for e in md.marker_ids if reg.get(e) and reg.get(e).lat is not None]
        lons, lats = [], []
        if places:  # markers frame the view; highlighted countries are still drawn in full
            for _, p in places:
                lons.append(p.lon)
                lats.append(p.lat)
        else:
            for i in iso:
                bb = geo.country_bbox(i)
                if bb:
                    lons += [bb[0], bb[2]]
                    lats += [bb[1], bb[3]]
        lon0, lon1, lat0, lat1 = min(lons), max(lons), min(lats), max(lats)
        pad_x, pad_y = max(6.0, (lon1 - lon0) * 0.5), max(4.0, (lat1 - lat0) * 0.5)
        bbox = (max(-180, lon0 - pad_x), max(-80, lat0 - pad_y), min(180, lon1 + pad_x), min(85, lat1 + pad_y))
        self.proj = geo.Projection(bbox, mw, mh)
        self.base = geo.render_base(self.proj, iso, self.color)
        self.places = [(p.label, *self.proj.xy(p.lon, p.lat)) for _, p in places]
        self.labels = []
        for i in iso:
            c = geo.country_center(i)
            ent = next((reg.get(e) for e in md.highlight_ids if reg.get(e) and reg.get(e).iso3 == i), None)
            if c and ent:
                x, y = self.proj.xy(*c)
                if 0 < x < mw and 0 < y < mh:
                    f = T.font(L.px(30))
                    self.labels.append((T.text_sprite([ent.label.upper()], f, (255, 255, 255), stroke=3, stroke_fill=(10, 17, 31)), x, y))
        self.foot = T.text_sprite(["Illustrative map · Natural Earth boundaries"], T.font(L.px(22), False), T.MUTED, pad=1)

    def render_content(self, img: Image.Image, t: float) -> None:
        L = self.L
        T.put(img, self.title, (self.mx0, self.box[1]), T.ease_out(T.seg(t, 0.05, 0.4)))
        a = T.ease_out(T.seg(t, 0.0, 0.5))
        zoom = 1.0 + 0.05 * T.ease_io(t / self.d if self.d else 0)
        layer = self.base.copy()
        if zoom > 1.001:
            bw, bh = self.mw / zoom, self.mh / zoom
            layer = layer.resize((self.mw, self.mh), Image.BILINEAR, box=((self.mw - bw) / 2, (self.mh - bh) / 2, (self.mw + bw) / 2, (self.mh + bh) / 2))
        else:
            zoom = 1.0
        d = ImageDraw.Draw(layer)

        def zx(x, y):
            return (self.mw / 2 + (x - self.mw / 2) * zoom, self.mh / 2 + (y - self.mh / 2) * zoom)

        for spr, x, y in self.labels:
            sx, sy = zx(x, y)
            layer.paste(spr, (int(sx - spr.width / 2), int(sy - spr.height / 2)), spr)
        for i, (name, x, y) in enumerate(self.places):
            st = 0.5 + 0.35 * i
            if t < st:
                continue
            sx, sy = zx(x, y)
            ph = ((t - st) % 1.6) / 1.6
            r = L.px(10)
            rr = r + ph * L.px(46)
            d.ellipse((sx - rr, sy - rr, sx + rr, sy + rr), outline=(255, 255, 255, int(200 * (1 - ph))), width=3)
            d.ellipse((sx - r, sy - r, sx + r, sy + r), fill=(255, 255, 255), outline=self.color, width=4)
            f = T.font(L.px(30))
            spr = T.text_sprite([name], f, (255, 255, 255), stroke=3, stroke_fill=(10, 17, 31))
            side = 1 if i % 2 == 0 else -1
            lx = sx + (r + L.px(10) if side > 0 else -(r + L.px(10)) - spr.width)
            layer.paste(spr, (int(lx), int(sy - spr.height / 2)), spr)
        img.paste(layer, (self.mx0, self.my0), layer if a >= 0.99 else layer.getchannel("A").point(lambda v: int(v * a)))
        T.put(img, self.foot, (self.mx0, self.my0 + self.mh + L.px(8)), 0.8)
