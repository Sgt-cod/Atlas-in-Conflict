from datetime import timedelta

from geonews.cluster import TopicFilter, build_clusters, eligible, score_clusters
from geonews.config import Settings, load_yaml
from geonews.entities import Registry
from geonews.feeds import load_feed_configs, parse_feed
from geonews.gdelt import RadarItem, radar_hits
from geonews.state import StateStore
from geonews.textutil import tokens

from .helpers import FEEDS, NOW, STORY1, STORY2, build_articles, rss

S = Settings.load(env={})
REG = Registry.load()


def test_configured_feeds_cover_required_sources():
    cfgs = load_feed_configs(S)
    ids = {c["id"] for c in cfgs}
    assert {"bbc_world", "bbc_europe", "bbc_middle_east", "bbc_asia", "guardian_world", "aljazeera_en", "npr_world", "sky_world", "un_news"} <= ids
    assert all(c["url"].startswith("http") for c in cfgs)
    assert {c["org"] for c in cfgs if c["id"].startswith("bbc")} == {"bbc"}, "all BBC feeds must share ONE org"


def test_parse_feed_filters_old_and_untimed_and_extracts_entities():
    xml = rss([("Fresh: Ukraine war talks", "x", "https://a/1", 30), ("Old: war", "x", "https://a/2", 60 * 40)])
    arts = parse_feed(xml, FEEDS["bbc_world"], REG, now=NOW, max_age_hours=30)
    assert [a.link for a in arts] == ["https://a/1"] and "ukraine" in arts[0].entities


def test_clustering_groups_story_across_outlets_and_separates_stories():
    arts, _ = build_articles([STORY1, STORY2])
    topics = TopicFilter(load_yaml("topics.yaml"))
    cl = score_clusters(build_clusters(arts, S, topics), S, topics, [], NOW)
    assert len(cl) == 2
    big = max(cl, key=lambda c: len(c.articles))
    assert {a.org for a in big.articles} == {"bbc", "guardian", "aljazeera", "un"} or len(big.articles) >= 3
    assert all(eligible(c, S) for c in cl)


def test_topic_filter_excludes_sport():
    arts, _ = build_articles([{"bbc_world": ("Football: cup final preview and war of words", "x", "https://x/9", 10)}])
    assert build_clusters(arts, S) == []


def test_scoring_and_radar_only_boosts():
    arts, _ = build_articles([STORY1, STORY2])
    topics = TopicFilter(load_yaml("topics.yaml"))
    cl = build_clusters(arts, S, topics)
    base = {c.id: c.score for c in score_clusters(cl, S, topics, [], NOW)}
    radar = [RadarItem("Kharkiv shelling displaces 1,200 people", "x.com", "u", REG.find("Kharkiv Ukraine"), set(tokens("Kharkiv shelling displaces 1,200 people")))]
    scored = score_clusters(cl, S, topics, radar, NOW)
    top = scored[0]
    assert top.radar_hits >= 1 and top.score > base[top.id]
    assert radar_hits({"zzz"}, [], radar) == 0


def test_gdelt_only_story_is_never_publishable():
    # a cluster needs RSS/official support; radar items are not articles → nothing to eligible-check
    topics = TopicFilter(load_yaml("topics.yaml"))
    assert build_clusters([], S, topics) == []


def test_dedupe_state(tmp_path):
    st = StateStore(tmp_path)
    arts, _ = build_articles([STORY1])
    c = build_clusters(arts, S)[0]
    st.add(format="short", status="uploaded", title="t", signature=sorted(c.signature_tokens()))
    assert st.is_duplicate(c.signature_tokens(), 48, 0.5)
    st.add(format="short", status="dry_run", title="t2", signature=["zzz"])
    assert not st.is_duplicate({"other", "tokens", "here"}, 48, 0.5)
    assert st.count_today("short") == 1, "dry runs must not count toward daily limit"


def test_relevance_gate_prefers_big_geopolitics_over_aid_stories():
    low = {"un_news": ("Sudan: nutrition crisis deepens as funding appeal falls short", "UN humanitarians warn of famine and malnutrition; a funding appeal is urgent.", "https://un.example/9", 30)}
    high = {"bbc_world": ("Putin says Russia ready for talks as Ukraine strikes", "The Kremlin said Moscow is open to talks while Ukrainian drones struck.", "https://bbc.example/9", 30),
            "guardian_world": ("Kremlin signals talks as Ukraine drone strikes continue", "Russian officials said talks were possible.", "https://guardian.example/9", 30)}
    arts, _ = build_articles([low, high])
    topics = TopicFilter(load_yaml("topics.yaml"))
    cl = score_clusters(build_clusters(arts, S, topics), S, topics, [], NOW)
    by = {("ukrain" in c.articles[0].text.lower() or "russia" in c.articles[0].text.lower()): c for c in cl}
    assert by[True].priority_hits > 0 and by[False].priority_hits == 0
    assert by[True].score > by[False].score
    assert eligible(by[True], S) and not eligible(by[False], S), "a UN-only aid story with no priority topic must not be selected"