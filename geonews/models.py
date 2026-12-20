from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from .textutil import tokens


@dataclass
class Article:
    id: str
    title: str
    summary: str
    link: str
    feed_id: str
    source: str            # display name
    org: str               # independence group
    tier: str              # outlet | official
    authority: str         # "" | neutral | party
    published: datetime
    region: str = ""
    entities: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return f"{self.title}. {self.summary}".strip()

    @property
    def title_tokens(self) -> set[str]:
        return set(tokens(self.title))

    @property
    def salient(self) -> set[str]:
        return self.title_tokens | set(tokens(self.summary)[:30]) | {f"ent:{e}" for e in self.entities[:3]}

    def age_hours(self, now: Optional[datetime] = None) -> float:
        now = now or datetime.now(timezone.utc)
        return max(0.0, (now - self.published).total_seconds() / 3600)


@dataclass
class Cluster:
    id: str
    articles: list[Article]
    score: float = 0.0
    radar_hits: int = 0
    priority_hits: int = 0
    score_parts: dict = field(default_factory=dict)

    @property
    def entities(self) -> list[str]:
        seen: dict[str, int] = {}
        for a in self.articles:
            for e in a.entities:
                seen[e] = seen.get(e, 0) + 1
        return [e for e, _ in sorted(seen.items(), key=lambda kv: -kv[1])]

    @property
    def outlet_orgs(self) -> set[str]:
        return {a.org for a in self.articles if a.tier == "outlet"}

    @property
    def officials(self) -> list[Article]:
        return [a for a in self.articles if a.tier == "official"]

    @property
    def headline(self) -> str:
        outl = [a for a in self.articles if a.tier == "outlet"] or self.articles
        return sorted(outl, key=lambda a: a.published)[0].title

    @property
    def newest(self) -> datetime:
        return max(a.published for a in self.articles)

    def signature_tokens(self) -> set[str]:
        s: set[str] = set()
        for a in self.articles:
            s |= a.title_tokens
        return s | {f"ent:{e}" for e in self.entities[:4]}