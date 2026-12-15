"""Wikidata: image properties of an entity + label guard (rejects wrong QIDs) + label search."""
from __future__ import annotations

from .. import http

API = "https://www.wikidata.org/w/api.php"
PROPS_BY_SHOT = {
    "portrait": ["P18"], "flag": ["P41", "P94"], "map": ["P242"],
    "building": ["P18", "P3451"], "city": ["P18", "P3451"],
    "military": ["P18"], "crowd": ["P18"], "generic": ["P18", "P41"],
}


def get_entity(qid: str) -> dict:
    d = http.get_json(API, params={"action": "wbgetentities", "ids": qid, "format": "json",
                                   "props": "labels|aliases|claims", "languages": "en"}, min_interval=0.3)
    return (d.get("entities") or {}).get(qid, {})


def names_of(ent: dict) -> list[str]:
    out = []
    lab = (ent.get("labels") or {}).get("en", {}).get("value")
    if lab:
        out.append(lab)
    out += [a["value"] for a in (ent.get("aliases") or {}).get("en", [])]
    return out


def image_files(ent: dict, props: list[str]) -> list[tuple[str, str]]:
    res = []
    for p in props:
        for c in (ent.get("claims") or {}).get(p, []):
            v = (((c.get("mainsnak") or {}).get("datavalue")) or {}).get("value")
            if isinstance(v, str):
                res.append((p, v))
    return res


def search_label(label: str, limit: int = 3) -> list[dict]:
    d = http.get_json(API, params={"action": "wbsearchentities", "search": label, "language": "en",
                                   "format": "json", "limit": limit, "type": "item"}, min_interval=0.3)
    return d.get("search", [])
