"""Orchestrator: feeds → clusters → verified script → media → TTS → render → review → (optional) upload."""
from __future__ import annotations

import html
import json
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from PIL import Image

from . import feeds as feeds_mod, gdelt, metadata, script as script_mod, video
from .cluster import TopicFilter, build_clusters, eligible, score_clusters
from .config import MissingSecret, Settings, load_yaml
from .entities import Registry
from .logging_setup import get_logger
from .media.cache import MediaCache
from .music import mix_music
from .media.manifest import Manifest
from .media.resolver import MediaResolver
from .models import Article, Cluster
from .schemas import PhotoData, Scene, WatchItem, WatchNextData
from .scenes import theme as T
from .scenes.base import SceneCtx
from .scenes.factory import build_scene
from .script import ScriptResult, StorySkipped
from .state import StateStore
from .textutil import truncate
from .tts import Narrator
from .video import TimedScene, assemble, chunk_subtitles, probe

log = get_logger("pipeline")


@dataclass
class Prepared:
    cluster: Cluster
    result: ScriptResult
    scenes: list[TimedScene]
    manifest: Manifest


@dataclass
class VideoOut:
    fmt: str
    path: Path
    title: str
    description: str
    tags: list[str]
    thumbnail: Path | None
    manifest_path: Path
    duration: float
    cluster_ids: list[str]
    claims_summary: dict
    signature: list[str]
    entities: list[str]
    narration: list[str] = field(default_factory=list)


@dataclass
class RunSummary:
    run_id: str
    fmt: str
    dry_run: bool
    started: str
    produced: list[dict] = field(default_factory=list)
    skipped: list[dict] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    feed_health: dict = field(default_factory=dict)
    radar_only: list[str] = field(default_factory=list)


