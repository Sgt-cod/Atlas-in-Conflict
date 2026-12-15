"""Offline demo/fixtures: sample claims + script + synthetic image so rendering can be checked without keys or network."""
from __future__ import annotations

import tempfile
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from PIL import Image, ImageDraw

from .entities import Registry
from .schemas import Claim, ScriptOut, normalize_script
from .scenes.base import SceneCtx
from .scenes.factory import build_scene
from .scenes.theme import Layout


def sample_claims() -> dict[str, Claim]:
    rows = [
        ("c1", "UN says at least 1,200 people were displaced by the latest fighting.", "casualty", "confirmed", "the UN"),
        ("c2", "Talks between the two delegations are due to resume on Monday.", "event", "confirmed", None),
        ("c3", "Israel's military said it struck 40 targets overnight.", "official_action", "reported", "Israel's military"),
        ("c4", "A social-media account claims a second convoy was hit; this could not be verified.", "event", "unverified", "an unnamed account"),
        ("c5", "Analysts expect talks to focus on a ceasefire and prisoner exchange.", "forecast", "reported", "analysts"),
    ]
    return {i: Claim(id=i, text=t, kind=k, status=s, attribution=a) for i, t, k, s, a in rows}


def sample_script() -> ScriptOut:
    n = "This is a plain spoken narration line used only for demonstration of the layout."
    sc = [
        {"type": "photo", "section": "confirmed", "headline": "Talks set to resume as fighting displaces thousands", "narration": n, "claim_ids": ["c1"],
         "photo": {"entity_ids": ["ukraine"], "search_terms": [], "shot": "city", "caption": "Illustrative archive image"}},
        {"type": "number", "section": "confirmed", "headline": "People displaced", "narration": n, "claim_ids": ["c1"],
         "number": {"value": "1,200", "unit": "people", "label": "displaced by the latest fighting, according to the UN", "claim_id": "c1", "as_of": "Dec 15"}},
        {"type": "map", "section": "confirmed", "headline": "Where it is happening", "narration": n, "claim_ids": ["c2"],
         "map": {"highlight_ids": ["ukraine", "russia"], "marker_ids": ["kyiv", "kharkiv", "moscow"], "claim_id": "c2"}},
        {"type": "chart", "section": "reported", "headline": "Strikes reported overnight", "narration": n + " Israel's military said so.", "claim_ids": ["c3"],
         "chart": {"kind": "bar", "title": "Targets struck, per Israel's military", "unit": "targets", "claim_id": "c3",
                   "points": [{"label": "Mon", "value": 12}, {"label": "Tue", "value": 25}, {"label": "Wed", "value": 40}]}},
        {"type": "comparison", "section": "reported", "headline": "Two sides, two accounts", "narration": n + " According to each side.", "claim_ids": ["c3"],
         "comparison": {"left_label": "Israel says", "right_label": "Militants say", "rows": [
             {"metric": "Targets", "left": "40 struck", "right": "Disputed", "claim_id": "c3"},
             {"metric": "Civilians", "left": "Warned first", "right": "Not confirmed", "claim_id": "c3"}]}},
        {"type": "timeline", "section": "unverified", "headline": "What cannot be verified", "narration": n + " This claim is unverified.", "claim_ids": ["c4"],
         "timeline": {"events": [{"date": "Dec 13", "text": "Convoy reported moving north", "claim_id": "c4"},
                                  {"date": "Dec 14", "text": "Unverified posts claim a strike", "claim_id": "c4"},
                                  {"date": "Dec 15", "text": "No independent confirmation yet", "claim_id": "c4"}]}},
        {"type": "watch_next", "section": "outlook", "headline": "What to watch next", "narration": n, "claim_ids": ["c2", "c5"],
         "watch_next": {"items": [{"what": "Whether delegations meet as scheduled", "when": "Monday"},
                                   {"what": "Any joint statement on a ceasefire", "when": "This week"},
                                   {"what": "UN access for aid convoys", "when": "Ongoing"}]}},
    ]
    return normalize_script(ScriptOut.model_validate({"title": "Talks resume as thousands are displaced", "summary": "A demonstration script for layout checks only.", "tags": ["demo"], "scenes": sc}))


def synthetic_image(path: Path, w=2400, h=1600) -> Path:
    x = np.linspace(0, 1, w)[None, :, None]
    y = np.linspace(0, 1, h)[:, None, None]
    arr = (np.array([40, 90, 160]) * (1 - y) + np.array([230, 170, 90]) * y) * (0.6 + 0.4 * x)
    im = Image.fromarray(arr.astype(np.uint8))
    d = ImageDraw.Draw(im)
    for i in range(14):
        bx = int(w * (0.05 + i * 0.065))
        bh = int(h * (0.25 + 0.3 * ((i * 37) % 10) / 10))
        d.rectangle((bx, h - bh, bx + int(w * 0.05), h), fill=(20, 24, 36))
    im.save(path, "JPEG", quality=88)
    return path


def render_contact_sheet(out_dir: Path, layout: Layout, times=(0.3, 2.5)) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    reg, claims, script = Registry.load(), sample_claims(), sample_script()
    img_path = synthetic_image(Path(tempfile.mkdtemp()) / "demo.jpg")
    res = SimpleNamespace(path=img_path, credit_short="Archive photo: Demo Author / CC BY 4.0")
    tiles = []
    for i, sc in enumerate(script.scenes, 1):
        ctx = SceneCtx(sc, layout, 4.0, "World Brief", claims, reg, i, len(script.scenes),
                       image=res if sc.type == "photo" else None,
                       subtitles=[(0, 2, "Subtitle chunk one sample text"), (2, 4, "Chunk two appears later")], show_subtitles=layout.portrait)
        s = build_scene(ctx)
        for t in times:
            tiles.append(Image.fromarray(s.frame(t)))
    tw = 360 if layout.portrait else 640
    th = int(tw * layout.h / layout.w)
    cols = 4 if layout.portrait else 2
    rows = (len(tiles) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * tw, rows * th), (0, 0, 0))
    for k, t_ in enumerate(tiles):
        sheet.paste(t_.resize((tw, th)), ((k % cols) * tw, (k // cols) * th))
    p = out_dir / f"contact_{'9x16' if layout.portrait else '16x9'}.png"
    sheet.save(p)
    return p
