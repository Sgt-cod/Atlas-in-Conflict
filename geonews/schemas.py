"""Pydantic models for everything Gemini returns, plus the (flat) Gemini responseSchema."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field, ValidationError, model_validator

Kind = Literal["official_action", "event", "casualty", "attribution", "forecast"]
Status = Literal["confirmed", "reported", "unverified"]
Section = Literal["confirmed", "reported", "unverified", "outlook"]
Shot = Literal["portrait", "flag", "building", "city", "military", "crowd", "map", "generic"]
SceneType = Literal["photo", "number", "chart", "map", "timeline", "comparison", "watch_next"]

SECTION_ORDER = ["confirmed", "reported", "unverified", "outlook"]
STATUS_RANK = {"confirmed": 0, "reported": 1, "unverified": 2}


# ── stage 1: claims ─────────────────────────────────────────────────────────
class RawClaim(BaseModel):
    id: str = Field(pattern=r"^c\d{1,2}$")
    text: str = Field(min_length=8, max_length=280)
    kind: Kind
    proposed_status: Status
    attribution: Optional[str] = Field(default=None, max_length=80)
    evidence: list[str] = Field(default_factory=list)
    numbers: list[str] = Field(default_factory=list)


class ClaimSet(BaseModel):
    claims: list[RawClaim] = Field(min_length=1, max_length=14)


class Claim(BaseModel):
    """A claim after the deterministic rule engine has decided its final status."""
    id: str
    text: str
    kind: Kind
    status: Status
    attribution: Optional[str] = None
    evidence: list[str] = Field(default_factory=list)
    numbers: list[str] = Field(default_factory=list)
    reason: str = ""
    flags: list[str] = Field(default_factory=list)


# ── stage 2: scenes ─────────────────────────────────────────────────────────
class PhotoData(BaseModel):
    entity_ids: list[str] = Field(default_factory=list, max_length=3)
    search_terms: list[str] = Field(default_factory=list, max_length=3)
    shot: Shot = "generic"
    caption: Optional[str] = Field(default=None, max_length=90)


class NumberData(BaseModel):
    value: str = Field(min_length=1, max_length=20)
    unit: str = Field(default="", max_length=24)
    label: str = Field(min_length=3, max_length=90)
    claim_id: str
    as_of: Optional[str] = Field(default=None, max_length=30)


class Point(BaseModel):
    label: str = Field(min_length=1, max_length=18)
    value: float


class ChartData(BaseModel):
    kind: Literal["bar", "line"] = "bar"
    title: str = Field(min_length=3, max_length=70)
    unit: str = Field(default="", max_length=16)
    points: list[Point] = Field(min_length=2, max_length=8)
    claim_id: str


class MapData(BaseModel):
    highlight_ids: list[str] = Field(default_factory=list, max_length=6)
    marker_ids: list[str] = Field(default_factory=list, max_length=5)
    claim_id: str

    @model_validator(mode="after")
    def _non_empty(self):
        if not self.highlight_ids and not self.marker_ids:
            raise ValueError("map needs at least one highlight_id or marker_id")
        return self


class TimelineEvent(BaseModel):
    date: str = Field(min_length=2, max_length=22)
    text: str = Field(min_length=4, max_length=90)
    claim_id: str


class TimelineData(BaseModel):
    events: list[TimelineEvent] = Field(min_length=2, max_length=6)


class CompRow(BaseModel):
    metric: str = Field(min_length=2, max_length=34)
    left: str = Field(min_length=1, max_length=34)
    right: str = Field(min_length=1, max_length=34)
    claim_id: str


class ComparisonData(BaseModel):
    left_label: str = Field(min_length=1, max_length=22)
    right_label: str = Field(min_length=1, max_length=22)
    rows: list[CompRow] = Field(min_length=2, max_length=5)


class WatchItem(BaseModel):
    what: str = Field(min_length=4, max_length=100)
    when: str = Field(default="", max_length=30)


class WatchNextData(BaseModel):
    items: list[WatchItem] = Field(min_length=2, max_length=4)


_PAYLOAD = {"photo": "photo", "number": "number", "chart": "chart", "map": "map",
            "timeline": "timeline", "comparison": "comparison", "watch_next": "watch_next"}


class Scene(BaseModel):
    type: SceneType
    section: Section
    headline: str = Field(min_length=3, max_length=80)
    narration: str = Field(min_length=20, max_length=700)
    claim_ids: list[str] = Field(default_factory=list)
    photo: Optional[PhotoData] = None
    number: Optional[NumberData] = None
    chart: Optional[ChartData] = None
    map: Optional[MapData] = None
    timeline: Optional[TimelineData] = None
    comparison: Optional[ComparisonData] = None
    watch_next: Optional[WatchNextData] = None

    @model_validator(mode="after")
    def _payload_matches_type(self):
        want = _PAYLOAD[self.type]
        for name in _PAYLOAD.values():
            has = getattr(self, name) is not None
            if name == want and not has:
                raise ValueError(f"scene type '{self.type}' requires the '{want}' object")
            if name != want and has:
                setattr(self, name, None)  # tolerate stray payloads, drop them
        return self

    @property
    def data(self):
        return getattr(self, _PAYLOAD[self.type])

    def data_claim_ids(self) -> list[str]:
        d = self.data
        if self.type in ("number", "chart", "map"):
            return [d.claim_id]
        if self.type == "timeline":
            return [e.claim_id for e in d.events]
        if self.type == "comparison":
            return [r.claim_id for r in d.rows]
        return []


class ScriptOut(BaseModel):
    title: str = Field(min_length=10, max_length=95)
    summary: str = Field(min_length=20, max_length=420)
    tags: list[str] = Field(default_factory=list, max_length=14)
    scenes: list[Scene] = Field(min_length=3, max_length=14)


def normalize_script(s: ScriptOut) -> ScriptOut:
    """Make scene.claim_ids a superset of the claim ids used inside its data."""
    for sc in s.scenes:
        for cid in sc.data_claim_ids():
            if cid not in sc.claim_ids:
                sc.claim_ids.append(cid)
    return s


def pydantic_errors(e: ValidationError, limit: int = 8) -> list[str]:
    out = []
    for err in e.errors()[:limit]:
        loc = ".".join(str(x) for x in err["loc"])
        out.append(f"{loc}: {err['msg']}")
    return out


# ── Gemini responseSchema (flat; uppercase OpenAPI types) ───────────────────
def _s(t, **kw):
    d = {"type": t}
    d.update(kw)
    return d


STR = _s("STRING")
NSTR = _s("STRING", nullable=True)


def _arr(item, **kw):
    return _s("ARRAY", items=item, **kw)


def _obj(props: dict, required: list[str] | None = None, nullable=False):
    d = {"type": "OBJECT", "properties": props, "required": required or list(props)}
    if nullable:
        d["nullable"] = True
    return d


def claims_response_schema() -> dict:
    claim = _obj({
        "id": STR, "text": STR,
        "kind": _s("STRING", enum=["official_action", "event", "casualty", "attribution", "forecast"]),
        "proposed_status": _s("STRING", enum=["confirmed", "reported", "unverified"]),
        "attribution": NSTR, "evidence": _arr(STR), "numbers": _arr(STR),
    }, required=["id", "text", "kind", "proposed_status", "evidence", "numbers"])
    return _obj({"claims": _arr(claim)})


def script_response_schema() -> dict:
    ph = _obj({"entity_ids": _arr(STR), "search_terms": _arr(STR),
               "shot": _s("STRING", enum=["portrait", "flag", "building", "city", "military", "crowd", "map", "generic"]),
               "caption": NSTR}, required=["entity_ids", "search_terms", "shot"])
    ph["nullable"] = True
    num = _obj({"value": STR, "unit": STR, "label": STR, "claim_id": STR, "as_of": NSTR},
               required=["value", "label", "claim_id"], nullable=True)
    ch = _obj({"kind": _s("STRING", enum=["bar", "line"]), "title": STR, "unit": STR,
               "points": _arr(_obj({"label": STR, "value": _s("NUMBER")})), "claim_id": STR},
              required=["kind", "title", "points", "claim_id"], nullable=True)
    mp = _obj({"highlight_ids": _arr(STR), "marker_ids": _arr(STR), "claim_id": STR},
              required=["highlight_ids", "marker_ids", "claim_id"], nullable=True)
    tl = _obj({"events": _arr(_obj({"date": STR, "text": STR, "claim_id": STR}))}, nullable=True)
    cp = _obj({"left_label": STR, "right_label": STR,
               "rows": _arr(_obj({"metric": STR, "left": STR, "right": STR, "claim_id": STR}))}, nullable=True)
    wn = _obj({"items": _arr(_obj({"what": STR, "when": STR}, required=["what"]))}, nullable=True)
    scene = _obj({
        "type": _s("STRING", enum=["photo", "number", "chart", "map", "timeline", "comparison", "watch_next"]),
        "section": _s("STRING", enum=list(SECTION_ORDER)),
        "headline": STR, "narration": STR, "claim_ids": _arr(STR),
        "photo": ph, "number": num, "chart": ch, "map": mp, "timeline": tl, "comparison": cp, "watch_next": wn,
    }, required=["type", "section", "headline", "narration", "claim_ids"])
    return _obj({"title": STR, "summary": STR, "tags": _arr(STR), "scenes": _arr(scene)})


# ── tolerant length handling ────────────────────────────────────────────────
_NO_CLIP = {"narration", "value", "date", "id", "claim_id", "claim_ids", "entity_ids", "highlight_ids", "marker_ids"}


def _max_len(field) -> int | None:
    for m in field.metadata:
        if getattr(m, "max_length", None):
            return m.max_length
    return None


def _models_in(ann) -> list:
    import typing
    out = []
    if isinstance(ann, type) and issubclass(ann, BaseModel):
        return [ann]
    for a in typing.get_args(ann):
        out += _models_in(a)
    return out


def clip_to_limits(data, model):
    """Trim on-screen strings that are a few characters too long (e.g. 'what' > 100 chars) so one verbose
    field does not throw away a whole script. Never touches narration or numbers/ids."""
    if isinstance(data, list):
        return [clip_to_limits(x, model) for x in data]
    if not isinstance(data, dict):
        return data
    for name, f in model.model_fields.items():
        if name not in data or name in _NO_CLIP or data[name] is None:
            continue
        v, ml = data[name], _max_len(f)
        if isinstance(v, str) and ml and len(v) > ml:
            cut = v[: ml - 1]
            if " " in cut[ml // 2:]:
                cut = cut[: cut.rfind(" ")]
            data[name] = cut.rstrip(" ,;:-") + "\u2026"
        elif isinstance(v, list) and ml and len(v) > ml:
            data[name] = v[:ml]
        subs = _models_in(f.annotation)
        if subs and isinstance(data[name], (dict, list)):
            data[name] = clip_to_limits(data[name], subs[0])
    return data


def degrade_incomplete_scenes(raw):
    """If the model picked a visual type but forgot its data object (e.g. type 'map' without 'map'),
    fall back to a plain photo scene instead of discarding the whole story. watch_next is left alone."""
    if not isinstance(raw, dict):
        return raw
    for sc in raw.get("scenes") or []:
        if not isinstance(sc, dict):
            continue
        want = _PAYLOAD.get(sc.get("type"))
        if want and want != "watch_next" and want != "photo" and not sc.get(want):
            sc["type"] = "photo"
            sc["photo"] = {"entity_ids": [], "search_terms": [], "shot": "generic"}
    return raw