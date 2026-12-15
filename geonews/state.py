"""Small JSON state (published log, dedupe signatures, run summaries).

In CI it lives on the orphan `state` branch (scripts/state_sync.sh), NOT on main, so the code
repo never fills up. Manifests are a few KB and pruned after `state.retention_days`.
"""
from __future__ import annotations

import json
import shutil
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .textutil import jaccard

COUNTED = {"uploaded"}                 # statuses that count toward daily limits & dedupe
DEDUPE = {"uploaded", "rejected"}      # statuses that block re-covering the same story


def _now() -> datetime:
    return datetime.now(timezone.utc)


class StateStore:
    def __init__(self, root: str | Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = self.root / "published.json"
        self.data = {"entries": []}
        if self.path.exists():
            try:
                self.data = json.loads(self.path.read_text())
            except json.JSONDecodeError:
                shutil.copy(self.path, self.path.with_suffix(".corrupt.json"))

    def save(self) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=1, ensure_ascii=False))
        tmp.replace(self.path)

    @property
    def entries(self) -> list[dict]:
        return self.data["entries"]

    def _recent(self, hours: float, statuses: set[str]) -> list[dict]:
        cut = (_now() - timedelta(hours=hours)).isoformat()
        return [e for e in self.entries if e["ts"] >= cut and e["status"] in statuses]

    def is_duplicate(self, sig: set[str], hours: float, threshold: float) -> dict | None:
        for e in self._recent(hours, DEDUPE):
            if jaccard(sig, set(e.get("signature", []))) >= threshold:
                return e
        return None

    def count_today(self, fmt: str) -> int:
        day = _now().strftime("%Y-%m-%d")
        return sum(1 for e in self.entries if e["ts"].startswith(day) and e["format"] == fmt and e["status"] in COUNTED)

    def add(self, **entry) -> dict:
        entry.setdefault("ts", _now().isoformat(timespec="seconds"))
        entry.setdefault("id", f"{int(time.time())}-{len(self.entries)}")
        self.entries.append(entry)
        self.save()
        return entry

    def set_status(self, video_id: str, status: str) -> bool:
        for e in self.entries:
            if e.get("video_id") == video_id:
                e["status"] = status
                e["status_ts"] = _now().isoformat(timespec="seconds")
                self.save()
                return True
        return False

    def last_uploaded(self, n: int) -> list[dict]:
        ups = [e for e in self.entries if e["status"] == "uploaded" and e.get("video_id")]
        return ups[-n:][::-1]

    def write_run(self, run_id: str, summary: dict, manifests: dict[str, dict] | None = None) -> Path:
        d = self.root / "runs" / _now().strftime("%Y-%m-%d")
        d.mkdir(parents=True, exist_ok=True)
        p = d / f"{run_id}.json"
        p.write_text(json.dumps({"summary": summary, "manifests": manifests or {}}, indent=1, ensure_ascii=False))
        return p

    def prune(self, retention_days: int) -> int:
        cut = (_now() - timedelta(days=retention_days)).strftime("%Y-%m-%d")
        n = 0
        runs = self.root / "runs"
        if runs.exists():
            for d in runs.iterdir():
                if d.is_dir() and d.name < cut:
                    shutil.rmtree(d)
                    n += 1
        keep_after = (_now() - timedelta(days=max(retention_days, 30) * 2)).isoformat()
        self.data["entries"] = [e for e in self.entries if e["ts"] >= keep_after]
        self.save()
        return n
