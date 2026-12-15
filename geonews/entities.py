from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache

from .config import load_yaml
from .textutil import norm


@dataclass
class Entity:
    id: str
    type: str
    label: str
    aliases: list[str] = field(default_factory=list)
    wikidata: str | None = None
    iso3: str | None = None
    lat: float | None = None
    lon: float | None = None

    def names(self) -> list[str]:
        return [self.label, *self.aliases]


class Registry:
    def __init__(self, entities: list[Entity]):
        self.by_id = {e.id: e for e in entities}
        self._patterns: list[tuple[re.Pattern, str]] = []
        for e in entities:
            for name in e.names():
                flags = 0 if len(name) <= 3 else re.IGNORECASE
                self._patterns.append((re.compile(rf"(?<![\w]){re.escape(name)}(?![\w])", flags), e.id))

    @classmethod
    def load(cls, config_dir=None) -> "Registry":
        raw = load_yaml("entities.yaml", config_dir)["entities"]
        return cls([Entity(**r) for r in raw])

    def get(self, eid: str) -> Entity | None:
        return self.by_id.get(eid)

    def __contains__(self, eid: str) -> bool:
        return eid in self.by_id

    def ids(self) -> list[str]:
        return list(self.by_id)

    def find(self, text: str) -> list[str]:
        found: dict[str, int] = {}
        for pat, eid in self._patterns:
            n = len(pat.findall(text))
            if n:
                found[eid] = found.get(eid, 0) + n
        return [e for e, _ in sorted(found.items(), key=lambda kv: -kv[1])]

    def label_matches(self, eid: str, label: str) -> bool:
        e = self.by_id[eid]
        l = norm(label).strip()
        return any(norm(n).strip() == l for n in e.names())

    def prompt_list(self, only: list[str] | None = None) -> str:
        ids = only or self.ids()
        return "\n".join(f"- {i}: {self.by_id[i].label} ({self.by_id[i].type})" for i in ids if i in self.by_id)


@lru_cache(maxsize=1)
def default_registry() -> Registry:
    return Registry.load()
