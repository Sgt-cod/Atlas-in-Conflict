"""GDELT DOC 2.0 as a RADAR only.

GDELT items are never shown to the script writer, never count as evidence and
never make a story publishable. They only boost the ranking of clusters that
are already supported by RSS/official sources.
"""
from __future__ import annotations

import time
from dataclasses import dataclass

from . import http
from .entities import Registry
from .logging_setup import get_logger
from .textutil import jaccard, tokens

log = get_logger("gdelt")
API = "https://api.gdeltproject.org/api/v2/doc/doc"


@dataclass
class RadarItem:
    title: str
    domain: str
    url: str
    entities: list[str]
    tokens: set[str]


def fetch_radar(queries: list[str], registry: Registry, timespan: str = "6h",
                max_records: int = 75) -> list[RadarItem]:
    items: list[RadarItem] = []
    for i, q in enumerate(queries):
        if i:
            time.sleep(5.5)  # GDELT asks for ≤1 request / 5 s
        try:
            r = http.request("GET", API, params={"query": q, "mode": "artlist", "format": "json",
                             "timespan": timespan, "maxrecords": max_records, "sort": "hybridrel"},
                             timeout=30, retries=2)
            if r.status_code != 200 or not r.text.strip().startswith("{"):
                log.warning("GDELT query %d returned non-JSON/%s", i, r.status_code)
                continue
            for a in r.json().get("articles", []):
                title = a.get("title") or ""
                if title:
                    items.append(RadarItem(title, a.get("domain", ""), a.get("url", ""),
                                           registry.find(title), set(tokens(title))))
        except Exception as e:  # noqa: BLE001
            log.warning("GDELT unavailable: %s", e)
    log.info("GDELT radar: %d items", len(items))
    return items


def radar_hits(cluster_tokens: set[str], cluster_entities: list[str], radar: list[RadarItem]) -> int:
    ents = set(cluster_entities[:4])
    hits = 0
    for it in radar:
        shared_ents = ents & set(it.entities)
        if jaccard(cluster_tokens, it.tokens) >= 0.25 or (len(shared_ents) >= 2 and len(cluster_tokens & it.tokens) >= 2):
            hits += 1
    return hits


def radar_only_topics(radar: list[RadarItem], clusters_tokens: list[set[str]], top: int = 5) -> list[str]:
    """Titles trending in GDELT that match NO RSS cluster — logged for awareness, never published."""
    out = []
    for it in radar:
        if all(jaccard(it.tokens, ct) < 0.2 for ct in clusters_tokens):
            out.append(it.title)
        if len(out) >= top:
            break
    return out
