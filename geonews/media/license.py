"""License policy. Accept: CC0, public domain, CC BY, CC BY-SA (configurable).
Reject: any NC / ND, GFDL, Free Art, unknown, non-free, "all rights reserved"."""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass
class License:
    code: str
    ok: bool
    reason: str = ""
    share_alike: bool = False
    attribution_required: bool = True
    url: str = ""


def _rej(code: str, reason: str, url: str = "") -> License:
    return License(code or "unknown", False, reason, url=url)


def classify(raw: str | None, version: str | None = None, url: str | None = None, *,
             nonfree: bool = False, allow_sa: bool = True) -> License:
    raw = (raw or "").strip()
    url = (url or "").strip()
    low = raw.lower().replace("_", "-")
    ulow = url.lower()
    if nonfree:
        return _rej(raw, "non-free file", url)
    if not raw and not url:
        return _rej("", "no license information")

    # URL path is the most reliable signal for CC licenses
    m = re.search(r"creativecommons\.org/(licenses|publicdomain)/([a-z0-9-]+)/?([\d.]*)", ulow)
    if m:
        kind, slug, ver = m.groups()
        if kind == "publicdomain":
            return License("CC0" if "zero" in slug else "PDM", True, "public domain dedication",
                           attribution_required=False, url=url)
        low = "cc-" + slug
        version = version or ver

    toks = [t for t in re.split(r"[\s/,;()+]+|-", low) if t]
    ver = version or next((t for t in toks if re.fullmatch(r"\d\.\d", t)), "")

    if low in ("cc0", "cc-zero", "cc0-1.0") or low.startswith("cc0") or "cc-zero" in low:
        return License("CC0", True, attribution_required=False, url=url)
    if low in ("pdm", "pdm-1.0") or "public domain" in low or low.startswith("pd-") or low == "pd" or \
            "no known copyright" in low or low.startswith("pd "):
        return License("Public domain", True, attribution_required=False, url=url)
    if "gfdl" in toks or "free art" in low or low == "fal":
        return _rej(raw, "GFDL/Free Art licences are not accepted (impractical for video)", url)

    if toks and (toks[0] == "cc" or toks[0] == "creativecommons"):
        elems = {t for t in toks[1:] if t in {"by", "nc", "nd", "sa"}}
        if "nc" in elems or "nd" in elems:
            return _rej(raw, "NC/ND licence — rejected", url)
        if "by" in elems:
            sa = "sa" in elems
            if sa and not allow_sa:
                return License(raw, False, "BY-SA disabled by flag allow_share_alike", share_alike=True, url=url)
            code = "CC BY" + ("-SA" if sa else "") + (f" {ver}" if ver else "")
            return License(code, True, share_alike=sa, url=url)
    return _rej(raw, "unrecognised or restrictive licence", url)


def from_openverse(license_: str, version: str | None, url: str | None, **kw) -> License:
    l = (license_ or "").lower()
    if l in ("cc0", "pdm"):
        return classify(l, None, url, **kw)
    return classify("cc-" + l, version, url, **kw)
