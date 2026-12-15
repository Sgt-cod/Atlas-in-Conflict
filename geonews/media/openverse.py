from __future__ import annotations

from .. import http
from .license import from_openverse
from .types import Candidate

API = "https://api.openverse.org/v1/images/"


def search(query: str, page_size: int = 15, token: str | None = None) -> list[Candidate]:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    d = http.get_json(API, params={"q": query, "license_type": "commercial,modification", "mature": "false",
                                   "category": "photograph", "page_size": page_size},
                      headers=headers, min_interval=1.0)
    out = []
    for r in d.get("results", []):
        lic = from_openverse(r.get("license", ""), r.get("license_version"), r.get("license_url"))
        out.append(Candidate(
            provider="openverse", key=f"openverse:{r.get('id')}", title=r.get("title") or "",
            description="", creator=r.get("creator") or "", license_raw=lic.code if lic.ok else (r.get("license") or ""),
            license_version=r.get("license_version") or "", license_url=r.get("license_url") or "",
            file_url=r.get("url") or "", page_url=r.get("foreign_landing_url") or "",
            width=int(r.get("width") or 0), height=int(r.get("height") or 0),
            mime="image/jpeg", tags=[t.get("name", "") for t in (r.get("tags") or [])],
        ))
    return out


def get_token(client_id: str | None, client_secret: str | None) -> str | None:
    """Optional: higher rate limits when OPENVERSE_CLIENT_ID/SECRET are set. Failure → anonymous access."""
    if not (client_id and client_secret):
        return None
    import requests
    try:
        r = requests.post("https://api.openverse.org/v1/auth_tokens/token/", timeout=20,
                          data={"grant_type": "client_credentials", "client_id": client_id, "client_secret": client_secret},
                          headers={"User-Agent": http.user_agent()})
        return r.json().get("access_token") if r.status_code == 200 else None
    except Exception:  # noqa: BLE001
        return None
