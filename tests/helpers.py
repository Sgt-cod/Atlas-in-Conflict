from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from types import SimpleNamespace

from geonews.demo import synthetic_image
from geonews.feeds import parse_feed
from geonews.entities import Registry

NOW = datetime.now(timezone.utc)


def rss(items: list[tuple[str, str, str, int]]) -> str:
    """items: (title, summary, link, minutes_ago)"""
    body = "".join(
        f"<item><title>{t}</title><description>{s}</description><link>{l}</link>"
        f"<pubDate>{format_datetime(NOW - timedelta(minutes=m))}</pubDate></item>" for t, s, l, m in items)
    return f'<?xml version="1.0"?><rss version="2.0"><channel><title>x</title>{body}</channel></rss>'


FEEDS = {
    "bbc_world": dict(id="bbc_world", name="BBC News", org="bbc", tier="outlet", region="world"),
    "guardian_world": dict(id="guardian_world", name="The Guardian", org="guardian", tier="outlet", region="world"),
    "aljazeera_en": dict(id="aljazeera_en", name="Al Jazeera English", org="aljazeera", tier="outlet", region="world"),
    "un_news": dict(id="un_news", name="UN News", org="un", tier="official", authority="neutral", region="world"),
    "npr_world": dict(id="npr_world", name="NPR", org="npr", tier="outlet", region="world"),
    "sky_world": dict(id="sky_world", name="Sky News", org="sky", tier="outlet", region="world"),
}

STORY1 = {
    "bbc_world": ("Thousands flee as fighting intensifies near Kharkiv", "The UN says 1,200 people have been displaced in the Kharkiv region after overnight shelling. Talks are due to resume on Monday.", "https://bbc.example/1", 120),
    "guardian_world": ("Kharkiv shelling forces 1,200 from homes, UN says", "Ukrainian officials said talks with Russia would resume on Monday.", "https://guardian.example/1", 100),
    "aljazeera_en": ("Fighting near Kharkiv displaces civilians as peace talks loom", "Russia's defence ministry said it struck military targets; Ukraine disputes this. Unverified posts claim a second convoy was hit.", "https://aj.example/1", 80),
    "un_news": ("Ukraine: 1,200 displaced near Kharkiv, UN humanitarians warn", "UN humanitarians say 1,200 people have been displaced by fighting near Kharkiv and need urgent aid.", "https://un.example/1", 60),
}
STORY2 = {
    "npr_world": ("Sudan aid convoy blocked as ceasefire talks stall", "Aid agencies say a convoy carrying food was blocked near Khartoum. Ceasefire talks have stalled.", "https://npr.example/2", 90),
    "sky_world": ("Khartoum aid convoy blocked, ceasefire talks stall, agencies say", "Humanitarian agencies said a food convoy was stopped near Khartoum as ceasefire talks stalled.", "https://sky.example/2", 70),
    "bbc_world": ("Sudan: food convoy stopped near Khartoum as ceasefire talks stall", "The UN says its food convoy was stopped near Khartoum. Ceasefire talks are stalled.", "https://bbc.example/2", 50),
    "guardian_world": ("Khartoum food convoy halted as ceasefire talks stall, UN says", "The UN said a food convoy was halted near Khartoum while ceasefire talks stalled.", "https://guardian.example/2", 40),
}


def build_articles(stories: list[dict], registry: Registry | None = None):
    reg = registry or Registry.load()
    arts = []
    for story in stories:
        for fid, (t, s, l, m) in story.items():
            arts += parse_feed(rss([(t, s, l, m)]), FEEDS[fid], reg, now=NOW, max_age_hours=30)
    return arts, {}


FILLER = "Here is some context behind that development for viewers who are following this story closely each day."


