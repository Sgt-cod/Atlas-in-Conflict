from __future__ import annotations

import math
from datetime import datetime, timezone

from .config import Settings, load_yaml
from .gdelt import RadarItem, radar_hits
from .logging_setup import get_logger
from .models import Article, Cluster
from .textutil import jaccard, sha1_short, tokens

log = get_logger("cluster")


class TopicFilter:
    def __init__(self, cfg: dict):
        self.inc = [k.lower() for k in cfg["include"]]
        self.exc = [k.lower() for k in cfg["exclude"]]
        self.boost = [k.lower() for k in cfg["conflict_boost"]]
        self.pri = [str(k).lower() for k in cfg.get("priority", [])]
        self.low = [str(k).lower() for k in cfg.get("low_priority", [])]

    @staticmethod
    def _hits(words: list[str], text: str, keys: list[str]) -> int:
        n = 0
        for k in keys:
            if " " in k:
                n += 1 if k in text else 0
            else:
                n += 1 if any(w.startswith(k) for w in words) else 0
        return n

    def accepts(self, a: Article) -> bool:
        text = a.text.lower()
        words = tokens(a.text, keep_stop=True)
        if self._hits(words, text, self.exc):
            return False
        return a.tier == "official" and bool(a.entities) or self._hits(words, text, self.inc) > 0

    def _cluster_hits(self, cluster: Cluster, keys: list[str]) -> int:
        if not keys:
            return 0
        text = " ".join(a.text.lower() for a in cluster.articles)
        return self._hits(tokens(text, keep_stop=True), text, keys)

    def priority_hits(self, cluster: Cluster) -> int:
        return self._cluster_hits(cluster, self.pri)

    def low_hits(self, cluster: Cluster) -> int:
        return self._cluster_hits(cluster, self.low)

    def boost_hits(self, cluster: Cluster) -> int:
        text = " ".join(a.text.lower() for a in cluster.articles)
        words = tokens(text, keep_stop=True)
        return self._hits(words, text, self.boost)


def _sim(a: Article, members: list[Article]) -> float:
    """Similarity of an article to a cluster (best member). Needs ≥3 shared salient tokens; a high
    overlap coefficient (≥5 shared) also counts, because outlets word the same story differently."""
    best, sa = 0.0, a.salient
    for m in members:
        sm = m.salient
        shared = sa & sm
        if len(shared) < 3:
            continue
        j = jaccard(sa, sm)
        cov = len(shared) / min(len(sa), len(sm))
        best = max(best, j, cov * 0.9 if len(shared) >= 5 else 0.0)
    return best


def build_clusters(articles: list[Article], settings: Settings, topics: TopicFilter | None = None) -> list[Cluster]:
    topics = topics or TopicFilter(load_yaml("topics.yaml", settings.config_dir))
    thr = settings.get("selection.cluster_threshold", 0.30)
    window = settings.get("selection.cluster_window_hours", 48)
    arts = sorted((a for a in articles if topics.accepts(a)), key=lambda a: a.published)
    clusters: list[Cluster] = []
    for a in arts:
        best, best_s = None, 0.0
        for c in clusters:
            if abs((a.published - c.newest).total_seconds()) / 3600 > window:
                continue
            s = _sim(a, c.articles)
            if s > best_s:
                best, best_s = c, s
        if best is not None and best_s >= thr:
            best.articles.append(a)
        else:
            clusters.append(Cluster(id="", articles=[a]))
    for c in clusters:
        c.id = sha1_short(*sorted(a.id for a in c.articles))
    log.info("%d articles → %d clusters", len(arts), len(clusters))
    return clusters


def score_clusters(clusters: list[Cluster], settings: Settings, topics: TopicFilter,
                   radar: list[RadarItem] | None = None, now: datetime | None = None) -> list[Cluster]:
    w = settings.get("selection.weights", {})
    now = now or datetime.now(timezone.utc)
    for c in clusters:
        age = (now - c.newest).total_seconds() / 3600
        parts = {
            "org": w.get("org", 2.0) * len(c.outlet_orgs),
            "official": w.get("official", 3.0) * (1 if c.officials else 0),
            "keyword": w.get("keyword", 1.0) * min(4, topics.boost_hits(c)),
            "recency": w.get("recency", 3.0) * math.exp(-age / 12),
        }
        c.priority_hits = topics.priority_hits(c)
        if c.priority_hits:
            parts["priority"] = w.get("priority", 5.0) * min(4, c.priority_hits)
        else:
            parts["low_priority"] = -w.get("low_priority", 4.0) * min(2, topics.low_hits(c))
        if radar and settings.flag("gdelt_radar"):
            c.radar_hits = radar_hits(c.signature_tokens(), c.entities, radar)
            parts["radar"] = w.get("radar", 1.5) * math.log1p(c.radar_hits)
        c.score_parts = {k: round(v, 2) for k, v in parts.items()}
        c.score = round(sum(parts.values()), 3)
    return sorted(clusters, key=lambda c: -c.score)


def eligible(c: Cluster, settings: Settings) -> bool:
    """Cheap pre-gate: enough independent support to even try to confirm something."""
    need = settings.get("selection.min_independent_orgs", 2)
    # relevance gate: must match a priority topic, OR be covered by many independent outlets (a proxy for global importance)
    if settings.get("selection.require_priority", False) and getattr(c, "priority_hits", 0) == 0 \
            and len(c.outlet_orgs) < settings.get("selection.min_orgs_without_priority", 4):
        return False
    return len(c.outlet_orgs) >= need or any(a.authority == "neutral" for a in c.officials) or \
        (c.officials and len(c.outlet_orgs) >= 1)