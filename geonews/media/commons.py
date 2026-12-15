"""Wikimedia Commons: file metadata (incl. licence) and search."""
from __future__ import annotations

import re

from .. import http
from ..textutil import strip_html
from .types import Candidate

API = "https://commons.wikimedia.org/w/api.php"
_EXT = "ImageDescription|Artist|LicenseShortName|License|LicenseUrl|DateTimeOriginal|DateTime|Categories|Restrictions|NonFree|AttributionRequired"


def _base(width: int) -> dict:
    return {"action": "query", "format": "json", "formatversion": "2", "prop": "imageinfo",
            "iiprop": "url|size|mime|extmetadata", "iiurlwidth": width, "iiextmetadatafilter": _EXT}


def _mv(ext: dict, key: str) -> str:
    return (ext.get(key) or {}).get("value", "") or ""


def parse_pages(data: dict, *, trusted: bool = False, origin: str | None = None) -> list[Candidate]:
    out: list[Candidate] = []
    for p in (data.get("query") or {}).get("pages", []):
        ii = (p.get("imageinfo") or [None])[0]
        if not ii:
            continue
        ext = ii.get("extmetadata") or {}
        title = p.get("title", "")
        out.append(Candidate(
            provider="commons", key=f"commons:{title}", title=re.sub(r"^File:", "", title),
            description=strip_html(_mv(ext, "ImageDescription")), creator=strip_html(_mv(ext, "Artist")),
            license_raw=_mv(ext, "LicenseShortName") or _mv(ext, "License"),
            license_url=_mv(ext, "LicenseUrl"), nonfree=_mv(ext, "NonFree").lower() == "true",
            file_url=ii.get("thumburl") or ii.get("url", ""), page_url=ii.get("descriptionurl", ""),
            width=int(ii.get("thumbwidth") or ii.get("width") or 0), height=int(ii.get("thumbheight") or ii.get("height") or 0),
            mime=("image/png" if ii.get("thumburl") and str(ii.get("mime")) == "image/svg+xml" else ii.get("mime", "")),
            date=strip_html(_mv(ext, "DateTimeOriginal") or _mv(ext, "DateTime")) or None,
            categories=[c for c in _mv(ext, "Categories").split("|") if c],
            restrictions=_mv(ext, "Restrictions"), trusted=trusted, origin_entity=origin))
    return out


def files_info(filenames: list[str], width: int = 2000, *, trusted: bool = False, origin: str | None = None) -> list[Candidate]:
    if not filenames:
        return []
    titles = "|".join("File:" + f.replace("File:", "") for f in filenames[:40])
    data = http.get_json(API, params={**_base(width), "titles": titles}, min_interval=0.3)
    return parse_pages(data, trusted=trusted, origin=origin)


def search(query: str, limit: int = 12, width: int = 2000) -> list[Candidate]:
    data = http.get_json(API, params={**_base(width), "generator": "search", "gsrnamespace": 6,
                                      "gsrsearch": f"{query} filetype:bitmap", "gsrlimit": limit}, min_interval=0.3)
    return parse_pages(data)