class Pipeline:
    def __init__(self, settings: Settings, *, out_dir: str | Path = "out", run_id: str | None = None, llm=None,
                 registry: Registry | None = None, state: StateStore | None = None,
                 articles_fn: Callable[[], tuple[list[Article], dict]] | None = None,
                 radar_fn: Callable[[], list] | None = None, resolver_factory=None, narrator: Narrator | None = None,
                 notifier=None, uploader=None, dry_run: bool | None = None, now: datetime | None = None):
        self.s = settings
        self.run_id = run_id or time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()) + "-" + uuid.uuid4().hex[:4]
        self.out = Path(out_dir) / self.run_id
        self.out.mkdir(parents=True, exist_ok=True)
        self.reg = registry or Registry.load(settings.config_dir)
        self.state = state or StateStore(settings.get("state.dir", "state"))
        self.llm = llm
        self.articles_fn, self.radar_fn = articles_fn, radar_fn
        self.resolver_factory = resolver_factory
        self.narrator = narrator or Narrator(settings)
        self.notifier, self.uploader = notifier, uploader
        self.dry_run = (not settings.publish_enabled()) if dry_run is None else dry_run
        self.now = now
        self.cache = MediaCache(settings.get("media.cache_dir"), settings.get("media.max_download_mb", 12))
        self._used_sigs: list[set[str]] = []
        self.summary: RunSummary | None = None
        self.manifests: dict[str, dict] = {}

    # ── lazy collaborators ──────────────────────────────────────────────────
    def _llm(self):
        if self.llm is None:
            from .gemini import GeminiClient
            k = self.s.require("GEMINI_API_KEY")["GEMINI_API_KEY"]
            self.llm = GeminiClient(k, self.s.get("gemini.model"), self.s.get("gemini.temperature", 0.3),
                                    self.s.get("gemini.max_output_tokens", 8192), self.s.get("gemini.thinking_budget"),
                                    fallback_model=self.s.get("gemini.fallback_model"))
        return self.llm

    def _notifier(self):
        if self.notifier is None and (self.s.flag("telegram_notify") or self.s.flag("telegram_approval")):
            try:
                from .telegram import Telegram
                self.notifier = Telegram(self.s)
            except MissingSecret as e:
                if self.s.flag("telegram_approval"):
                    raise
                log.warning("Telegram disabled for this run: %s", e)
                self.notifier = False
        return self.notifier or None

    def _uploader(self):
        if self.uploader is None:
            from .youtube import YouTube
            self.uploader = YouTube(self.s)
        return self.uploader

    def _resolver(self, manifest: Manifest):
        if self.resolver_factory:
            return self.resolver_factory(manifest)
        return MediaResolver(self.s, self.reg, self.cache, manifest, self._llm() if self.s.flag("vision_check") else None)

    # ── selection ───────────────────────────────────────────────────────────
    def select_clusters(self) -> list[Cluster]:
        if self.articles_fn:
            arts, health = self.articles_fn()
        else:
            cfgs = feeds_mod.load_feed_configs(self.s)
            arts, health = feeds_mod.fetch_all(cfgs, self.reg, self.s.get("selection.max_age_hours", 30))
        if self.summary:
            self.summary.feed_health = health
        topics_cfg = load_yaml("topics.yaml", self.s.config_dir)
        topics = TopicFilter(topics_cfg)
        clusters = build_clusters(arts, self.s, topics)
        radar = []
        if self.s.flag("gdelt_radar"):
            radar = self.radar_fn() if self.radar_fn else gdelt.fetch_radar(
                topics_cfg["gdelt"]["queries"], self.reg, topics_cfg["gdelt"]["timespan"], topics_cfg["gdelt"]["max_records"])
        clusters = score_clusters(clusters, self.s, topics, radar, self.now)
        if self.summary and radar:
            self.summary.radar_only = gdelt.radar_only_topics(radar, [c.signature_tokens() for c in clusters])
        out = []
        hrs, thr = self.s.get("selection.dedupe_hours", 48), self.s.get("selection.dedupe_similarity", 0.5)
        for c in clusters:
            if not eligible(c, self.s):
                continue
            sig = c.signature_tokens()
            dup = self.state.is_duplicate(sig, hrs, thr)
            if dup:
                log.info("skip (already covered): %s ~ %s", truncate(c.headline, 60), dup.get("title"))
                continue
            out.append(c)
        log.info("%d candidate stories after verification pre-gate and dedupe", len(out))
        return out

    # ── story preparation (script → media → TTS) ────────────────────────────
    def prepare_story(self, cluster: Cluster, fmt: str, layout: T.Layout, manifest: Manifest) -> Prepared:
        res = script_mod.generate(cluster, self._llm(), self.s, self.reg, fmt)
        manifest.title = manifest.title or res.script.title
        resolver = self._resolver(manifest)
        orientation = "portrait" if layout.portrait else "landscape"
        pad = self.s.get("tts.pad_seconds", 0.35)
        subs_on = self.s.flag("burn_subtitles") and layout.portrait
        scenes: list[TimedScene] = []
        for i, sc in enumerate(res.script.scenes, 1):
            image = None
            if sc.type == "photo":
                image = resolver.resolve(i, sc.photo, orientation)
            path, dur, prov = self.narrator.say(sc.narration, self.out / f"{cluster.id}_{i:02d}")
            subs = [(a + pad / 2, b + pad / 2, t) for a, b, t in chunk_subtitles(sc.narration, dur)] if subs_on else []
            ctx = SceneCtx(sc, layout, dur + pad, self.s.get("channel.name"), res.claims, self.reg, i, len(res.script.scenes),
                           image=image, subtitles=subs, show_subtitles=subs_on)
            scenes.append(TimedScene(ctx, path, dur))
        return Prepared(cluster, res, scenes, manifest)

    # ── single video builders ───────────────────────────────────────────────
    def _qc(self, path: Path, fmt: str, f: dict) -> dict:
        info = probe(path)
        errs = []
        if (info["width"], info["height"]) != (f["width"], f["height"]):
            errs.append(f"wrong size {info['width']}x{info['height']}")
        lo, hi = (15, 175) if fmt == "short" else (120, 1500)
        if not lo <= info["duration"] <= hi:
            errs.append(f"duration {info['duration']:.0f}s outside {lo}-{hi}s")
        if info["size"] < 50_000:
            errs.append("file too small")
        if errs:
            raise RuntimeError("quality check failed: " + "; ".join(errs))
        return info

    def make_short(self, cluster: Cluster) -> VideoOut:
        f = self.s.fmt("short")
        layout = T.Layout(f["width"], f["height"])
        manifest = Manifest(self.run_id)
        prep = self.prepare_story(cluster, "short", layout, manifest)
        out = self.out / f"short_{cluster.id}.mp4"
        assemble(prep.scenes, out, f["fps"], self.s.get("tts.pad_seconds", 0.35))
        mix_music(out, self.s, self.out)
        info = self._qc(out, "short", f)
        return self._package(out, "short", [prep], info, None)

    def make_long(self, clusters: list[Cluster]) -> VideoOut:
        f = self.s.fmt("long")
        layout = T.Layout(f["width"], f["height"])
        manifest = Manifest(self.run_id)
        preps: list[Prepared] = []
        for cl in clusters:
            if len(preps) >= f["stories"]:
                break
            try:
                preps.append(self.prepare_story(cl, "long", layout, manifest))
                self._used_sigs.append(cl.signature_tokens())
            except StorySkipped as e:
                log.warning("long: story skipped: %s", e)
                self.summary and self.summary.skipped.append({"cluster": cl.id, "headline": cl.headline, "reason": str(e)})
        if len(preps) < 2:
            raise StorySkipped(f"long briefing needs ≥2 publishable stories, got {len(preps)}")
        ch = self.s.get("channel.name")
        pad = self.s.get("tts.pad_seconds", 0.35)
        titles = [p.result.script.title for p in preps]
        intro_txt = f"Welcome to {ch}. Here are today's top stories. " + " ".join(f"{i}. {truncate(t, 90)}." for i, t in enumerate(titles, 1))
        intro = Scene(type="watch_next", section="confirmed", headline="Today's briefing", narration=intro_txt,
                      watch_next=WatchNextData(items=[WatchItem(what=truncate(t, 95)) for t in titles[:4]]))
        watch = []
        for p in preps:
            last = p.result.script.scenes[-1].watch_next
            if last:
                watch.append(last.items[0])
        outro = Scene(type="watch_next", section="outlook", headline="What to watch next", narration=(
            "That is the briefing. Everything marked as confirmed was checked against official sources or multiple independent outlets, "
            "and anything we could not confirm was labelled. Subscribe for tomorrow's update."),
            watch_next=WatchNextData(items=(watch[:4] if len(watch) >= 2 else [WatchItem(what="Follow developments in today's stories")] * 2)))

        def timed(sc: Scene, label: str | None, name: str) -> TimedScene:
            path, dur, _ = self.narrator.say(sc.narration, self.out / name)
            ctx = SceneCtx(sc, layout, dur + pad, ch, {}, self.reg, 1, 1, label_override=label,
                           color_override=T.ACCENT if label else None, show_subtitles=False)
            return TimedScene(ctx, path, dur)

        seq: list[TimedScene] = [timed(intro, "TODAY'S BRIEFING", "intro")]
        story_starts = [0]
        for p in preps:
            seq += p.scenes
        seq.append(timed(outro, None, "outro"))
        out = self.out / f"long_{self.run_id}.mp4"
        assemble(seq, out, f["fps"], pad, crf=24)
        mix_music(out, self.s, self.out)
        info = self._qc(out, "long", f)
        # chapters from real scene durations
        t = seq[0].ctx.duration
        chapters = [("0:00", "Today's briefing")]
        idx = 1
        for p in preps:
            chapters.append((f"{int(t // 60)}:{int(t % 60):02d}", truncate(p.result.script.title, 60)))
            t += sum(ts.ctx.duration for ts in p.scenes)
        thumb = self._thumbnail(preps[0], layout) if self.s.flag("make_thumbnail") else None
        return self._package(out, "long", preps, info, thumb, chapters)

    def _thumbnail(self, prep: Prepared, layout: T.Layout) -> Path | None:
        try:
            img = next((ts.ctx.image for ts in prep.scenes if ts.ctx.image is not None), None)
            sc = Scene(type="photo", section="confirmed", headline=truncate(prep.result.script.title, 70),
                       narration="Thumbnail frame for the daily briefing.", photo=PhotoData())
            ctx = SceneCtx(sc, T.Layout(1280, 720), 4.0, self.s.get("channel.name"), {}, self.reg, 1, 1, image=img,
                           label_override="DAILY BRIEFING", color_override=T.ACCENT, show_subtitles=False)
            p = self.out / "thumbnail.jpg"
            Image.fromarray(build_scene(ctx).frame(0.8)).save(p, "JPEG", quality=90)
            return p
        except Exception as e:  # noqa: BLE001
            log.warning("thumbnail failed: %s", e)
            return None

    def _package(self, path: Path, fmt: str, preps: list[Prepared], info: dict, thumb: Path | None,
                 chapters: list[tuple[str, str]] | None = None) -> VideoOut:
        manifest = preps[0].manifest
        mpath = manifest.write(self.out / f"manifest_{fmt}_{preps[0].cluster.id}.json")
        claims: dict = {}
        evidence: dict = {}
        for p in preps:
            claims.update({f"{p.cluster.id}:{k}": v for k, v in p.result.claims.items()})
            evidence.update(p.result.evidence)
        top = preps[0].result.script
        title = top.title if fmt == "short" else f"Daily world briefing: {' | '.join(truncate(p.result.script.title, 40) for p in preps[:2])}"
        title = metadata.build_title(title, fmt, self.s.get("youtube.short_hashtags", ""))
        summ = " ".join(p.result.script.summary for p in preps) if fmt == "long" else top.summary
        desc_script = top.model_copy(update={"summary": summ})
        desc = metadata.build_description(self.s, desc_script, claims, evidence, manifest.credit_lines(), fmt, chapters)
        labels = [self.reg.get(e).label for p in preps for e in p.cluster.entities[:3] if self.reg.get(e)]
        tags = metadata.build_tags(top, list(dict.fromkeys(labels)))
        cs = {s: sum(1 for c in claims.values() if c.status == s) for s in ("confirmed", "reported", "unverified")}
        sig = sorted(set().union(*(p.cluster.signature_tokens() for p in preps)))
        return VideoOut(fmt, path, title, desc, tags, thumb, mpath, info["duration"], [p.cluster.id for p in preps], cs, sig,
                        [e for p in preps for e in p.cluster.entities[:4]],
                        [sc.narration for p in preps for sc in p.result.script.scenes])

    # ── delivery ────────────────────────────────────────────────────────────
    @staticmethod
    def _tg_note(tg, text: str) -> None:
        if tg:
            try:
                tg.send(text)
            except Exception:  # noqa: BLE001
                pass

    def _send_pt_review(self, tg, v: VideoOut) -> None:
        """Send the narration translated to pt-BR so the reviewer understands the story. Never blocks delivery."""
        if not (tg and self.s.flag("translate_review") and v.narration):
            return
        text = ""
        try:
            out = self._llm().generate_json(
                "You are a precise English to Brazilian Portuguese translator for news video scripts. Stay faithful to names, "
                "numbers and attribution words (according to, reportedly, said). Do not add or remove facts. Reply with JSON only.",
                json.dumps({"title": v.title, "lines": v.narration}, ensure_ascii=False)
                + '\nReturn {"title": "...", "lines": ["..."]} with EXACTLY the same number of lines, same order.')
            lines = [str(x) for x in out["lines"]]
            if len(lines) != len(v.narration):
                raise ValueError(f"translation returned {len(lines)} lines for {len(v.narration)}")
            body = "\n".join(f"{i}. {html.escape(t)}" for i, t in enumerate(lines, 1))
            text = f"🇧🇷 <b>Roteiro (pt-BR)</b>\n<b>{html.escape(str(out.get('title', v.title)))}</b>\n\n{body}"
        except Exception as e:  # noqa: BLE001
            log.warning("pt-BR translation unavailable: %s", e)
            text = "🇧🇷 (tradução indisponível agora; roteiro original em inglês)\n\n" + "\n".join(
                f"{i}. {html.escape(t)}" for i, t in enumerate(v.narration, 1))
        chunk = ""
        for line in text.split("\n"):
            if len(chunk) + len(line) + 1 > 3800:
                self._tg_note(tg, chunk)
                chunk = ""
            chunk += line + "\n"
        if chunk.strip():
            self._tg_note(tg, chunk)

    def deliver(self, v: VideoOut) -> dict:
        entry = {"format": v.fmt, "title": v.title, "cluster_ids": v.cluster_ids, "signature": v.signature,
                 "entities": v.entities, "claims": v.claims_summary, "manifest": v.manifest_path.name}
        review = (f"<b>{'DRY-RUN' if self.dry_run else 'READY'} · {v.fmt.upper()}</b>\n{html.escape(v.title)}\n"
                  f"claims: ✅{v.claims_summary['confirmed']} 🟡{v.claims_summary['reported']} 🔴{v.claims_summary['unverified']} · {v.duration:.0f}s\n"
                  f"privacy on upload: {self.s.get('youtube.privacy')}")
        tg = self._notifier()
        decision = "approve"
        auto_pub = False
        try:
            if tg and self.s.flag("telegram_approval") and not self.dry_run:
                if not tg.send_video(v.path, review):
                    tg.send(review + "\n(video >48MB, preview not attached)")
                self._send_pt_review(tg, v)
                wait_min = int(self.s.get("telegram.approval_timeout_min", 25))
                decision = tg.ask_approval(review + "\n\nPublish?", wait_min * 60)
                if decision == "timeout" and self.s.flag("auto_publish_on_timeout"):
                    self._tg_note(tg, f"⏱ No answer in {wait_min} min → publishing automatically ({self.s.get('youtube.privacy')}).")
                    decision = "approve"
                    auto_pub = True
            elif tg and self.s.flag("telegram_notify"):
                if not tg.send_video(v.path, review):
                    tg.send(review + "\n(video >48MB, preview not attached)")
                self._send_pt_review(tg, v)
        except Exception as e:  # noqa: BLE001
            log.warning("telegram step failed: %s", e)
            if self.s.flag("telegram_approval") and not self.dry_run:
                decision = "error"
                self._tg_note(tg, f"⚠️ Telegram approval step FAILED, so nothing was uploaded.\nReason: {html.escape(str(e))[:500]}")
        if self.dry_run:
            entry.update(status="dry_run")
        elif decision != "approve":
            entry.update(status="rejected", reason=decision)
            log.info("not uploading (%s)", decision)
            if decision == "timeout":
                self._tg_note(tg, "⚠️ Not uploaded: no click received in time.")
            elif decision == "reject":
                self._tg_note(tg, "❌ Rejected, nothing uploaded.")
        else:
            if tg and self.s.flag("telegram_approval") and not auto_pub:
                self._tg_note(tg, "👍 Click received. Uploading to YouTube…")
            try:
                up = self._uploader().upload(v.path, v.title, v.description, v.tags, self.s.get("youtube.privacy"), v.thumbnail)
            except Exception as e:  # noqa: BLE001
                self._tg_note(tg, f"❌ YouTube upload FAILED: {type(e).__name__}: {str(e)[:600]}")
                raise
            entry.update(status="uploaded", **up)
            if tg:
                try:
                    tg.send(f"✅ Uploaded ({up['privacy']}): {up['url']}")
                except Exception:  # noqa: BLE001
                    pass
        self.state.add(**entry)
        return entry

    # ── run ─────────────────────────────────────────────────────────────────
    def run(self, fmt: str, count: int | None = None) -> RunSummary:
        self.summary = RunSummary(self.run_id, fmt, self.dry_run, datetime.now(timezone.utc).isoformat(timespec="seconds"))
        f = self.s.fmt(fmt)
        if not f.get("enabled", True):
            log.info("format %s disabled by config — nothing to do", fmt)
            return self.summary
        if not self.dry_run:
            self.s.require("YOUTUBE_CREDENTIALS")  # fail before spending render time
        count = count if count is not None else (f["per_day"] if fmt == "short" else 1)
        if self.s.flag("rate_limit_guard") and not self.dry_run:
            left = f["per_day"] - self.state.count_today(fmt)
            if left <= 0:
                log.info("daily limit reached for %s (%d) — skipping", fmt, f["per_day"])
                self.summary.skipped.append({"reason": f"daily limit reached for {fmt}: {f['per_day'] - left}/{f['per_day']} already uploaded "
                                                       f"today (the day resets at 00:00 UTC). Manual runs count too."})
                return self.summary
            count = min(count, left)
        clusters = self.select_clusters()
        tried = 0
        if fmt == "long":
            try:
                v = self.make_long(clusters[: self.s.get("selection.max_candidates_tried", 6) + f["stories"]])
                self.manifests[v.manifest_path.name] = json.loads(v.manifest_path.read_text())
                self.summary.produced.append({**self.deliver(v), "duration": v.duration, "file": v.path.name})
            except StorySkipped as e:
                self.summary.skipped.append({"reason": str(e)})
            except Exception as e:  # noqa: BLE001
                log.exception("long video failed")
                self.summary.errors.append(f"{type(e).__name__}: {e}")
            return self._finish()
        for cl in clusters:
            if len(self.summary.produced) >= count or tried >= self.s.get("selection.max_candidates_tried", 6):
                break
            sig = cl.signature_tokens()
            if any(len(sig & u) / max(1, len(sig | u)) >= self.s.get("selection.dedupe_similarity", 0.5) for u in self._used_sigs):
                continue
            tried += 1
            try:
                v = self.make_short(cl)
                self._used_sigs.append(sig)
                self.manifests[v.manifest_path.name] = json.loads(v.manifest_path.read_text())
                self.summary.produced.append({**self.deliver(v), "duration": v.duration, "file": v.path.name})
            except StorySkipped as e:
                log.warning("story skipped: %s", e)
                self.summary.skipped.append({"cluster": cl.id, "headline": cl.headline, "reason": str(e)})
            except Exception as e:  # noqa: BLE001
                log.exception("short failed for cluster %s", cl.id)
                self.summary.errors.append(f"{cl.id}: {type(e).__name__}: {e}")
        return self._finish()

    def _finish(self) -> RunSummary:
        self.cache.save()
        s = self.summary
        (self.out / "summary.json").write_text(json.dumps(asdict(s), indent=1, ensure_ascii=False, default=str))
        self.state.write_run(self.run_id, asdict(s), self.manifests)
        self.state.prune(self.s.get("state.retention_days", 90))
        log.info("run %s done: produced=%d skipped=%d errors=%d", self.run_id, len(s.produced), len(s.skipped), len(s.errors))
        return s