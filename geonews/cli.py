from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from .config import MissingSecret, Settings
from .logging_setup import setup_logging, get_logger


def _settings() -> Settings:
    return Settings.load()


def _tg_report(s: Settings, text: str) -> None:
    """Best-effort run report to Telegram so a silent/green run never leaves you guessing."""
    try:
        from .telegram import Telegram
        Telegram(s).send(text[:3500])
    except Exception as e:  # noqa: BLE001
        get_logger("cli").warning("telegram report not sent: %s", e)


def cmd_run(a) -> int:
    s = _settings()
    run_id = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    setup_logging(s.get("logging.dir", "logs"), run_id, s.get("logging.level", "INFO"))
    log = get_logger("cli")
    if not s.pipeline_enabled():
        log.warning("PIPELINE_ENABLED=false → kill switch active, exiting without doing anything")
        return 0
    dry = True if a.dry_run else (False if a.publish else None)
    if dry is False and not s.publish_enabled():
        log.error("--publish requested but flag publish_enabled is false (set FF_PUBLISH_ENABLED=true). Refusing.")
        return 2
    from .pipeline import Pipeline
    try:
        p = Pipeline(s, out_dir=a.out, run_id=run_id, dry_run=dry)
        summ = p.run(a.format, a.count)
    except MissingSecret as e:
        log.error("%s", e)
        _tg_report(s, f"❌ Run aborted: {e}")
        return 2
    except Exception as e:  # noqa: BLE001
        log.exception("run crashed")
        _tg_report(s, f"❌ Run crashed: {type(e).__name__}: {str(e)[:500]}")
        raise
    lines = [f"{'🧪 DRY-RUN' if summ.dry_run else '▶️ RUN'} {a.format}: produced={len(summ.produced)} skipped={len(summ.skipped)} errors={len(summ.errors)}"]
    lines += [f"• skipped: {x.get('reason', '')[:160]}" for x in summ.skipped[:4]]
    lines += [f"• error: {x[:200]}" for x in summ.errors[:3]]
    if not summ.produced and not summ.skipped and not summ.errors:
        lines.append("• nothing to do (daily limit reached, format disabled, or no eligible stories)")
    _tg_report(s, "\n".join(lines))
    print(json.dumps({"produced": len(summ.produced), "skipped": summ.skipped, "errors": summ.errors, "dry_run": summ.dry_run}, indent=1))
    return 1 if summ.errors and not summ.produced else 0


def cmd_check_feeds(a) -> int:
    s = _settings()
    setup_logging(s.get("logging.dir", "logs"), "check-feeds")
    from . import feeds
    from .entities import Registry
    cfgs = feeds.load_feed_configs(s)
    reg = Registry.load()
    bad = 0
    for c in cfgs:
        fid, items, err = feeds.fetch_one(c, reg, 24 * 7)
        print(f"{'OK ' if not err else 'ERR'} {fid:18} {len(items):3d} items (7d)  {err or ''}")
        bad += bool(err)
    return 1 if bad else 0


def cmd_validate_registry(a) -> int:
    s = _settings()
    setup_logging(s.get("logging.dir", "logs"), "validate-registry")
    from .entities import Registry
    from .media import wikidata
    reg = Registry.load()
    bad = 0
    for e in reg.by_id.values():
        if not e.wikidata:
            continue
        names = wikidata.names_of(wikidata.get_entity(e.wikidata))
        ok = any(reg.label_matches(e.id, n) for n in names)
        print(f"{'OK ' if ok else 'BAD'} {e.id:20} {e.wikidata:10} → {names[:2]}")
        bad += not ok
    return 1 if bad else 0


def cmd_rollback(a) -> int:
    s = _settings()
    setup_logging(s.get("logging.dir", "logs"), "rollback")
    log = get_logger("rollback")
    from .state import StateStore
    from .youtube import YouTube
    st = StateStore(s.get("state.dir", "state"))
    ids = [a.video_id] if a.video_id else [e["video_id"] for e in st.last_uploaded(a.last)]
    if not ids:
        log.info("nothing to roll back")
        return 0
    yt = YouTube(s)
    rc = 0
    for vid in ids:
        try:
            if a.action == "delete":
                yt.delete(vid)
                st.set_status(vid, "deleted")
            else:
                yt.set_privacy(vid, "private")
                st.set_status(vid, "rolled_back")
            print(f"{a.action}: {vid} OK")
        except Exception as e:  # noqa: BLE001
            log.error("rollback of %s failed: %s", vid, e)
            rc = 1
    return rc


def cmd_demo(a) -> int:
    setup_logging("logs", "demo")
    from .demo import render_contact_sheet
    from .scenes.theme import Layout
    out = Path(a.out)
    for L in (Layout(1080, 1920), Layout(1920, 1080)):
        print(render_contact_sheet(out, L))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser("geonews")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="generate (and optionally publish) videos")
    r.add_argument("--format", choices=["short", "long"], required=True)
    r.add_argument("--count", type=int)
    r.add_argument("--out", default="out")
    g = r.add_mutually_exclusive_group()
    g.add_argument("--dry-run", action="store_true", help="never upload, never mark as published")
    g.add_argument("--publish", action="store_true", help="upload (requires FF_PUBLISH_ENABLED=true)")
    r.set_defaults(fn=cmd_run)
    sub.add_parser("check-feeds").set_defaults(fn=cmd_check_feeds)
    sub.add_parser("validate-registry").set_defaults(fn=cmd_validate_registry)
    rb = sub.add_parser("rollback", help="make uploaded videos private (default) or delete them")
    g2 = rb.add_mutually_exclusive_group(required=True)
    g2.add_argument("--video-id")
    g2.add_argument("--last", type=int)
    rb.add_argument("--action", choices=["private", "delete"], default="private")
    rb.set_defaults(fn=cmd_rollback)
    d = sub.add_parser("demo", help="render sample scenes offline")
    d.add_argument("--out", default="out/demo")
    d.set_defaults(fn=cmd_demo)
    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())