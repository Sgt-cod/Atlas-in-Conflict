"""Optional abstract-background provider. OFF by default (flag pexels_fallback) and never used for news context."""
from __future__ import annotations

from .. import http
from .types import Candidate

API = "https://api.pexels.com/v1/search"


def search_background(query: str, api_key: str, orientation: str) -> list[Candidate]:
    d = http.get_json(API, params={"query": query, "per_page": 8, "orientation": orientation},
                      headers={"Authorization": api_key}, min_interval=0.5)
    out = []
    for p in d.get("photos", []):
        out.append(Candidate(
            provider="pexels", key=f"pexels:{p['id']}", title=p.get("alt") or query, creator=p.get("photographer", ""),
            license_raw="Pexels License", license_url="https://www.pexels.com/license/",
            file_url=(p.get("src") or {}).get("large2x", ""), page_url=p.get("url", ""),
            width=int(p.get("width") or 0), height=int(p.get("height") or 0), mime="image/jpeg", tags=[query]))
    return out
