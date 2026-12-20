from __future__ import annotations

from .config import Settings
from .models import Article
from .schemas import Claim, ScriptOut
from .textutil import truncate

LIMIT = 4800


def build_title(script_title: str, fmt: str, hashtags: str) -> str:
    t = script_title.strip().rstrip(".")
    if fmt == "short" and "#shorts" not in t.lower() and len(t) + 8 <= 100:
        t += " #Shorts"
    return truncate(t, 100)


def build_description(settings: Settings, script: ScriptOut, claims: dict[str, Claim], evidence: dict[str, Article],
                      credits: list[str], fmt: str, chapters: list[tuple[str, str]] | None = None) -> str:
    parts = [script.summary.strip(), ""]
    if not any(c.status == "confirmed" and c.kind != "forecast" for c in claims.values()):
        parts += ["⚠️ DEVELOPING STORY: the details below are reported by the sources named, but have not yet been independently confirmed.", ""]
    if chapters:
        parts += ["CHAPTERS"] + [f"{ts} {name}" for ts, name in chapters] + [""]
    for status, head in (("confirmed", "✅ CONFIRMED"), ("reported", "🟡 REPORTED (attributed, not independently confirmed)"),
                         ("unverified", "🔴 UNVERIFIED (could not be confirmed)")):
        rows = [c for c in claims.values() if c.status == status and c.kind != "forecast"]
        if rows:
            parts.append(head)
            for c in rows[:6]:
                parts.append(f"• {c.text}" + (f" ({c.attribution})" if c.attribution and status != "confirmed" else ""))
            parts.append("")
    used = {i for c in claims.values() for i in c.evidence}
    seen_org, src = set(), []
    for a in evidence.values():
        if a.id in used and (a.org, a.link) not in seen_org and len(src) < 8:
            seen_org.add((a.org, a.link))
            src.append(f"• {a.source}: {a.link}")
    if src:
        parts += ["SOURCES"] + src + [""]
    if credits:
        parts += ["IMAGE CREDITS (archive/illustrative images, not footage of the events described)"] + [f"• {c}" for c in credits[:12]] + [""]
    parts.append(settings.get("channel.disclosure").strip())
    url = settings.secret("CANAL_YOUTUBE_URL")
    if url:
        parts += ["", f"Subscribe: {url}"]
    parts += ["", settings.get("youtube.short_hashtags") if fmt == "short" else "#WorldNews #Geopolitics #News"]
    text = "\n".join(parts)
    return text if len(text.encode()) <= LIMIT else text.encode()[:LIMIT].decode("utf-8", "ignore").rsplit("\n", 1)[0]


def build_tags(script: ScriptOut, entity_labels: list[str]) -> list[str]:
    tags, total = [], 0
    for t in [*script.tags, *entity_labels, "geopolitics", "world news", "war news", "news explained"]:
        t = t.strip().lstrip("#")
        if t and t.lower() not in {x.lower() for x in tags} and total + len(t) + 1 <= 450:
            tags.append(t)
            total += len(t) + 1
    return tags