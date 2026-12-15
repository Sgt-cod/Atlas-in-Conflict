from __future__ import annotations

import math

from PIL import Image

from . import theme as T
from .base import BaseScene


class PhotoScene(BaseScene):
    """Ken-Burns photo with headline lower-third and licence credit; gradient headline card if no image."""

    def setup(self) -> None:
        self.src = None
        res = self.c.image
        if res is not None:
            im = Image.open(res.path).convert("RGB")
            target = max(self.W, self.H) * 1.5
            if max(im.size) > target:
                im.thumbnail((int(target), int(target)))
            self.src = im
        L, m = self.L, self.L.margin
        maxw = self.W - 2 * m - (L.px(40) if L.portrait else L.px(400))
        f, lines, lh = T.fit(self.sc.headline, maxw, L.px(330 if L.portrait else 230), L.px(78 if L.portrait else 70), L.px(36))
        self.head = T.text_sprite(lines, f, (255, 255, 255), lh, stroke=max(1, L.px(2)), stroke_fill=(0, 0, 0))
        cap = (self.sc.photo.caption if self.sc.photo else None) or ""
        self.cap = T.text_sprite(*self._cap(cap)) if cap else None
        credit = res.credit_short if res is not None else ""
        self.credit = T.text_sprite([credit], T.font(L.px(22), False), (200, 208, 222), pad=2) if credit else None
        self.shade = T.bottom_shade(self.W, self.H, 0.38 if L.portrait else 0.55)
        self.tshade = T.top_shade(self.W, self.H)
        # deterministic pan direction per scene
        k = self.c.index % 4
        self.z0, self.z1 = (1.0, 1.13) if k % 2 == 0 else (1.13, 1.0)
        self.px0, self.px1 = [(0.35, 0.65), (0.65, 0.35), (0.5, 0.5), (0.4, 0.6)][k]
        self.py0, self.py1 = (0.45, 0.55) if k < 2 else (0.55, 0.45)

    def _cap(self, text: str):
        L = self.L
        f, lines, lh = T.fit(text, self.W - 2 * L.margin - L.px(60), L.px(110), L.px(34), L.px(22), bold=False)
        return lines, f, T.MUTED if False else (210, 218, 232), lh

    def base_image(self, t: float) -> Image.Image:
        if self.src is None:
            img = T.vgradient(self.W, self.H, (14, 26, 48), (34, 50, 84)).copy()
            return img
        sw, sh = self.src.size
        aspect = self.W / self.H
        bw0 = min(sw, sh * aspect)
        bh0 = bw0 / aspect
        p = T.ease_io(t / self.d if self.d else 0)
        z = self.z0 + (self.z1 - self.z0) * p
        bw, bh = bw0 / z, bh0 / z
        cx = bw / 2 + (sw - bw) * (self.px0 + (self.px1 - self.px0) * p)
        cy = bh / 2 + (sh - bh) * (self.py0 + (self.py1 - self.py0) * p)
        x0 = min(max(cx - bw / 2, 0), sw - bw)
        y0 = min(max(cy - bh / 2, 0), sh - bh)
        return self.src.resize((self.W, self.H), Image.BILINEAR, box=(x0, y0, x0 + bw, y0 + bh))

    def render_content(self, img: Image.Image, t: float) -> None:
        L, m = self.L, self.L.margin
        img.paste(self.shade, (0, 0), self.shade)
        img.paste(self.tshade, (0, 0), self.tshade)
        a = T.ease_out(T.seg(t, 0.1, 0.45))
        slide = int((1 - a) * L.px(40))
        bottom = (self.box[3] if self.c.subtitles and self.c.show_subtitles else int(self.H * 0.84)) if L.portrait else int(self.H * 0.80)
        y = bottom - self.head.height - slide
        if self.src is None:  # headline card: centre it
            y = (self.H - self.head.height) // 2 - slide
        T.put(img, self.head, (m, y), a)
        if self.cap is not None:
            T.put(img, self.cap, (m, y - self.cap.height - L.px(6)), T.ease_out(T.seg(t, 0.5, 0.4)))
        if self.credit is not None:
            T.put(img, self.credit, (m, self.H - self.credit.height - L.px(70 if L.portrait else 40)), 0.85)
