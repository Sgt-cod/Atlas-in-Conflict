"""Deterministic editorial rules.

Gemini *proposes* claim statuses; this module *decides* them from provenance
(independent organisations, official sources, hedged language, numeric grounding)
and then validates that the script respects those decisions.
"""
from __future__ import annotations

import re

from .entities import Registry
from .models import Article
from .numbers import extract_numbers, is_grounded, ungrounded_numbers_in
from .schemas import STATUS_RANK, Claim, RawClaim, ScriptOut, SECTION_ORDER
from .textutil import word_count

_STRONG = (r"unconfirmed|unverified|alleged(?:ly)?|purported(?:ly)?|rumou?r(?:ed|s)?|"
           r"could not be (?:independently )?verified|not (?:been )?independently verified")
STRONG_HEDGE = re.compile(rf"\b(?:{_STRONG})\b", re.I)
# Any language that signals "someone asserts this" rather than the outlet stating it in its own voice.
ASSERTION = re.compile(rf"\b(?:{_STRONG}|claims?|claimed|according to|says|said|reportedly)\b", re.I)

# Outlets that attribute a fact to a NEUTRAL body (UN agencies, ICRC, IAEA, aid agencies) are relaying that
# body's finding, not a belligerent's claim — two independent outlets doing so is enough to confirm.
NEUTRAL_ATTRIB = re.compile(
    r"\b(?:UN|U\.N\.|OCHA|WHO|UNICEF|UNHCR|WFP|ICRC|IAEA|MSF)\b|"
    r"\b(?i:United Nations|World Health Organi[sz]ation|World Food Programme|Red Cross|Red Crescent|aid agenc(?:y|ies)|"
    r"humanitarian (?:agenc(?:y|ies)|groups?|organi[sz]ations?|officials?)|UN humanitarians?|UN agenc(?:y|ies)|Doctors Without Borders)\b")

ATTRIB_CUE = re.compile(
    r"\b(according to|said|says|say|reported|reports?|reportedly|claims?|claimed|alleged|allegedly|"
    r"unconfirmed|unverified|officials?|has not been|could not be|cannot be|accused|announced|stated)\b", re.I)
DEVELOPING_CUE = re.compile(
    r"\b(developing|unconfirmed|not yet (?:been )?(?:independently )?(?:confirmed|verified)|"
    r"(?:has|have|had) not (?:yet )?been (?:independently )?(?:confirmed|verified)|"
    r"yet to be (?:independently )?(?:confirmed|verified)|cannot (?:yet )?be (?:independently )?(?:confirmed|verified))\b", re.I)
UNVERIFIED_CUE = re.compile(
    r"\b(unverified|unconfirmed|not (?:been )?(?:independently )?(?:confirmed|verified)|"
    r"cannot be (?:independently )?(?:confirmed|verified)|could not be (?:independently )?(?:confirmed|verified)|"
    r"claims?|claimed|alleged(?:ly)?|purported(?:ly)?)\b", re.I)
EMOJI = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF]")
MARKUP = re.compile(r"(\*\*|__|`|#{1,6}\s|https?://|www\.)")


def worse(a: str, b: str) -> str:
    return a if STATUS_RANK[a] >= STATUS_RANK[b] else b


def evidence_numbers(arts: list[Article]) -> set[float]:
    s: set[float] = set()
    for a in arts:
        s |= extract_numbers(a.text)
    return s


