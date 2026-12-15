"""Natural Earth 110m countries (public domain) → simple equirectangular map layers."""
from __future__ import annotations

import json
import math
from functools import lru_cache

from PIL import Image, ImageDraw

from ..config import DATA_DIR
from . import theme as T


@lru_cache(maxsize=1)
def load_world() -> list[dict]:
    feats = json.load(open(DATA_DIR / "world_countries.json", encoding="utf-8"))
    for f in feats:
        polys = f["coords"] if f["type"] == "MultiPolygon" else [f["coords"]]
        f["polys"] = polys
        xs = [p[0] for poly in polys for ring in poly[:1] for p in ring]
        ys = [p[1] for poly in polys for ring in poly[:1] for p in ring]
        f["bbox"] = (min(xs), min(ys), max(xs), max(ys))
    return feats


def country_bbox(iso3: str) -> tuple[float, float, float, float] | None:
    for f in load_world():
        if f["iso3"] == iso3:
            # use the biggest polygon so far-flung territories (e.g. French Guiana) don't blow up the view
            best = max(f["polys"], key=lambda poly: (max(p[0] for p in poly[0]) - min(p[0] for p in poly[0])) * (max(p[1] for p in poly[0]) - min(p[1] for p in poly[0])))
            xs = [p[0] for p in best[0]]
            ys = [p[1] for p in best[0]]
            return min(xs), min(ys), max(xs), max(ys)
    return None


def country_center(iso3: str) -> tuple[float, float] | None:
    bb = country_bbox(iso3)
    return ((bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2) if bb else None


class Projection:
    def __init__(self, bbox: tuple[float, float, float, float], w: int, h: int):
        lon0, lat0, lon1, lat1 = bbox
        lat_mid = (lat0 + lat1) / 2
        self.k = max(0.25, math.cos(math.radians(lat_mid)))
        dx, dy = (lon1 - lon0) * self.k, (lat1 - lat0)
        self.scale = min(w / dx, h / dy)
        vis_dx, vis_dy = w / self.scale, h / self.scale
        cx, cy = (lon0 + lon1) / 2, (lat0 + lat1) / 2
        self.lon0 = cx - vis_dx / self.k / 2
        self.lat1 = cy + vis_dy / 2
        self.w, self.h = w, h
        self.view = (self.lon0, self.lat1 - vis_dy, self.lon0 + vis_dx / self.k, self.lat1)

    def xy(self, lon: float, lat: float) -> tuple[float, float]:
        return ((lon - self.lon0) * self.k * self.scale, (self.lat1 - lat) * self.scale)


def render_base(proj: Projection, highlight: set[str], accent: tuple[int, int, int], ss: int = 2) -> Image.Image:
    W, H = proj.w * ss, proj.h * ss
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    vlon0, vlat0, vlon1, vlat1 = proj.view
    d.rectangle((0, 0, W, H), fill=(18, 30, 52, 255))  # sea
    for f in load_world():
        bx0, by0, bx1, by1 = f["bbox"]
        if bx1 < vlon0 or bx0 > vlon1 or by1 < vlat0 or by0 > vlat1:
            continue
        hi = f["iso3"] in highlight
        fill = accent + (255,) if hi else (44, 60, 92, 255)
        for poly in f["polys"]:
            pts = [(proj.xy(lon, lat)[0] * ss, proj.xy(lon, lat)[1] * ss) for lon, lat in poly[0]]
            if len(pts) >= 3:
                d.polygon(pts, fill=fill, outline=(120, 140, 176, 255) if not hi else (255, 255, 255, 255))
    return im.resize((proj.w, proj.h), Image.LANCZOS)
