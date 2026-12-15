from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from .license import License
from .types import Candidate


class Manifest:
    """Per-video record of every image used (licence, credit, hash) and every one rejected (why)."""

    def __init__(self, run_id: str, title: str = ""):
        self.run_id, self.title = run_id, title
        self.used: list[dict] = []
        self.rejected: list[dict] = []

    def add_used(self, scene_idx: int, c: Candidate, lic: License, sha256: str, credit_short: str, credit_full: str) -> None:
        self.used.append({
            "scene": scene_idx, "provider": c.provider, "title": c.title, "creator": c.creator,
            "license": lic.code, "license_url": lic.url or c.license_url, "share_alike": lic.share_alike,
            "attribution_required": lic.attribution_required, "page_url": c.page_url, "file_url": c.file_url,
            "sha256": sha256, "date": c.date, "restrictions": c.restrictions or None,
            "credit_short": credit_short, "credit_full": credit_full,
            "retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        })

    def add_rejected(self, scene_idx: int, c: Candidate, reasons: list[str]) -> None:
        self.rejected.append({"scene": scene_idx, "provider": c.provider, "key": c.key, "title": c.title[:120],
                              "license": c.license_raw, "reasons": reasons})

    def credit_lines(self) -> list[str]:
        seen, out = set(), []
        for u in self.used:
            if u["credit_full"] not in seen:
                seen.add(u["credit_full"])
                out.append(u["credit_full"])
        return out

    def to_dict(self) -> dict:
        return {"run_id": self.run_id, "title": self.title, "used": self.used, "rejected": self.rejected}

    def write(self, path: str | Path) -> Path:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(self.to_dict(), indent=1, ensure_ascii=False))
        return p
