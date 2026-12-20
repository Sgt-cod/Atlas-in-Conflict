import pytest

from geonews.demo import sample_claims, sample_script
from geonews.entities import Registry
from geonews.models import Article
from geonews.schemas import RawClaim, ScriptOut
from geonews.verify import finalize_claims, has_confirmed_headline, validate_script
from datetime import datetime, timezone


def art(i, org, text, tier="outlet", authority="", src=None):
    return Article(id=i, title=text, summary="", link=f"https://x/{i}", feed_id=org, source=src or org.upper(), org=org, tier=tier,
                   authority=authority, published=datetime.now(timezone.utc))


def rc(cid, text, kind, status, ev):
    return RawClaim(id=cid, text=text, kind=kind, proposed_status=status, evidence=ev)


def test_two_independent_orgs_confirm_event():
    by = {"a1": art("a1", "bbc", "Forces enter the city of Kharkiv"), "a2": art("a2", "guardian", "Troops enter Kharkiv")}
    [c] = finalize_claims([rc("c1", "Forces entered the city of Kharkiv.", "event", "confirmed", ["a1", "a2"])], by)
    assert c.status == "confirmed"


def test_same_org_twice_is_not_independent():
    by = {"a1": art("a1", "bbc", "Forces enter Kharkiv"), "a2": art("a2", "bbc", "Troops enter Kharkiv")}
    [c] = finalize_claims([rc("c1", "Forces entered the city of Kharkiv.", "event", "confirmed", ["a1", "a2"])], by)
    assert c.status == "reported"


def test_party_statement_cannot_confirm_battlefield_fact_but_confirms_the_statement():
    by = {"a1": art("a1", "kremlin", "Ministry reports capture of village", "official", "party")}
    [ev] = finalize_claims([rc("c1", "Russian forces captured the village.", "event", "confirmed", ["a1"])], by)
    [st] = finalize_claims([rc("c1", "The ministry announced the capture of the village.", "official_action", "confirmed", ["a1"])], by)
    assert ev.status == "reported" and st.status == "confirmed"


def test_casualties_need_neutral_official():
    outl = {"a1": art("a1", "bbc", "50 killed in strike"), "a2": art("a2", "npr", "50 dead after strike")}
    [c] = finalize_claims([rc("c1", "50 people were killed in the strike.", "casualty", "confirmed", ["a1", "a2"])], outl)
    assert c.status == "reported"
    neutral = {**outl, "a3": art("a3", "un", "UN: 50 killed in strike", "official", "neutral")}
    [c2] = finalize_claims([rc("c1", "50 people were killed in the strike.", "casualty", "confirmed", ["a1", "a2", "a3"])], neutral)
    assert c2.status == "confirmed"


def test_model_can_only_downgrade_never_upgrade():
    by = {"a1": art("a1", "bbc", "Forces enter Kharkiv"), "a2": art("a2", "guardian", "Troops enter Kharkiv")}
    [c] = finalize_claims([rc("c1", "Forces entered Kharkiv.", "event", "unverified", ["a1", "a2"])], by)
    assert c.status == "unverified"
    by1 = {"a1": art("a1", "bbc", "Forces enter Kharkiv")}
    [c] = finalize_claims([rc("c1", "Forces entered Kharkiv.", "event", "confirmed", ["a1"])], by1)
    assert c.status == "reported"


def test_hedged_language_and_missing_evidence_and_forecast():
    by = {"a1": art("a1", "bbc", "Unconfirmed reports of a strike"), "a2": art("a2", "npr", "Alleged strike hits depot")}
    [c] = finalize_claims([rc("c1", "A strike hit the depot.", "event", "confirmed", ["a1", "a2"])], by)
    assert c.status == "unverified"
    [n] = finalize_claims([rc("c1", "A strike hit the depot.", "event", "confirmed", ["zz"])], by)
    assert n.status == "unverified" and "bad_evidence_ids" in n.flags
    by2 = {"a1": art("a1", "bbc", "Talks expected"), "a2": art("a2", "npr", "Talks expected")}
    [f] = finalize_claims([rc("c1", "Analysts expect talks to resume.", "forecast", "confirmed", ["a1", "a2"])], by2)
    assert f.status == "reported"


def test_ungrounded_number_forces_unverified_and_attribution_is_filled():
    by = {"a1": art("a1", "bbc", "Strike kills 12 in city", src="BBC News"), "a2": art("a2", "npr", "12 dead after strike")}
    [c] = finalize_claims([rc("c1", "A strike killed 120 people.", "event", "confirmed", ["a1", "a2"])], by)
    assert c.status == "unverified" and "ungrounded_numbers" in c.flags
    [r] = finalize_claims([rc("c1", "A strike hit the city.", "event", "reported", ["a1"])], by)
    assert r.attribution == "BBC News"


def test_headline_gate():
    by = {"a1": art("a1", "bbc", "Strike hits city")}
    cl = finalize_claims([rc("c1", "A strike hit the city.", "event", "confirmed", ["a1"])], by)
    assert not has_confirmed_headline(cl)


# ── script validation ───────────────────────────────────────────────────────
def _validate(script, claims):
    reg = Registry.load()
    by = {}
    for c in claims.values():
        c.evidence = []
    return validate_script(script, claims, by, reg, scenes_range=(6, 9), words_range=(10, 400), graphic_terms=["beheaded"])


