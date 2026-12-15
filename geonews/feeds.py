"""RSS/Atom ingestion. Failing feeds never abort a run; health is reported."""
from __future__ import annotations

import calendar
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import feedparser

from . import http
from .config import Settings, load_yaml
from .entities import Registry
from .logging_setup import get_logger
from .models import Article
from .textutil import sha1_short, strip_html, truncate

log = get_logger("feeds")


def load_feed_configs(settings: Settings) -> list[dict]:
    cfgs = [dict(f) for f in load_yaml("feeds.yaml", settings.config_dir)["feeds"]]
    if settings.flag("official_sources"):
        for o in load_yaml("official_sources.yaml", settings.config_dir)["official"]:
            if o.get("enabled", True):
                cfgs.append({**o, "tier": "official", "region": "official"})
    return cfgs


def _entry_time(e) -> datetime | None:
    for k in ("published_parsed", "updated_parsed", "created_parsed"):
        t = e.get(k)
        if t:
            return datetime.fromtimestamp(calendar.timegm(t), tz=timezone.utc)
    return None


def parse_feed(content: bytes | str, cfg: dict, registry: Registry,
               now: datetime | None = None, max_age_hours: float = 30) -> list[Article]:
    now = now or datetime.now(timezone.utc)
    parsed = feedparser.parse(content)
    out: list[Article] = []
    for e in parsed.entries:
        title = strip_html(e.get("title"))
        link = e.get("link") or ""
        if not title or not link:
            continue
        ts = _entry_time(e)
        if ts is None:
            continue
        ts = min(ts, now)  # clamp feeds that publish slightly-future timestamps
        if (now - ts).total_seconds() / 3600 > max_age_hours:
            continue
        summary = truncate(strip_html(e.get("summary") or e.get("description")), 500)
        art = Article(
            id=sha1_short(link or title), title=title, summary=summary, link=link,
            feed_id=cfg["id"], source=cfg.get("name", cfg["id"]), org=cfg.get("org", cfg["id"]),
            tier=cfg.get("tier", "outlet"), authority=cfg.get("authority", "") if cfg.get("tier") == "official" else "",
            published=ts, region=cfg.get("region", ""),
        )
        art.entities = registry.find(art.text)
        out.append(art)
    return out


def fetch_one(cfg: dict, registry: Registry, max_age_hours: float) -> tuple[str, list[Article], str | None]:
    try:
        r = http.request("GET", cfg["url"], timeout=20, retries=2,
                         headers={"Accept": "application/rss+xml, application/atom+xml, text/xml, */*"})
        if r.status_code != 200:
            return cfg["id"], [], f"HTTP {r.status_code}"
        arts = parse_feed(r.content, cfg, registry, max_age_hours=max_age_hours)
        return cfg["id"], arts, None
    except Exception as e:  # noqa: BLE001 — feed failures must not abort the run
        return cfg["id"], [], f"{type(e).__name__}: {e}"


def fetch_all(cfgs: list[dict], registry: Registry, max_age_hours: float = 30) -> tuple[list[Article], dict]:
    health: dict[str, dict] = {}
    arts: list[Article] = []
    with ThreadPoolExecutor(max_workers=6) as ex:
        for fid, items, err in ex.map(lambda c: fetch_one(c, registry, max_age_hours), cfgs):
            health[fid] = {"items": len(items), "error": err}
            if err:
                log.warning("feed %s failed: %s", fid, err)
            arts += items
    # de-duplicate by link
    seen, uniq = set(), []
    for a in arts:
        if a.link not in seen:
            seen.add(a.link)
            uniq.append(a)
    log.info("fetched %d articles from %d feeds (%d failed)", len(uniq), len(cfgs),
             sum(1 for h in health.values() if h["error"]))
    return uniq, health
