import io

import pytest
from PIL import Image

from geonews import http
from geonews.config import Settings
from geonews.entities import Registry
from geonews.media.cache import MediaCache
from geonews.media.manifest import Manifest
from geonews.media.resolver import MediaResolver
from geonews.schemas import PhotoData

REG = Registry.load()


def jpg(w=1600, h=1000):
    b = io.BytesIO()
    Image.new("RGB", (w, h), (90, 120, 150)).save(b, "JPEG")
    return b.getvalue()


def commons_page(title, lic="CC BY-SA 4.0", desc="Kyiv city centre", date="2023-05-01", w=2000, h=1300, nonfree="false", cats="Kyiv"):
    ext = {"LicenseShortName": {"value": lic}, "Artist": {"value": "<a>Jane Doe</a>"}, "ImageDescription": {"value": desc},
           "DateTimeOriginal": {"value": date}, "Categories": {"value": cats}, "NonFree": {"value": nonfree}, "LicenseUrl": {"value": ""}}
    return {"title": f"File:{title}", "imageinfo": [{"url": f"https://upload.example/{title}", "thumburl": f"https://upload.example/t/{title}",
                                                       "descriptionurl": f"https://commons.example/File:{title}", "width": w, "height": h,
                                                       "thumbwidth": w, "thumbheight": h, "mime": "image/jpeg", "extmetadata": ext}]}


@pytest.fixture
def env(tmp_path, monkeypatch):
    s = Settings.load(env={"GN_MEDIA__CACHE_DIR": str(tmp_path / "cache")})
    cache = MediaCache(tmp_path / "cache")
    man = Manifest("t")
    calls = {"n": 0}

    def fake_json(url, params=None, **kw):
        calls["n"] += 1
        if "wikidata" in url:
            if params["action"] == "wbgetentities":
                return {"entities": {params["ids"]: {"labels": {"en": {"value": "Kyiv"}}, "aliases": {"en": [{"value": "Kiev"}]},
                                                    "claims": {"P18": [{"mainsnak": {"datavalue": {"value": "Kyiv_skyline.jpg"}}}]}}}}
            return {"search": []}
        if "commons" in url:
            if "titles" in params:
                return {"query": {"pages": PAGES["wikidata"]}}
            return {"query": {"pages": PAGES["search"]}}
        if "openverse" in url:
            return {"results": PAGES["openverse"]}
        raise AssertionError(url)

    PAGES = {"wikidata": [], "search": [], "openverse": []}
    monkeypatch.setattr(http, "get_json", fake_json)
    monkeypatch.setattr(http, "get_bytes", lambda url, **kw: jpg())
    return MediaResolver(s, REG, cache, man), man, PAGES, calls


def test_trusted_wikidata_image_is_used_with_credit_and_manifest(env):
    r, man, pages, _ = env
    pages["wikidata"] = [commons_page("Kyiv_skyline.jpg", desc="Skyline")]
    res = r.resolve(1, PhotoData(entity_ids=["kyiv"], shot="city"), "portrait")
    assert res and "Jane Doe" in res.credit_short and "CC BY-SA 4.0" in res.credit_short
    u = man.used[0]
    assert u["license"].startswith("CC BY-SA") and u["sha256"] and u["page_url"].startswith("https://commons")


def test_nc_nd_nonfree_unknown_rejected_and_logged(env):
    r, man, pages, _ = env
    pages["wikidata"] = [commons_page("a.jpg", "CC BY-NC 2.0"), commons_page("b.jpg", "CC BY-ND 4.0"),
                         commons_page("c.jpg", "CC BY 4.0", nonfree="true"), commons_page("d.jpg", "Some custom licence")]
    pages["search"], pages["openverse"] = [], []
    assert r.resolve(1, PhotoData(entity_ids=["kyiv"], shot="city"), "landscape") is None
    reasons = [x["reasons"][0] for x in man.rejected]
    assert len(man.rejected) >= 4 and all(x.startswith("license:") for x in reasons)


