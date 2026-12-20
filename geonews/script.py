"""Two-stage script generation: (1) extract claims → rules engine; (2) write scenes → validate/repair."""
from __future__ import annotations

import json
from dataclasses import dataclass, field

from pydantic import ValidationError

from . import prompts, schemas, verify
from .config import Settings
from .entities import Registry
from .gemini import LLM, GeminiError, GeminiFatal
from .logging_setup import get_logger
from .models import Article, Cluster
from .schemas import Claim, ClaimSet, ScriptOut

log = get_logger("script")


class StorySkipped(Exception):
    """The story cannot be published safely (not enough confirmation, or the model kept failing validation)."""


@dataclass
class ScriptResult:
    script: ScriptOut
    claims: dict[str, Claim]
    evidence: dict[str, Article]          # id → article actually used
    cluster_id: str
    notes: list[str] = field(default_factory=list)


def select_evidence(cluster: Cluster, max_items: int = 14) -> list[Article]:
    arts = sorted(cluster.articles, key=lambda a: (a.tier != "official", a.published))
    seen_titles, out = set(), []
    for a in arts:
        k = (a.org, a.title.lower())
        if k in seen_titles:
            continue
        seen_titles.add(k)
        out.append(a)
    # keep org diversity: round-robin by org
    by_org: dict[str, list[Article]] = {}
    for a in out:
        by_org.setdefault(a.org, []).append(a)
    picked: list[Article] = []
    while len(picked) < max_items and any(by_org.values()):
        for org in list(by_org):
            if by_org[org] and len(picked) < max_items:
                picked.append(by_org[org].pop(0))
    return picked


def extract_claims(cluster: Cluster, llm: LLM, settings: Settings) -> tuple[list[Claim], dict[str, Article]]:
    arts = select_evidence(cluster)
    ids = {a.id: f"a{i}" for i, a in enumerate(arts, 1)}
    by_short = {f"a{i}": a for i, a in enumerate(arts, 1)}
    user = prompts.claims_user_prompt(prompts.evidence_block(arts, ids))
    errs: list[str] = []
    for attempt in range(settings.get("gemini.repair_attempts", 2) + 1):
        prompt = user + ("\n\nPrevious output was invalid:\n- " + "\n- ".join(errs) if errs else "")
        try:
            raw = llm.generate_json(prompts.SYSTEM_CLAIMS, prompt, schemas.claims_response_schema())
            cs = ClaimSet.model_validate(raw)
        except ValidationError as e:
            errs = schemas.pydantic_errors(e)
            log.warning("claims invalid (attempt %d): %s", attempt + 1, errs[:3])
            continue
        except GeminiFatal:
            raise
        except GeminiError as e:
            raise StorySkipped(f"Gemini failed during claim extraction: {e}") from e
        claims = verify.finalize_claims(cs.claims, by_short)
        # re-key evidence ids to the real Article ids is unnecessary: Claim.evidence holds Article.id
        return claims, {a.id: a for a in arts}
    raise StorySkipped(f"claim extraction invalid after retries: {errs[:3]}")


def write_script(claims: list[Claim], evidence: dict[str, Article], cluster: Cluster, llm: LLM,
                 settings: Settings, registry: Registry, fmt_name: str) -> ScriptResult:
    fmt = settings.fmt(fmt_name)
    if fmt_name == "short":
        scenes_rng = (fmt["scenes"]["min"], fmt["scenes"]["max"])
        words_rng = (fmt["words"]["min"], fmt["words"]["max"])
    else:
        scenes_rng = (fmt["scenes_per_story"]["min"], fmt["scenes_per_story"]["max"])
        words_rng = (fmt["words_per_story"]["min"], fmt["words_per_story"]["max"])
    system = prompts.SYSTEM_SCRIPT.format(
        channel=settings.get("channel.name"), scenes_min=scenes_rng[0], scenes_max=scenes_rng[1],
        words_min=words_rng[0], words_max=words_rng[1], format_note=prompts.FORMAT_NOTES[fmt_name],
        min_types=3 if fmt_name == "short" else 4)
    by_id = {c.id: c for c in claims}
    claims_json = json.dumps([{"id": c.id, "status": c.status, "kind": c.kind, "text": c.text,
                               "attribution": c.attribution} for c in claims], ensure_ascii=False, indent=1)
    reg_ids = [e for e in cluster.entities if e in registry][:14]
    # always offer the full registry for countries/places (maps) but list story entities first
    registry_list = registry.prompt_list(reg_ids + [i for i in registry.ids() if i not in reg_ids])
    graphic = settings.get("safety.graphic_terms", [])
    developing = not verify.has_confirmed_headline(claims)
    errs: list[str] = []
    last_script: ScriptOut | None = None
    for attempt in range(settings.get("gemini.repair_attempts", 2) + 1):
        try:
            raw = llm.generate_json(system, prompts.script_user_prompt(claims_json, registry_list, errs or None, developing=developing),
                                    schemas.script_response_schema())
            script = schemas.normalize_script(ScriptOut.model_validate(schemas.clip_to_limits(schemas.degrade_incomplete_scenes(raw), ScriptOut)))
        except ValidationError as e:
            errs = schemas.pydantic_errors(e)
            log.warning("script schema invalid (attempt %d): %s", attempt + 1, errs[:3])
            continue
        except GeminiFatal:
            raise
        except GeminiError as e:
            raise StorySkipped(f"Gemini failed during scripting: {e}") from e
        errs = verify.validate_script(script, by_id, evidence, registry, scenes_range=scenes_rng,
                                      words_range=words_rng, graphic_terms=graphic)
        if not errs:
            return ScriptResult(script, by_id, evidence, cluster.id,
                                notes=[f"script ok after {attempt + 1} attempt(s)"])
        log.warning("script rules failed (attempt %d): %s", attempt + 1, errs[:4])
        last_script = script
    raise StorySkipped(f"script failed validation after retries: {errs[:4]}")


def generate(cluster: Cluster, llm: LLM, settings: Settings, registry: Registry, fmt_name: str) -> ScriptResult:
    claims, evidence = extract_claims(cluster, llm, settings)
    summary = {s: sum(1 for c in claims if c.status == s) for s in ("confirmed", "reported", "unverified")}
    log.info("claims final: %s", summary)
    if not verify.has_confirmed_headline(claims) and not settings.flag("allow_developing"):
        raise StorySkipped(f"no confirmed claim (confirmed/reported/unverified = {summary}); not publishable")
    return write_script(claims, evidence, cluster, llm, settings, registry, fmt_name)