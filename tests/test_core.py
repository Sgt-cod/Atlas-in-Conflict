import json
import logging

import pytest

from geonews.config import Settings
from geonews.logging_setup import Redactor
from geonews.media.license import classify
from geonews.numbers import extract_numbers, is_grounded, ungrounded_numbers_in


@pytest.mark.parametrize("raw,ok", [("CC BY 4.0", True), ("CC BY-SA 4.0", True), ("CC0", True), ("Public domain", True),
                                    ("PD-USGov", True), ("CC BY-NC 2.0", False), ("CC BY-ND 2.0", False), ("CC BY-NC-SA 4.0", False),
                                    ("GFDL", False), ("All rights reserved", False), ("", False), ("Attribution", False)])
def test_license_policy(raw, ok):
    assert classify(raw).ok is ok


def test_license_nonfree_and_sa_flag():
    assert not classify("CC BY 4.0", nonfree=True).ok
    assert not classify("CC BY-SA 4.0", allow_sa=False).ok
    assert not classify("", url="https://creativecommons.org/licenses/by-nc/2.0/").ok
    assert classify("", url="https://creativecommons.org/licenses/by/4.0/").ok


def test_numbers_grounding():
    ev = extract_numbers("The UN says 1,200 people fled; 2.5 million need aid; three convoys stopped.")
    assert 1200 in ev and 2_500_000 in ev and 2.5 in ev and 3 in ev
    assert is_grounded("1,200", ev) and is_grounded("2.5 million", ev) and not is_grounded("1,300", ev)
    assert ungrounded_numbers_in("About 1,200 fled in 2024", ev) == []
    assert ungrounded_numbers_in("About 9,999 fled", ev) == ["9,999"]


def test_flags_and_overrides():
    s = Settings.load(env={"FF_PUBLISH_ENABLED": "true", "FF_VISION_CHECK": "", "GN_FORMATS__SHORT__PER_DAY": "2", "PIPELINE_ENABLED": "false"})
    assert s.flag("publish_enabled") and not s.flag("vision_check")
    assert s.fmt("short")["per_day"] == 2
    assert not s.pipeline_enabled()
    assert not Settings.load(env={}).publish_enabled(), "publishing must be OFF by default"


def test_missing_secret_reports_names_only():
    s = Settings.load(env={"GEMINI_API_KEY": "super-secret-value"})
    with pytest.raises(Exception) as e:
        s.require("GEMINI_API_KEY", "YOUTUBE_CREDENTIALS")
    assert "YOUTUBE_CREDENTIALS" in str(e.value) and "super-secret" not in str(e.value)


def test_log_redaction():
    env = {"GEMINI_API_KEY": "AIzaSyFAKEFAKEFAKEFAKEFAKEFAKEFAKE12345", "YOUTUBE_CREDENTIALS": json.dumps({"refresh_token": "1//abcdefghijklmnopqrstuvwxyz0123456789", "client_id": "cid-1234567890"})}
    r = Redactor(env)
    rec = logging.LogRecord("x", logging.INFO, "", 0, "key=%s url=https://api.telegram.org/bot123456789:ABCdefGHIjklMNOpqrsTUVwxyz0123456789/send tok=%s",
                            ("AIzaSyFAKEFAKEFAKEFAKEFAKEFAKEFAKE12345", "1//abcdefghijklmnopqrstuvwxyz0123456789"), None)
    r.filter(rec)
    assert "AIza" not in rec.msg and "ABCdef" not in rec.msg and "1//abc" not in rec.msg
