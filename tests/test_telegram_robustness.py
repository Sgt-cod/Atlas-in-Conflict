from unittest import mock

import pytest

from geonews import telegram as T
from geonews.config import Settings


def tg():
    return T.Telegram(Settings.load(env={"TELEGRAM_BOT_TOKEN": "t", "TELEGRAM_CHAT_ID": "1"}))


def resp(status, body):
    r = mock.Mock()
    r.status_code = status
    r.json.return_value = body
    r.text = str(body)
    return r


def test_flood_control_429_is_retried():
    seq = [resp(429, {"ok": False, "description": "Too Many Requests", "parameters": {"retry_after": 1}}), resp(200, {"ok": True, "result": {}})]
    with mock.patch.object(T.requests, "post", side_effect=seq) as p, mock.patch.object(T.time, "sleep"):
        assert tg()._post("sendMessage", data={})["ok"]
    assert p.call_count == 2


def test_html_parse_error_falls_back_to_plain_text():
    seq = [resp(400, {"ok": False, "description": "Bad Request: can't parse entities: Unsupported start tag"}), resp(200, {"ok": True, "result": {}})]
    with mock.patch.object(T.requests, "post", side_effect=seq) as p:
        tg().send("<b>READY</b> a <weird & title")
    sent = p.call_args_list[1].kwargs["data"]
    assert "parse_mode" not in sent and "READY" in sent["text"] and "<b>" not in sent["text"]


def test_other_errors_still_raise():
    with mock.patch.object(T.requests, "post", return_value=resp(400, {"ok": False, "description": "chat not found"})):
        with pytest.raises(RuntimeError, match="chat not found"):
            tg()._post("sendMessage", data={})