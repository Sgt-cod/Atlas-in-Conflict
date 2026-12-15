"""Resolve a scene's photo request to ONE licensed, context-checked image.

Order: Wikidata image properties of the registry entities (trusted) → Commons search → Openverse
→ (optional, flag) Pexels abstract background. Every rejected candidate is logged in the manifest.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .. import http
from ..config import Settings
from ..entities import Registry
from ..logging_setup import get_logger
from ..schemas import PhotoData
from . import commons, openverse, pexels, wikidata
from .cache import MediaCache
from .license import License, classify
from .manifest import Manifest
from .types import Candidate

log = get_logger("media")
EVENT_SHOTS = {"military", "crowd"}
ALLOWED_MIME = {"image/jpeg", "image/png", "image/webp"}
GRAPHIC_HINTS = ["victim", "casualt", "massacre", "wounded", "injured", "dead ", "killed", "atrocit", "war crime"]
NON_PHOTO = ["flag of", "coat of arms", "logo", "map of", "locator", "emblem", "seal of", "diagram", "infographic", "svg"]


@dataclass
class Resolved:
    path: Path
    credit_short: str
    credit_full: str
    license: License
    candidate: Candidate
    sha256: str
    width: int
    height: int


def _year(s: str | None) -> int | None:
    m = re.search(r"(19|20)\d{2}", s or "")
    return int(m.group(0)) if m else None


def credit_texts(c: Candidate, lic: License) -> tuple[str, str]:
    who = (c.creator or "Unknown author").strip()
    who_short = who if len(who) <= 26 else who[:25].rsplit(" ", 1)[0] + "…"
    short = f"Archive photo: {who_short} / {lic.code}" if lic.attribution_required else f"Archive photo ({lic.code})"
    src = {"commons": "Wikimedia Commons", "openverse": "Openverse", "pexels": "Pexels"}.get(c.provider, c.provider)
    full = f"“{c.title}” by {who} — {lic.code} — via {src}: {c.page_url}"
    return short, full


class MediaResolver:
    def __init__(self, settings: Settings, registry: Registry, cache: MediaCache, manifest: Manifest, llm=None):
        self.s, self.reg, self.cache, self.manifest, self.llm = settings, registry, cache, manifest, llm
        self.allow_sa = settings.flag("allow_share_alike")
        self.blocklist = [w.lower() for w in settings.get("media.context_blocklist", [])]
        self.max_age = settings.get("media.max_event_photo_age_years", 6)
        self.reject_unknown_date = settings.get("media.reject_unknown_date_for_events", True)
        self.min_w = settings.get("media.min_width", 1000)
        self.openverse_token = openverse.get_token(settings.secret("OPENVERSE_CLIENT_ID"), settings.secret("OPENVERSE_CLIENT_SECRET"))
        self._qid_ok: dict[str, bool] = {}

    # ── evaluation ──────────────────────────────────────────────────────────
    def license_of(self, c: Candidate) -> License:
        if c.provider == "pexels":
            return License("Pexels License", True, attribution_required=False, url=c.license_url)
        return classify(c.license_raw, c.license_version, c.license_url, nonfree=c.nonfree, allow_sa=self.allow_sa)

    def evaluate(self, c: Candidate, req: PhotoData, now_year: int | None = None) -> list[str]:
        """Return rejection reasons ([] = acceptable)."""
        now_year = now_year or datetime.now(timezone.utc).year
        why: list[str] = []
        lic = self.license_of(c)
        if not lic.ok:
            why.append(f"license:{lic.reason or lic.code}")
        if c.mime and c.mime not in ALLOWED_MIME:
            why.append(f"mime:{c.mime}")
        if c.width and c.height and (max(c.width, c.height) < self.min_w or min(c.width, c.height) < 500):
            why.append(f"too_small:{c.width}x{c.height}")
        blob = c.blob()
        for w in self.blocklist:
            if w in blob:
                why.append(f"context_blocklist:{w}")
                break
        for g in GRAPHIC_HINTS:
            if g in blob:
                why.append(f"graphic:{g.strip()}")
                break
        if c.restrictions and any(k in c.restrictions.lower() for k in ("personality", "trademark")) and req.shot == "portrait":
            pass  # recorded in manifest; portraits of public figures are used editorially with credit
        ents = [self.reg.get(e) for e in req.entity_ids if self.reg.get(e)]
        if ents and not c.trusted:
            names = [n.lower() for e in ents for n in e.names()]
            if not any(re.search(rf"(?<!\w){re.escape(n)}(?!\w)", blob) for n in names):
                why.append("no_entity_match")
        if req.shot not in ("flag", "map") and not c.trusted:
            for bad in NON_PHOTO:
                if bad in blob:
                    why.append(f"not_a_photo:{bad}")
                    break
        if req.shot == "flag" and not c.trusted and "flag" not in blob:
            why.append("shot_mismatch:flag")
        if req.shot == "map" and not c.trusted and "map" not in blob:
            why.append("shot_mismatch:map")
        if req.shot in EVENT_SHOTS:
            y = _year(c.date)
            if y is None and self.reject_unknown_date:
                why.append("event_photo_unknown_date")
            elif y is not None and now_year - y > self.max_age:
                why.append(f"event_photo_too_old:{y}")
        return why

    def score(self, c: Candidate, req: PhotoData, orientation: str) -> float:
        sc = 3.0 if c.trusted else 0.0
        sc += 1.0 if c.provider == "commons" else 0.0
        sc += min(1.0, max(c.width, c.height) / 3000)
        if c.width and c.height:
            tall = c.height >= c.width
            sc += 1.0 if (orientation == "portrait") == tall else 0.0
        if req.search_terms and any(t.lower() in c.blob() for t in req.search_terms):
            sc += 1.0
        return sc

    # ── candidate gathering ─────────────────────────────────────────────────
    def _qid_valid(self, eid: str, ent: dict) -> bool:
        if eid not in self._qid_ok:
            labels = wikidata.names_of(ent)
            e = self.reg.get(eid)
            self._qid_ok[eid] = bool(e) and any(self.reg.label_matches(eid, l) for l in labels)
            if not self._qid_ok[eid]:
                log.error("registry QID for '%s' resolves to %s — IGNORING it (fix config/entities.yaml)", eid, labels[:2])
        return self._qid_ok[eid]

    def _wikidata_candidates(self, req: PhotoData) -> list[Candidate]:
        out: list[Candidate] = []
        for eid in req.entity_ids:
            e = self.reg.get(eid)
            if not e:
                continue
            qid = e.wikidata
            try:
                if not qid:
                    hits = [h for h in wikidata.search_label(e.label) if self.reg.label_matches(eid, h.get("label", ""))]
                    qid = hits[0]["id"] if hits else None
                if not qid:
                    continue
                ent = wikidata.get_entity(qid)
                if not self._qid_valid(eid, ent) and e.wikidata:
                    continue
                files = wikidata.image_files(ent, wikidata.PROPS_BY_SHOT.get(req.shot, ["P18"]))
                out += commons.files_info([f for _, f in files][:6], trusted=True, origin=eid)
            except Exception as ex:  # noqa: BLE001
                log.warning("wikidata path failed for %s: %s", eid, ex)
        return out

    def _search_terms(self, req: PhotoData) -> list[str]:
        base = [self.reg.get(e).label for e in req.entity_ids if self.reg.get(e)]
        terms = list(req.search_terms)
        q = []
        if base and terms:
            q += [f"{base[0]} {t}" for t in terms[:2]]
        q += base[:1] if base else []
        q += terms[:1] if not base else []
        return list(dict.fromkeys(q))[:3]

    def _vision_ok(self, path: Path, req: PhotoData) -> tuple[bool, str]:
        labels = ", ".join(self.reg.get(e).label for e in req.entity_ids if self.reg.get(e)) or ", ".join(req.search_terms)
        sys_p = "You vet images for a neutral news explainer. Answer JSON only."
        user = (f"Intended subject: {labels} (shot type: {req.shot}). Is this image (a) appropriate for a general news audience "
                "(no graphic violence, gore, or identifiable private individuals in distress), and (b) plausibly showing the intended subject "
                "rather than an unrelated place/person/event, a screenshot, a game, a film still or a meme? "
                'Return {"appropriate": bool, "matches": bool, "graphic": bool, "reason": string}.')
        try:
            r = self.llm.generate_json(sys_p, user, None, images=[self.cache.thumb_bytes(path)])
            ok = bool(r.get("appropriate")) and bool(r.get("matches")) and not r.get("graphic")
            return ok, str(r.get("reason", ""))[:120]
        except Exception as e:  # noqa: BLE001
            log.warning("vision check unavailable (%s) — falling back to metadata checks only", e)
            return True, "vision_unavailable"

    # ── main entry ──────────────────────────────────────────────────────────
    def resolve(self, scene_idx: int, req: PhotoData, orientation: str) -> Resolved | None:
        dkey = hashlib.sha1(json.dumps([sorted(req.entity_ids), req.search_terms, req.shot, orientation]).encode()).hexdigest()[:16]
        cached = self.cache.get_decision(dkey)
        if cached:
            r = self._from_decision(cached, scene_idx)
            if r:
                return r

        stages = [("wikidata", lambda: self._wikidata_candidates(req))]
        if self.s.get("media.commons.enabled", True):
            stages.append(("commons_search", lambda: [c for q in self._search_terms(req)
                           for c in commons.search(q, self.s.get("media.commons.search_limit", 12))]))
        if self.s.get("media.openverse.enabled", True):
            stages.append(("openverse", lambda: [c for q in self._search_terms(req)[:2]
                           for c in openverse.search(q, self.s.get("media.openverse.page_size", 15), self.openverse_token)]))

        for name, getter in stages:
            try:
                cands = getter()
            except Exception as e:  # noqa: BLE001
                log.warning("media stage %s failed: %s", name, e)
                continue
            accepted: list[tuple[float, Candidate]] = []
            seen: set[str] = set()
            for c in cands:
                if c.key in seen:
                    continue
                seen.add(c.key)
                why = self.evaluate(c, req)
                if why:
                    self.manifest.add_rejected(scene_idx, c, why)
                else:
                    accepted.append((self.score(c, req, orientation), c))
            for _, c in sorted(accepted, key=lambda t: -t[0])[:4]:
                try:
                    path, sha, w, h = self.cache.fetch(c)
                except Exception as e:  # noqa: BLE001
                    self.manifest.add_rejected(scene_idx, c, [f"download_failed:{type(e).__name__}"])
                    continue
                if self.s.flag("vision_check") and self.llm is not None:
                    ok, reason = self._vision_ok(path, req)
                    if not ok:
                        self.manifest.add_rejected(scene_idx, c, [f"vision:{reason}"])
                        continue
                return self._finish(scene_idx, c, path, sha, w, h, dkey)

        if self.s.flag("pexels_fallback") and self.s.secret("PEXELS_API_KEY") and req.shot == "generic" and not req.entity_ids:
            try:
                for c in pexels.search_background(" ".join(req.search_terms) or "city skyline night",
                                                  self.s.secret("PEXELS_API_KEY"), orientation):
                    path, sha, w, h = self.cache.fetch(c)
                    return self._finish(scene_idx, c, path, sha, w, h, dkey)
            except Exception as e:  # noqa: BLE001
                log.warning("pexels fallback failed: %s", e)
        log.info("scene %d: no acceptable image for %s/%s → graphic-only fallback", scene_idx, req.entity_ids, req.shot)
        return None

    def _finish(self, idx: int, c: Candidate, path: Path, sha: str, w: int, h: int, dkey: str) -> Resolved:
        lic = self.license_of(c)
        short, full = credit_texts(c, lic)
        self.manifest.add_used(idx, c, lic, sha, short, full)
        self.cache.put_decision(dkey, {"candidate": c.__dict__})
        self.cache.save()
        return Resolved(path, short, full, lic, c, sha, w, h)

    def _from_decision(self, d: dict, idx: int) -> Resolved | None:
        try:
            c = Candidate(**d["candidate"])
            lic = self.license_of(c)
            if not lic.ok:
                return None
            path, sha, w, h = self.cache.fetch(c)  # cached file or re-download
            short, full = credit_texts(c, lic)
            self.manifest.add_used(idx, c, lic, sha, short, full)
            return Resolved(path, short, full, lic, c, sha, w, h)
        except Exception:  # noqa: BLE001
            return None
