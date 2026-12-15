from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from geonews.demo import sample_claims, sample_script, synthetic_image
from geonews.entities import Registry
from geonews.scenes.base import SceneCtx
from geonews.scenes.factory import RENDERERS, build_scene
from geonews.scenes.theme import Layout
from geonews.video import chunk_subtitles

REG = Registry.load()


@pytest.mark.parametrize("layout", [Layout(540, 960), Layout(960, 540)], ids=["9x16", "16x9"])
def test_every_scene_type_renders_and_animates(layout, tmp_path):
    img = SimpleNamespace(path=synthetic_image(tmp_path / "i.jpg"), credit_short="Archive photo: A / CC BY 4.0")
    script = sample_script()
    assert {s.type for s in script.scenes} == set(RENDERERS)
    for i, sc in enumerate(script.scenes, 1):
        ctx = SceneCtx(sc, layout, 3.0, "World Brief", sample_claims(), REG, i, 7, image=img if sc.type == "photo" else None,
                       subtitles=[(0, 1.5, "Hello there"), (1.5, 3, "More words")], show_subtitles=layout.portrait)
        s = build_scene(ctx)
        a, b = s.frame(0.1), s.frame(2.6)
        assert a.shape == (layout.h, layout.w, 3) and a.dtype == np.uint8
        assert np.abs(a.astype(int) - b.astype(int)).mean() > 0.2, f"{sc.type} is static"
        assert a.std() > 5, f"{sc.type} looks blank"


def test_photo_scene_falls_back_without_image():
    sc = sample_script().scenes[0]
    s = build_scene(SceneCtx(sc, Layout(540, 960), 2.0, "WB", sample_claims(), REG, image=None))
    assert s.frame(1.0).std() > 5


def test_status_note_shown_for_non_confirmed_only():
    sc = sample_script()
    conf = build_scene(SceneCtx(sc.scenes[1], Layout(540, 960), 2.0, "WB", sample_claims(), REG))
    rep = build_scene(SceneCtx(sc.scenes[3], Layout(540, 960), 2.0, "WB", sample_claims(), REG))
    assert conf.note is None and rep.note is not None


def test_subtitle_chunks_cover_duration():
    ch = chunk_subtitles("One two three four five six seven eight nine ten. Eleven twelve.", 6.0)
    assert ch[0][0] == 0 and abs(ch[-1][1] - 6.0) < 1e-6 and all(len(c[2].split()) <= 6 for c in ch)
