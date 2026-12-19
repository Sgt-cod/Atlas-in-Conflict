import json
import subprocess
from pathlib import Path

import pytest

from geonews.config import Settings
from geonews.music import mix_music, _probe

from .test_pipeline_e2e import REG, Spy, env_for, make  # noqa: F401
from .helpers import STORY1

pytestmark = pytest.mark.slow
CREDS = json.dumps({"client_id": "x", "client_secret": "y", "refresh_token": "z"})


class TG:
    def __init__(self, decision):
        self.decision, self.sent, self.timeout = decision, [], None

    def send(self, text, markup=None):
        self.sent.append(text)
        return {}

    def send_video(self, path, caption):
        self.sent.append("VIDEO")
        return True

    def ask_approval(self, text, timeout_s):
        self.timeout = timeout_s
        return self.decision


def run_with(tmp_path, decision, **extra):
    spy = Spy()
    p, _ = make(tmp_path, uploader=spy, FF_PUBLISH_ENABLED="true", YOUTUBE_CREDENTIALS=CREDS, FF_TELEGRAM_APPROVAL="true", **extra)
    p.notifier = TG(decision)
    summ = p.run("short", 1)
    return p, spy, summ


def test_timeout_does_not_publish_by_default(tmp_path):
    p, spy, summ = run_with(tmp_path, "timeout")
    assert spy.uploads == []
    assert p.notifier.timeout == 25 * 60


def test_timeout_publishes_when_enabled(tmp_path):
    p, spy, summ = run_with(tmp_path, "timeout", FF_AUTO_PUBLISH_ON_TIMEOUT="true")
    assert len(spy.uploads) == 1
    assert any("automatically" in m for m in p.notifier.sent)
    assert not any("Click received" in m for m in p.notifier.sent)


@pytest.mark.parametrize("decision", ["reject", "error"])
def test_reject_or_error_never_auto_publishes(tmp_path, decision):
    p, spy, summ = run_with(tmp_path, decision, FF_AUTO_PUBLISH_ON_TIMEOUT="true")
    assert spy.uploads == []


def test_pt_review_is_sent_before_approval(tmp_path):
    p, spy, summ = run_with(tmp_path, "reject")
    assert any("Roteiro (pt-BR)" in m or "tradução indisponível" in m for m in p.notifier.sent)


def test_music_mix_keeps_video_and_audio(tmp_path):
    v = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=160x120:d=6", "-f", "lavfi", "-i",
                    "sine=frequency=300:duration=6", "-c:v", "libx264", "-c:a", "aac", "-shortest", str(v)], check=True)
    s = Settings.load(env={"FF_MUSIC_ENABLED": "true"})
    mix_music(v, s, tmp_path)
    dur, has_audio = _probe(v)
    assert has_audio and 5.5 < dur < 6.2 and (tmp_path / "music_bed.wav").exists()


def test_music_disabled_leaves_file_untouched(tmp_path):
    v = tmp_path / "v.mp4"
    v.write_bytes(b"not a video")
    mix_music(v, Settings.load(env={"FF_MUSIC_ENABLED": "false"}), tmp_path)
    assert v.read_bytes() == b"not a video"
