from __future__ import annotations

import hashlib
import html
import re
import unicodedata

STOP = set("""a an the of to in on at for from by with and or but as is are was were be been being it its this that these those
after before over under into out up down about amid says say said will would could should may might can has have had not no
near talks talk un official officials people report reports amid new news more than their his her they them he she we you i our your us today tonight latest live update updates""".split())

_TAG = re.compile(r"<[^>]+>")
_WS = re.compile(r"\s+")
_WORD = re.compile(r"[a-z0-9]+(?:['’-][a-z0-9]+)*")


def strip_html(s: str | None) -> str:
    if not s:
        return ""
    s = html.unescape(_TAG.sub(" ", s))
    return _WS.sub(" ", s).strip()


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return s.lower()


def tokens(s: str, keep_stop: bool = False) -> list[str]:
    out = []
    for w in _WORD.findall(norm(s)):
        w = w.replace("'", "").replace("’", "")
        if (keep_stop or w not in STOP) and len(w) > 1:
            out.append(w[:-1] if len(w) > 4 and w.endswith("s") and not w.endswith("ss") else w)
    return out


def jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def sha1_short(*parts: str, n: int = 10) -> str:
    return hashlib.sha1("||".join(parts).encode("utf-8")).hexdigest()[:n]


def slugify(s: str, n: int = 50) -> str:
    return re.sub(r"[^a-z0-9]+", "-", norm(s)).strip("-")[:n] or "item"


def truncate(s: str, n: int) -> str:
    s = _WS.sub(" ", s).strip()
    return s if len(s) <= n else s[: n - 1].rsplit(" ", 1)[0] + "…"


def word_count(s: str) -> int:
    return len(re.findall(r"\b[\w'’-]+\b", s))