def finalize_claims(raw: list[RawClaim], by_id: dict[str, Article]) -> list[Claim]:
    out: list[Claim] = []
    seen: set[str] = set()
    for c in raw:
        if c.id in seen:
            continue
        seen.add(c.id)
        flags: list[str] = []
        ev = [by_id[i] for i in dict.fromkeys(c.evidence) if i in by_id]
        if len(ev) != len(set(c.evidence)):
            flags.append("bad_evidence_ids")
        if not ev:
            det, reason = "unverified", "no valid evidence ids"
        else:
            orgs = {a.org for a in ev}
            neutral = any(a.tier == "official" and a.authority == "neutral" for a in ev)
            party = any(a.tier == "official" and a.authority != "neutral" for a in ev)
            outlets = [a for a in ev if a.tier == "outlet"]
            own_voice = {a.org for a in outlets if not ASSERTION.search(a.text)}
            neutral_attr = {a.org for a in outlets if NEUTRAL_ATTRIB.search(a.text) and not STRONG_HEDGE.search(a.text)}
            own_voice |= neutral_attr
            if all(STRONG_HEDGE.search(a.text) for a in ev):
                det, reason = "unverified", "all evidence uses unconfirmed/alleged language"
            elif c.kind == "forecast":
                det, reason = "reported", "forecasts/analysis are never confirmed"
            elif c.kind == "official_action":
                ok = neutral or party or len(orgs) >= 2
                det, reason = ("confirmed", "official source or ≥2 independent orgs") if ok else ("reported", "single outlet")
            elif c.kind == "casualty":
                if neutral:
                    det, reason = "confirmed", "neutral official source"
                elif len(neutral_attr) >= 2:
                    det, reason = "confirmed", f"≥2 independent outlets relaying a neutral body ({', '.join(sorted(neutral_attr))})"
                else:
                    det, reason = "reported", "casualty figures need a neutral official source"
            else:  # event | attribution
                if neutral:
                    det, reason = "confirmed", "neutral official source"
                elif len(own_voice) >= 2:
                    det, reason = "confirmed", f"≥2 independent orgs in own voice ({', '.join(sorted(own_voice))})"
                else:
                    det, reason = "reported", "fewer than 2 independent own-voice sources" + (
                        " (belligerent/party statement only)" if party else "")
            nums = evidence_numbers(ev)
            bad = ungrounded_numbers_in(c.text + " " + " ".join(c.numbers), nums)
            if bad:
                det, reason = "unverified", f"numbers not found in evidence: {bad}"
                flags.append("ungrounded_numbers")
        final = worse(det, c.proposed_status)
        attribution = c.attribution
        if final != "confirmed" and not attribution and ev:
            attribution = ev[0].source
        out.append(Claim(id=c.id, text=c.text, kind=c.kind, status=final, attribution=attribution,
                         evidence=[a.id for a in ev], numbers=c.numbers,
                         reason=reason + (f" | model proposed {c.proposed_status}" if final != det else ""),
                         flags=flags))
    return out


def has_confirmed_headline(claims: list[Claim]) -> bool:
    return any(c.status == "confirmed" and c.kind != "forecast" for c in claims)


