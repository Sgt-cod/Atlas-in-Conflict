import json
from pathlib import Path

import pytest

from geonews.cli import main as cli_main
from geonews.config import Settings
from geonews.entities import Registry
from geonews.pipeline import Pipeline
from geonews.state import StateStore
from geonews.video import probe

from .helpers import STORY1, STORY2, FakeLLM, FakeResolver, build_articles

pytestmark = pytest.mark.slow
REG = Registry.load()


def env_for(tmp, **extra):
    e = {"GN_TTS__PROVIDER": "silent", "GN_FORMATS__SHORT__WIDTH": "270", "GN_FORMATS__SHORT__HEIGHT": "480", "GN_FORMATS__SHORT__FPS": "8",
         "GN_FORMATS__LONG__WIDTH": "320", "GN_FORMATS__LONG__HEIGHT": "180", "GN_FORMATS__LONG__FPS": "6",
         "GN_MEDIA__CACHE_DIR": str(tmp / "cache"), "GN_STATE__DIR": str(tmp / "state"), "FF_GDELT_RADAR": "false",
         "FF_TELEGRAM_NOTIFY": "false", "GN_FORMATS__LONG__STORIES": "2"}
    e.update(extra)
    return e


class Spy:
    def __init__(self):
        self.uploads = []

    def upload(self, *a, **k):
        self.uploads.append((a, k))
        return {"video_id": "VID123", "url": "https://youtu.be/VID123", "privacy": "private"}


def make(tmp, llm=None, stories=(STORY1,), uploader=None, **extra):
    s = Settings.load(env=env_for(tmp, **extra))
    state = StateStore(tmp / "state")
    p = Pipeline(s, out_dir=tmp / "out", llm=llm or FakeLLM(REG), registry=REG, state=state,
                 articles_fn=lambda: build_articles(list(stories), REG),
                 resolver_factory=lambda m: FakeResolver(m, tmp), uploader=uploader)
    return p, state


def test_short_dry_run_end_to_end_no_publish(tmp_path):
    spy = Spy()
    p, state = make(tmp_path, uploader=spy)
    summ = p.run("short", 1)
    assert summ.errors == [] and len(summ.produced) == 1, summ
    out = summ.produced[0]
    assert out["status"] == "dry_run" and spy.uploads == [], "default must NEVER upload"
    mp4 = p.out / out["file"]
    info = probe(mp4)
    assert (info["width"], info["height"]) == (270, 480) and 15 < info["duration"] < 175
    man = json.loads(next(p.out.glob("manifest_*.json")).read_text())
    assert man["used"] and man["used"][0]["license"] and man["used"][0]["credit_full"]
    # dry runs don't consume the daily quota nor block dedupe
    assert state.count_today("short") == 0
    assert (p.out / "summary.json").exists()


def test_short_publish_uploads_private_and_blocks_duplicates(tmp_path):
    spy = Spy()
    creds = json.dumps({"client_id": "x", "client_secret": "y", "refresh_token": "z"})
    p, state = make(tmp_path, uploader=spy, FF_PUBLISH_ENABLED="true", YOUTUBE_CREDENTIALS=creds)
    summ = p.run("short", 1)
    assert summ.produced[0]["status"] == "uploaded" and len(spy.uploads) == 1
    (a, k) = spy.uploads[0]
    assert a[4] == "private", "first uploads must default to private"
    desc = a[2]
    assert "CONFIRMED" in desc and "REPORTED" in desc and "UNVERIFIED" in desc and "IMAGE CREDITS" in desc and "SOURCES" in desc
    assert state.count_today("short") == 1
    # same story again → deduped, nothing new
    p2, _ = make(tmp_path, uploader=Spy(), FF_PUBLISH_ENABLED="true", YOUTUBE_CREDENTIALS=creds)
    s2 = p2.run("short", 1)
    assert s2.produced == []


def test_publish_requires_credentials_before_rendering(tmp_path):
    p, _ = make(tmp_path, FF_PUBLISH_ENABLED="true")
    with pytest.raises(Exception) as e:
        p.run("short", 1)
    assert "YOUTUBE_CREDENTIALS" in str(e.value)


def test_daily_limit_guard(tmp_path):
    creds = json.dumps({"client_id": "x", "client_secret": "y", "refresh_token": "z"})
    p, state = make(tmp_path, uploader=Spy(), FF_PUBLISH_ENABLED="true", YOUTUBE_CREDENTIALS=creds, GN_FORMATS__SHORT__PER_DAY="1")
    state.add(format="short", status="uploaded", title="earlier", signature=["zzz"], video_id="OLD")
    assert p.run("short", 1).produced == []


def test_script_repair_loop_recovers_then_gives_up(tmp_path):
    p, _ = make(tmp_path, llm=FakeLLM(REG, fail_script_times=1))
    assert len(p.run("short", 1).produced) == 1
    p2, _ = make(tmp_path / "b", llm=FakeLLM(REG, fail_script_times=9))
    s2 = p2.run("short", 1)
    assert s2.produced == [] and s2.skipped and "validation" in s2.skipped[0]["reason"] or "schema" in str(s2.skipped)


def test_story_without_confirmation_is_skipped(tmp_path):
    only = {"bbc_world": ("Fighting near Kharkiv as shelling continues overnight", "Shelling hit the city, Russia says.", "https://bbc.example/z", 30),
            "npr_world": ("Kharkiv shelling continues overnight, Russia says", "Moscow says it hit targets in Kharkiv, Ukraine disputes it.", "https://npr.example/z", 20)}
    p, _ = make(tmp_path, stories=(only,))
    s = p.run("short", 1)
    assert s.produced == [] and s.skipped and "no confirmed claim" in s.skipped[0]["reason"]


def test_long_briefing_with_chapters(tmp_path):
    p, _ = make(tmp_path, stories=(STORY1, STORY2))
    s = p.run("long", 1)
    assert s.errors == [] and len(s.produced) == 1, s
    out = s.produced[0]
    info = probe(p.out / out["file"])
    assert (info["width"], info["height"]) == (320, 180) and info["duration"] > 60
    assert (p.out / "thumbnail.jpg").exists()


def test_kill_switch_and_publish_refusal(tmp_path, monkeypatch):
    monkeypatch.setenv("PIPELINE_ENABLED", "false")
    assert cli_main(["run", "--format", "short", "--out", str(tmp_path)]) == 0
    monkeypatch.delenv("PIPELINE_ENABLED")
    monkeypatch.setenv("FF_PUBLISH_ENABLED", "false")
    assert cli_main(["run", "--format", "short", "--publish", "--out", str(tmp_path)]) == 2


def test_rollback_marks_state(tmp_path, monkeypatch):
    from geonews import cli
    calls = []

    class FakeYT:
        def __init__(self, s): ...
        def set_privacy(self, v, p): calls.append(("private", v))
        def delete(self, v): calls.append(("delete", v))

    monkeypatch.setattr("geonews.youtube.YouTube", FakeYT)
    monkeypatch.setenv("GN_STATE__DIR", str(tmp_path / "st"))
    st = StateStore(tmp_path / "st")
    st.add(format="short", status="uploaded", video_id="AAA", title="t", signature=["a"])
    assert cli.main(["rollback", "--last", "1"]) == 0
    assert calls == [("private", "AAA")] and StateStore(tmp_path / "st").entries[0]["status"] == "rolled_back"
