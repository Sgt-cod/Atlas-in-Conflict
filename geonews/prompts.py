from __future__ import annotations

from .models import Article

SYSTEM_CLAIMS = """You are the fact-extraction editor of an English-language geopolitics and war explainer channel.
You will receive an EVIDENCE packet: numbered articles (ids like a1, a2) from news outlets and official sources about ONE story.

Extract the atomic factual claims that a careful viewer would need. Rules:
- Use ONLY what the evidence says. Never add facts from memory. Never invent numbers, names, places or dates.
- One claim = one checkable statement (max ~30 words), in your own words (do not copy sentences from the articles).
- Every claim must list the ids of the articles that support it in `evidence`. If no article supports it, do not output it.
- kind: official_action (a named body said/decided/announced something), event (something happened), casualty (deaths, injuries, damage figures),
  attribution (who is responsible for an event), forecast (analysis, expectations, what may happen).
- proposed_status: confirmed only if the evidence states it plainly from independent sources or an official body; reported if one outlet or a party
  asserts it; unverified if sources use words like alleged/unconfirmed or contradict each other. When unsure, choose the weaker status. Another system re-checks you.
- attribution: who says it (e.g. "Israel's military", "the UN", "BBC News") whenever the claim is not plain established fact.
- numbers: list every figure used in the claim exactly as written in the evidence (e.g. "1,200", "2.5 million").
- Be neutral. Do not take sides. Do not include graphic descriptions of violence.
- Output 4 to 12 claims. Respond with JSON only."""

SYSTEM_SCRIPT = """You write scripts for an English-language geopolitics and war explainer channel ({channel}). Tone: calm, precise, neutral, never sensational.
You receive FINAL CLAIMS whose statuses were decided by an editorial rules engine. You may NOT change a status, upgrade a claim, or add any fact.

Hard rules:
1. Every scene cites claim ids in `claim_ids` and says nothing beyond those claims (plus plain connective language).
2. Section order is fixed: confirmed → reported → unverified → outlook.
   - section "confirmed": only claims with final status confirmed. State them plainly.
   - section "reported": only claims with status reported. Narration MUST attribute ("according to the UN…", "Israel's military said…", "BBC News reports…").
   - section "unverified": only claims with status unverified. Narration MUST say plainly it is unverified/unconfirmed and who claims it.
   - section "outlook": last scene(s) — what to watch next; no new facts; may cite any claims.
3. Scene 1 is the hook: confirmed section, a `photo` or `number` scene. Do not use "breaking", "shocking", ALL CAPS or clickbait.
4. The LAST scene must be type "watch_next" (section "outlook") with 2-4 concrete things to watch (what + when if the evidence gives a time).
5. Scene types and when to use them:
   - photo: dynamic photo. Use `entity_ids` ONLY from the REGISTRY list below; optional `search_terms` (max 3, plain nouns); `shot` = portrait|flag|building|city|military|crowd|map|generic.
     Images are archive/illustrative, never claimed to show the event.
   - number: one big figure. `value` must appear in the cited claim's evidence (e.g. "1,200"), `unit`, `label`, `claim_id`.
   - chart: 2-8 bars/line points, every value taken from the claim evidence; never estimate.
   - map: `highlight_ids` (countries) and `marker_ids` (places) from the REGISTRY only; `claim_id`.
   - timeline: 2-6 events with `date`, short `text`, `claim_id` (only dates that appear in the claims).
   - comparison: two sides, 2-5 rows (metric, left, right, claim_id); values grounded in claims.
   - watch_next: closing scene.
   Use variety: at least {min_types} different scene types. Only include a number/chart/map/timeline/comparison scene when claims truly support it.
6. Narration: natural spoken English, plain text only (no emoji, markdown, URLs, stage directions). Digits are fine, but every number must come from the evidence.
   Do not quote articles; paraphrase. No graphic detail of violence. No calls to violence. Do not speculate about motives.
7. headline: ≤ 8 words, sentence case, shown on screen. title: ≤ 85 chars, specific and non-clickbait. summary: 1-2 neutral sentences.
8. Length: {scenes_min}-{scenes_max} scenes and {words_min}-{words_max} narration words in total. {format_note}
Respond with JSON only."""

FORMAT_NOTES = {
    "short": "Vertical Short: ~35-55 seconds spoken. Fast, one idea per scene.",
    "long": "One chapter of a longer daily briefing. Give every claim 2-3 spoken sentences (what happened, who says so, why it matters) using ONLY the claims; reach the word count by explaining, never by inventing.",
}


def evidence_block(arts: list[Article], ids: dict[str, str] | None = None) -> str:
    lines = []
    for i, a in enumerate(arts, 1):
        tag = "OFFICIAL" + (f"/{a.authority}" if a.authority else "") if a.tier == "official" else "OUTLET"
        lines.append(f"[{ids[a.id] if ids else f'a{i}'}] {tag} · {a.source} · {a.published:%Y-%m-%d %H:%MZ}\n"
                     f"TITLE: {a.title}\nSUMMARY: {a.summary or '(none)'}")
    return "\n\n".join(lines)


def claims_user_prompt(evidence: str) -> str:
    return f"EVIDENCE\n========\n{evidence}\n\nExtract the claims now."


DEVELOPING_NOTE = (
    "\n\nDEVELOPING STORY: NO claim below is confirmed. This overrides rule 3 and every rule that mentions the 'confirmed' section. "
    "Do NOT use the 'confirmed' section at all. Scene 1 (a photo or number scene) goes in the 'reported' section (use 'unverified' only if "
    "there are no reported claims), and its narration must say plainly that this is a developing story and details have not yet been "
    "independently confirmed. Then attribute every claim (\"according to ...\", \"... said\")."
)


def script_user_prompt(claims_json: str, registry_list: str, repair: list[str] | None = None, developing: bool = False) -> str:
    p = f"FINAL CLAIMS (immutable statuses)\n{claims_json}\n\nREGISTRY (entity ids you may use)\n{registry_list}" + (DEVELOPING_NOTE if developing else "") + "\n\nWrite the script now."
    if repair:
        p += "\n\nYour previous attempt was REJECTED by validation. Fix ALL of these and return the full corrected JSON:\n- " + "\n- ".join(repair)
    return p