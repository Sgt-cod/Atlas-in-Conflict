# Operations: rollout, flags, logs, rollback

## Safe rollout (do these in order)
1. **Tests** (`Tests` workflow, offline) green.
2. Register secrets (docs/SECRETS.md). Run **Health check** → fix feeds/QIDs it flags (`config/official_sources.yaml`, `config/entities.yaml`).
3. Run **Shorts** manually with `mode = dry-run`. Download the artifact (MP4 + manifest + logs). Nothing is uploaded, no quota is used.
4. Set variables `FF_PUBLISH_ENABLED=true`, `FF_TELEGRAM_APPROVAL=true`, `YOUTUBE_PRIVACY=private`. Every video now waits for ✅ in Telegram and lands **private** in Studio.
5. After ~1 week of clean output: `YOUTUBE_PRIVACY=unlisted`, then `public`; finally `FF_TELEGRAM_APPROVAL=false` (keep `FF_TELEGRAM_NOTIFY=true`).
6. Enable the long format last (`Daily long briefing` workflow).

## Controls
| Need | Do |
|---|---|
| Stop everything now | Variable `PIPELINE_ENABLED=false` (jobs are skipped) |
| Keep generating but stop uploading | `FF_PUBLISH_ENABLED=false` (runs become dry-runs) |
| Fewer/more videos | `SHORTS_PER_DAY`, `LONG_STORIES`, edit cron in the workflow |
| Turn a source off | `enabled: false` in `config/official_sources.yaml`, or remove the feed |
| Stricter media | `FF_ALLOW_SHARE_ALIKE=false`, `FF_VISION_CHECK=true` |

## Rollback
* **A bad video**: run the **Rollback** workflow (`video_id`, or `last=N`, action `private` or `delete`). Or locally: `python -m geonews rollback --last 1`.
  State is updated (`rolled_back`/`deleted`) so the story can be re-covered after you fix the cause.
* **A bad release**: `git revert <sha>` (or pin the workflow to a tag). State/cache live outside `main`, so reverting code never loses history.
* **Corrupt state**: delete the `state` branch; the next run recreates it (you lose only dedupe history — re-check Studio for duplicates).

## Where things are
* Logs: `logs/run-<id>.jsonl` (secrets are redacted) — uploaded as artifact `short-N` / `long-N`.
* Per-video `manifest_*.json`: every image used (licence, credit, sha256, page URL) **and every image rejected with the reason**.
* `state` branch (JSON only, pruned after 90 days): `published.json`, `runs/<date>/<run>.json`.
* Media cache: Actions cache `~/.cache/geonews/media` — never committed.
* GitHub disables scheduled workflows on repos with 60 days of no activity; the bot's state pushes normally keep it alive, but check after a pause.