class FakeLLM:
    """Deterministic stand-in for Gemini: derives claims from evidence ids and writes a rule-abiding script."""

    def __init__(self, registry: Registry, fail_script_times: int = 0):
        self.reg, self.calls, self.fail = registry, [], fail_script_times

    def generate_json(self, system, user, schema=None, *, images=None):
        self.calls.append("claims" if "fact-extraction" in system else "script")
        if "fact-extraction" in system:
            return self._claims(user)
        return self._script(system, user)

    def _claims(self, user):
        ev = re.findall(r"\[(a\d+)\] (OUTLET|OFFICIAL[^\s]*) · ([^·]+) · .*?\nTITLE: (.*?)\nSUMMARY: (.*?)(?=\n\n\[a|\n\nExtract)", user, re.S)
        rows = [dict(id=i, off=o.startswith("OFFICIAL"), src=s.strip(), title=t, summ=m) for i, o, s, t, m in ev]
        claims = []
        n = 0
        # strongest claim: all evidence agrees → event/casualty
        ids = [r["id"] for r in rows]
        top = rows[0]
        n += 1
        text = re.sub(r"\s+", " ", top["summ"].split(".")[0]).strip() + "."
        claims.append(dict(id=f"c{n}", text=text, kind="casualty" if re.search(r"\d", text) else "event", proposed_status="confirmed",
                           attribution=None, evidence=ids, numbers=re.findall(r"\d[\d,]*", text)))
        for r in rows[1:3]:
            n += 1
            claims.append(dict(id=f"c{n}", text=f"{r['src']} reports: {r['title']}.", kind="event", proposed_status="reported",
                               attribution=r["src"], evidence=[r["id"]], numbers=[]))
        n += 1
        claims.append(dict(id=f"c{n}", text="Analysts expect the next round of talks to focus on a ceasefire.", kind="forecast",
                           proposed_status="reported", attribution="analysts", evidence=ids[:1], numbers=[]))
        n += 1
        claims.append(dict(id=f"c{n}", text="Unverified online posts claim a second convoy was hit.", kind="event",
                           proposed_status="unverified", attribution="online posts", evidence=ids[-1:], numbers=[]))
        return {"claims": claims}

    def _script(self, system, user):
        if self.fail:
            self.fail -= 1
            return {"title": "Too short", "summary": "x", "tags": [], "scenes": []}
        claims = json.loads(re.search(r"FINAL CLAIMS \(immutable statuses\)\n(.*?)\n\nREGISTRY", user, re.S).group(1))
        lo, hi = [int(x) for x in re.search(r"(\d+)-(\d+) narration words", system).groups()]
        smin = int(re.search(r"(\d+)-(\d+) scenes", system).group(1))
        order = {"confirmed": 0, "reported": 1, "unverified": 2}
        claims.sort(key=lambda c: (order[c["status"]], c["id"]))
        scenes = []

        def narr(c):
            t = c["text"].rstrip(".")
            if c["status"] == "confirmed":
                return t + "."
            if c["status"] == "reported":
                return f"According to {c['attribution'] or 'a news outlet'}, {t[0].lower() + t[1:]}."
            return f"This is unverified and could not be confirmed: {t[0].lower() + t[1:]}."

        def ents(c):
            return [e for e in self.reg.find(c["text"]) if e in self.reg][:1] or ["united_nations"]

        for c in claims:
            if c["status"] == "confirmed" and re.search(r"\d", c["text"]) and not any(s["type"] == "number" for s in scenes):
                v = re.search(r"\d[\d,]*", c["text"]).group(0)
                scenes.append(dict(type="number", section="confirmed", headline="The key figure", narration=narr(c), claim_ids=[c["id"]],
                                   number=dict(value=v, unit="", label="figure reported in the evidence", claim_id=c["id"])))
            else:
                place = next((e for e in self.reg.find(c["text"]) if self.reg.get(e).lat is not None), None)
                if place and c["status"] == "confirmed" and not any(s["type"] == "map" for s in scenes):
                    scenes.append(dict(type="map", section="confirmed", headline="Where this is happening", narration=narr(c), claim_ids=[c["id"]],
                                       map=dict(highlight_ids=[], marker_ids=[place], claim_id=c["id"])))
                else:
                    scenes.append(dict(type="photo", section=c["status"], headline="What we know so far", narration=narr(c), claim_ids=[c["id"]],
                                       photo=dict(entity_ids=ents(c), search_terms=[], shot="city")))
        scenes.append(dict(type="watch_next", section="outlook", headline="What to watch next",
                           narration="According to analysts, the next round of talks will be the main thing to watch in the coming days.",
                           claim_ids=[claims[0]["id"]], watch_next=dict(items=[dict(what="Whether talks resume as planned", when="Monday"),
                                                                              dict(what="Any announcement on aid access", when="This week")])))
        while len(scenes) < smin:
            scenes.insert(-1, dict(scenes[0], type="photo", number=None, map=None, headline="Background",
                                   photo=dict(entity_ids=["united_nations"], search_terms=[], shot="generic")))
            scenes[-2]["type"] = "photo"
        words = sum(len(s["narration"].split()) for s in scenes)
        i = 0
        while words < lo + 8:
            s = scenes[i % (len(scenes) - 1)]
            s["narration"] += " " + FILLER
            words += len(FILLER.split())
            i += 1
        return {"title": "Thousands displaced near Kharkiv as talks loom", "summary": "A neutral summary of what is confirmed, reported and unverified.",
                "tags": ["ukraine", "kharkiv"], "scenes": scenes}


class FakeResolver:
    def __init__(self, manifest, tmp: Path):
        self.m, self.img = manifest, synthetic_image(tmp / "fake.jpg", 1600, 1000)
        self.calls = 0

    def resolve(self, idx, req, orientation):
        self.calls += 1
        from geonews.media.license import classify
        from geonews.media.types import Candidate
        c = Candidate(provider="commons", key="commons:File:Test.jpg", title="Test", creator="Test", license_raw="CC BY 4.0",
                      page_url="https://commons.example/x", file_url="https://upload.example/x.jpg")
        full = "“Test” by Test — CC BY 4.0 — via Wikimedia Commons: https://commons.example/x"
        self.m.add_used(idx, c, classify("CC BY 4.0"), "deadbeef", "Archive photo: Test / CC BY 4.0", full)
        return SimpleNamespace(path=self.img, credit_short="Archive photo: Test / CC BY 4.0",
                               credit_full="“Test” by Test — CC BY 4.0 — via Wikimedia Commons: https://commons.example/x")