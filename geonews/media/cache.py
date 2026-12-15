"""External media cache. Lives OUTSIDE the repo tree (default ~/.cache/geonews/media, restored by
actions/cache in CI). Nothing downloaded is ever committed."""
from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path

from PIL import Image, ImageOps

from .. import http
from ..logging_setup import get_logger
from .types import Candidate

log = get_logger("media.cache")
POLICY_VERSION = 1


class MediaCache:
    def __init__(self, root: str | Path, max_mb: float = 12):
        self.root = Path(os.path.expanduser(str(root)))
        self.root.mkdir(parents=True, exist_ok=True)
        self.max_bytes = int(max_mb * 1024 * 1024)
        self.index_path = self.root / "index.json"
        self.index: dict = {"decisions": {}, "files": {}}
        if self.index_path.exists():
            try:
                self.index = json.loads(self.index_path.read_text())
            except Exception:  # noqa: BLE001
                pass

    def save(self) -> None:
        self.index_path.write_text(json.dumps(self.index, indent=1))

    def _path(self, cand: Candidate) -> Path:
        h = hashlib.sha1(cand.key.encode()).hexdigest()[:16]
        return self.root / f"{h}.jpg"

    def fetch(self, cand: Candidate) -> tuple[Path, str, int, int]:
        """Download → validate with Pillow → store normalised JPEG. Returns (path, sha256, w, h)."""
        p = self._path(cand)
        meta = self.index["files"].get(cand.key)
        if p.exists() and meta:
            return p, meta["sha256"], meta["w"], meta["h"]
        raw = http.get_bytes(cand.file_url, max_bytes=self.max_bytes, timeout=40)
        im = Image.open(io.BytesIO(raw))
        im.verify()
        im = Image.open(io.BytesIO(raw))
        im = ImageOps.exif_transpose(im)
        if im.mode in ("RGBA", "LA", "P"):
            bg = Image.new("RGB", im.size, (255, 255, 255))
            im = im.convert("RGBA")
            bg.paste(im, mask=im.split()[-1])
            im = bg
        else:
            im = im.convert("RGB")
        if max(im.size) > 3000:
            im.thumbnail((3000, 3000))
        im.save(p, "JPEG", quality=90)
        sha = hashlib.sha256(p.read_bytes()).hexdigest()
        self.index["files"][cand.key] = {"sha256": sha, "w": im.width, "h": im.height}
        return p, sha, im.width, im.height

    def thumb_bytes(self, path: Path, side: int = 512) -> bytes:
        im = Image.open(path)
        im.thumbnail((side, side))
        b = io.BytesIO()
        im.save(b, "JPEG", quality=80)
        return b.getvalue()

    # request-level decision cache (avoids re-querying APIs for the same need)
    def get_decision(self, key: str) -> dict | None:
        d = self.index["decisions"].get(key)
        return d if d and d.get("policy") == POLICY_VERSION else None

    def put_decision(self, key: str, value: dict) -> None:
        self.index["decisions"][key] = {**value, "policy": POLICY_VERSION}