def test_sample_script_numbers_are_flagged_without_evidence():
    errs = _validate(sample_script(), sample_claims())
    assert any("not in the evidence" in e or "not present in the evidence" in e for e in errs)


def test_section_and_order_rules():
    s = sample_script()
    cl = sample_claims()
    s.scenes[3].section = "confirmed"      # reported claim placed in confirmed section, after others
    errs = _validate(s, cl)
    assert any("have final status" in e for e in errs)
    s2 = sample_script()
    s2.scenes[0], s2.scenes[3] = s2.scenes[3], s2.scenes[0]
    assert any("scene 1 must be" in e for e in _validate(s2, cl))


def test_attribution_required_for_non_confirmed():
    s = sample_script()
    s.scenes[3].narration = "Forty targets were struck overnight in the city and nobody disputes it at all."
    errs = _validate(s, sample_claims())
    assert any("no attribution" in e for e in errs)
    s.scenes[5].narration = "A convoy was hit according to posts, which we mention without any caveat whatsoever."
    assert any("unverified/unconfirmed" in e or "plainly" in e for e in _validate(s, sample_claims()))


def test_last_scene_and_graphic_terms():
    s = sample_script()
    s.scenes[-1].type = "photo"
    s.scenes[-1].photo = __import__("geonews.schemas", fromlist=["PhotoData"]).PhotoData(search_terms=["x"])
    assert any("last scene must be" in e for e in _validate(s, sample_claims()))
    s = sample_script()
    s.scenes[0].narration = "The man was beheaded in the square according to the UN and other officials said."
    assert any("graphic term" in e for e in _validate(s, sample_claims()))


def test_scene_payload_must_match_type():
    with pytest.raises(Exception):
        ScriptOut.model_validate({"title": "A valid long enough title", "summary": "A valid long enough summary text.", "tags": [],
                                  "scenes": [{"type": "number", "section": "confirmed", "headline": "Head", "narration": "x" * 30}] * 3})


def test_two_outlets_relaying_neutral_body_confirm_but_party_attribution_does_not():
    un = {"a1": art("a1", "bbc", "The UN says 1,200 displaced"), "a2": art("a2", "npr", "Aid agencies say 1,200 have fled")}
    [c] = finalize_claims([rc("c1", "About 1,200 people were displaced.", "casualty", "confirmed", ["a1", "a2"])], un)
    assert c.status == "confirmed"
    party = {"a1": art("a1", "bbc", "Russia says it hit 40 targets"), "a2": art("a2", "npr", "Moscow says 40 targets destroyed")}
    [p] = finalize_claims([rc("c1", "40 targets were destroyed.", "event", "confirmed", ["a1", "a2"])], party)
    assert p.status == "reported"
    one = {"a1": art("a1", "bbc", "The UN says 1,200 displaced")}
    [o] = finalize_claims([rc("c1", "About 1,200 people were displaced.", "casualty", "confirmed", ["a1"])], one)
    assert o.status == "reported"


# ── developing stories (allow_developing) ───────────────────────────────────
def _dev_script(first_section="reported", first_text=None):
    from geonews.schemas import ScriptOut
    ph = {"entity_ids": [], "search_terms": ["city"], "shot": "generic"}
    txt = first_text or "This is a developing story, and details have not yet been independently confirmed. According to the BBC, forces entered the city."
    sc = lambda t, sec, narr, h: {"type": t, "section": sec, "headline": h, "narration": narr, "claim_ids": ["c1"], **({"photo": ph} if t == "photo" else {})}
    return ScriptOut.model_validate({"title": "Forces reported in the city", "summary": "Reports say forces entered the city.", "tags": [],
        "scenes": [sc("photo", first_section, txt, "Forces reported in city"),
                   sc("photo", "reported", "The BBC reports that residents describe heavy movement near the centre.", "Residents describe movement"),
                   {"type": "watch_next", "section": "outlook", "headline": "What to watch", "narration": "Watch for official statements, according to officials.",
                    "claim_ids": ["c1"], "watch_next": {"items": [{"what": "Official statement", "when": ""}, {"what": "Independent confirmation", "when": ""}]}}]})


def _dev_claims(status):
    from geonews.schemas import Claim
    return {"c1": Claim(id="c1", text="Forces entered the city.", kind="event", status=status, attribution="BBC", evidence=[], numbers=[], reason="", flags=[])}


def _v(script, claims):
    return validate_script(script, claims, {}, Registry.load(), scenes_range=(3, 3), words_range=(10, 400), graphic_terms=[])


def test_developing_story_can_lead_with_reported_section():
    assert _v(_dev_script(), _dev_claims("reported")) == []


def test_developing_story_must_say_so_in_scene_1():
    errs = _v(_dev_script(first_text="According to the BBC, forces entered the city."), _dev_claims("reported"))
    assert any("developing story" in e for e in errs)


def test_developing_story_may_not_use_confirmed_section():
    errs = _v(_dev_script(first_section="confirmed"), _dev_claims("reported"))
    assert any("scene 1 must be in the 'reported' section" in e for e in errs)


def test_normal_story_still_requires_confirmed_lead():
    errs = _v(_dev_script(first_section="reported"), _dev_claims("confirmed"))
    assert any("scene 1 must be in the 'confirmed' section" in e for e in errs)