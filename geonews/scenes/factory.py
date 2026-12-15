from __future__ import annotations

from .base import BaseScene, SceneCtx
from .chart import ChartScene
from .compare import ComparisonScene
from .mapscene import MapScene
from .number import NumberScene
from .photo import PhotoScene
from .timeline import TimelineScene
from .watch import WatchNextScene

RENDERERS = {"photo": PhotoScene, "number": NumberScene, "chart": ChartScene, "map": MapScene,
             "timeline": TimelineScene, "comparison": ComparisonScene, "watch_next": WatchNextScene}


def build_scene(ctx: SceneCtx) -> BaseScene:
    return RENDERERS[ctx.scene.type](ctx)