def validate_script(script: ScriptOut, claims: dict[str, Claim], by_id: dict[str, Article], registry: Registry,
                    *, scenes_range: tuple[int, int], words_range: tuple[int, int],
                    graphic_terms: list[str]) -> list[str]:
    errs: list[str] = []
    sc = script.scenes
    smin, smax = scenes_range
    if not smin <= len(sc) <= smax:
        errs.append(f"need {smin}-{smax} scenes, got {len(sc)}" + (f" — split the content into at least {smin} scenes" if len(sc) < smin else " — merge scenes"))
    words = sum(word_count(s.narration) for s in sc)
    if not words_range[0] <= words <= words_range[1]:
        errs.append(f"total narration must be {words_range[0]}-{words_range[1]} words, got {words}" + (
            f" — add about {words_range[0] - words + 10} words: give each claim 2-3 spoken sentences (what happened, who says so, why it matters) "
            f"using ONLY the claims, no new facts" if words < words_range[0] else " — shorten"))

    all_ev = [by_id[i] for c in claims.values() for i in c.evidence if i in by_id]
    all_nums = evidence_numbers(all_ev)
    claim_nums = {cid: evidence_numbers([by_id[i] for i in c.evidence if i in by_id]) for cid, c in claims.items()}

    developing = not has_confirmed_headline(list(claims.values()))
    lead = "confirmed"
    if developing:   # allow_developing: nothing is confirmed, so lead with the strongest status that exists
        lead = next((st for st in ("reported", "unverified") if any(c.status == st for c in claims.values())), "reported")
    if sc and sc[0].section != lead:
        errs.append(f"scene 1 must be in the '{lead}' section " + ("(lead with the best-confirmed fact)" if not developing else
                    "(this story has NO confirmed claims: do not use the 'confirmed' section at all)"))
    if developing and sc and not DEVELOPING_CUE.search(sc[0].narration):
        errs.append("scene 1: this is a developing story with no confirmed claims. Say so plainly in scene 1, e.g. "
                    "'This is a developing story, and details have not yet been independently confirmed.', then attribute each claim")
    if sc and sc[-1].type != "watch_next":
        errs.append("the last scene must be type 'watch_next'")
    if not developing and not any(s.section == "confirmed" for s in sc):
        errs.append("at least one scene must be in the 'confirmed' section")
    for i, s in enumerate(sc[:-1], 1):
        if s.type == "watch_next":
            errs.append(f"scene {i}: 'watch_next' is only allowed as the last scene")

    last_idx = 0
    for i, s in enumerate(sc, 1):
        p = f"scene {i}"
        idx = SECTION_ORDER.index(s.section)
        if idx < last_idx:
            errs.append(f"{p}: section '{s.section}' comes after a later section; order must be confirmed → reported → unverified → outlook")
        last_idx = max(last_idx, idx)

        for cid in s.claim_ids:
            if cid not in claims:
                errs.append(f"{p}: unknown claim id '{cid}'")
        known = [claims[c] for c in s.claim_ids if c in claims]
        if s.section != "outlook" and not known:
            errs.append(f"{p}: scenes in '{s.section}' must cite at least one claim")
        if s.section in STATUS_RANK:
            wrong = [c.id for c in known if c.status != s.section]
            if wrong:
                errs.append(f"{p}: section '{s.section}' but claims {wrong} have final status "
                            f"{[claims[w].status for w in wrong]} — move/split the scene")
        # narration must carry attribution for anything not confirmed
        nonconf = [c for c in known if c.status != "confirmed"]
        if nonconf and not ATTRIB_CUE.search(s.narration):
            errs.append(f"{p}: narration cites {[c.id for c in nonconf]} (not confirmed) but has no attribution ('according to…', 'X said…')")
        if any(c.status == "unverified" for c in known) and not UNVERIFIED_CUE.search(s.narration):
            errs.append(f"{p}: narration must say plainly that the claim is unverified/unconfirmed")
        low = (s.narration + " " + s.headline).lower()
        for g in graphic_terms:
            if g.lower() in low:
                errs.append(f"{p}: graphic term '{g}' is not allowed")
        if EMOJI.search(s.narration) or MARKUP.search(s.narration):
            errs.append(f"{p}: narration must be plain spoken text (no emoji, markdown or URLs)")
        for txt, where in ((s.narration, "narration"), (s.headline, "headline")):
            bad = ungrounded_numbers_in(txt, all_nums)
            if bad:
                errs.append(f"{p}: {where} contains numbers not present in the evidence: {bad}")

        d = s.data
        if s.type == "photo":
            for e in d.entity_ids:
                if e not in registry:
                    errs.append(f"{p}: unknown entity id '{e}' (use ids from the registry list)")
            if not d.entity_ids and not d.search_terms:
                errs.append(f"{p}: photo needs entity_ids or search_terms")
        elif s.type == "number":
            if d.claim_id not in claims:
                errs.append(f"{p}: number.claim_id '{d.claim_id}' unknown")
            elif not is_grounded(d.value, claim_nums.get(d.claim_id, set())):
                errs.append(f"{p}: number value '{d.value}' is not in the evidence of claim {d.claim_id}")
        elif s.type == "chart":
            if d.claim_id not in claims:
                errs.append(f"{p}: chart.claim_id '{d.claim_id}' unknown")
            for pt in d.points:
                if not is_grounded(pt.value, claim_nums.get(d.claim_id, set())):
                    errs.append(f"{p}: chart value {pt.value} ({pt.label}) is not in the evidence of claim {d.claim_id}")
        elif s.type == "map":
            for e in d.highlight_ids:
                ent = registry.get(e)
                if not ent or not ent.iso3:
                    errs.append(f"{p}: highlight id '{e}' must be a country with iso3")
            for e in d.marker_ids:
                ent = registry.get(e)
                if not ent or ent.lat is None:
                    errs.append(f"{p}: marker id '{e}' must be a place with coordinates")
        elif s.type == "timeline":
            for ev in d.events:
                if ev.claim_id not in claims:
                    errs.append(f"{p}: timeline claim '{ev.claim_id}' unknown")
                bad = ungrounded_numbers_in(ev.text, all_nums)
                if bad:
                    errs.append(f"{p}: timeline text has ungrounded numbers {bad}")
        elif s.type == "comparison":
            for r in d.rows:
                if r.claim_id not in claims:
                    errs.append(f"{p}: comparison claim '{r.claim_id}' unknown")
                for v in (r.left, r.right):
                    bad = ungrounded_numbers_in(v, claim_nums.get(r.claim_id, all_nums))
                    if bad:
                        errs.append(f"{p}: comparison value '{v}' not grounded in claim {r.claim_id}")
    return errs