def test_wrong_context_rejected(env):
    r, man, pages, _ = env
    pages["wikidata"] = []
    pages["search"] = [commons_page("e.jpg", desc="Cosplay event in Paris"), commons_page("f.jpg", desc="Kyiv map of districts", cats="Maps"),
                       commons_page("g.jpg", desc="Unrelated beach in Spain", cats="Beaches"), commons_page("h.jpg", desc="Kyiv victims of the attack", cats="Kyiv")]
    pages["openverse"] = []
    assert r.resolve(1, PhotoData(entity_ids=["kyiv"], shot="city"), "portrait") is None
    why = " ".join(sum((x["reasons"] for x in man.rejected), []))
    assert "context_blocklist" in why and "not_a_photo" in why and "no_entity_match" in why and "graphic" in why


def test_stale_or_undated_event_photos_rejected(env):
    r, man, pages, _ = env
    pages["search"] = [commons_page("old.jpg", desc="Ukraine army exercise", date="2014-03-01", cats="Ukraine"),
                       commons_page("nodate.jpg", desc="Ukraine troops", date="", cats="Ukraine")]
    assert r.resolve(1, PhotoData(entity_ids=["ukraine"], shot="military"), "landscape") is None
    why = " ".join(sum((x["reasons"] for x in man.rejected), []))
    assert "event_photo_too_old" in why and "event_photo_unknown_date" in why


def test_small_images_rejected_and_fallback_to_openverse(env):
    r, man, pages, _ = env
    pages["search"] = [commons_page("tiny.jpg", desc="Kyiv", w=400, h=300)]
    pages["openverse"] = [{"id": "ov1", "title": "Kyiv square", "creator": "Ann", "license": "by", "license_version": "2.0",
                           "license_url": "https://creativecommons.org/licenses/by/2.0/", "url": "https://ov.example/1.jpg",
                           "foreign_landing_url": "https://ov.example/p/1", "width": 2000, "height": 1300, "tags": [{"name": "kyiv"}]},
                          {"id": "ov2", "title": "Kyiv NC", "creator": "Bob", "license": "by-nc", "license_version": "2.0",
                           "license_url": "https://creativecommons.org/licenses/by-nc/2.0/", "url": "https://ov.example/2.jpg",
                           "foreign_landing_url": "https://ov.example/p/2", "width": 2000, "height": 1300, "tags": [{"name": "kyiv"}]}]
    res = r.resolve(1, PhotoData(entity_ids=["kyiv"], shot="generic"), "landscape")
    assert res and res.candidate.provider == "openverse" and res.license.code == "CC BY 2.0"
    assert any("too_small" in x["reasons"][0] for x in man.rejected) and any(x["reasons"][0].startswith("license:") for x in man.rejected)


def test_wrong_qid_is_ignored(env, monkeypatch):
    r, man, pages, _ = env
    reg_e = REG.get("kyiv")
    monkeypatch.setattr(reg_e, "wikidata", "Q999999999")
    orig = http.get_json

    def wrong(url, params=None, **kw):
        if "wikidata" in url and params["action"] == "wbgetentities":
            return {"entities": {params["ids"]: {"labels": {"en": {"value": "Some Other Thing"}}, "claims": {"P18": [{"mainsnak": {"datavalue": {"value": "x.jpg"}}}]}}}}
        return orig(url, params, **kw)

    monkeypatch.setattr(http, "get_json", wrong)
    pages["wikidata"] = [commons_page("x.jpg", desc="Not Kyiv")]
    assert r.resolve(1, PhotoData(entity_ids=["kyiv"], shot="city"), "portrait") is None


def test_decision_cache_avoids_second_lookup(env):
    r, man, pages, calls = env
    pages["wikidata"] = [commons_page("Kyiv_skyline.jpg")]
    req = PhotoData(entity_ids=["kyiv"], shot="city")
    assert r.resolve(1, req, "portrait")
    n = calls["n"]
    assert r.resolve(2, req, "portrait") and calls["n"] == n
