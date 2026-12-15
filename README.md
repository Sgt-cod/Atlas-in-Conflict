# World Brief (EN) — geopolitics & war explainer pipeline

Independent from Canal 55. Architecture reference only: `RSS → Gemini → script → TTS → MoviePy/FFmpeg → Telegram → YouTube`.

```
feeds (BBC ×4, Guardian, Al Jazeera EN, NPR, Sky, UN News) + official feeds
        │                         GDELT = radar only (ranking boost, never evidence)
        ▼
 cluster stories ─► dedupe vs state ─► pre-gate (≥2 independent orgs, or official)
        ▼
 Gemini #1: atomic claims + evidence ids ─► RULES ENGINE decides confirmed / reported / unverified
        │      (independent orgs, neutral vs party officials, hedged language, numeric grounding)
        ▼   no confirmed claim → story skipped
 Gemini #2: scene JSON (photo/number/chart/map/timeline/comparison/watch_next) ─► pydantic + editorial validation (repair loop)
        ▼
 media: registry entity → Wikidata → Commons → Openverse (licence/context checks, manifest, external cache)
        ▼
 TTS per scene (Fish → Edge) ─► Python scenes 9:16 / 16:9 ─► MoviePy/FFmpeg ─► QC
        ▼
 Telegram preview (+ optional ✅/❌ gate) ─► YouTube upload (private by default) ─► state branch
```

**Safe by default:** nothing uploads until you set `FF_PUBLISH_ENABLED=true`; first uploads are `private`.

## Commands
```bash
pip install -r requirements-dev.txt && pytest          # offline, no keys
python -m geonews demo --out out/demo                   # render every scene type, both formats
python -m geonews check-feeds                           # needs network
python -m geonews run --format short --dry-run          # needs GEMINI_API_KEY (+ network)
python -m geonews rollback --last 1                     # needs YOUTUBE_CREDENTIALS
```
Docs: [SECRETS](docs/SECRETS.md) · [OPERATIONS & rollback](docs/OPERATIONS.md) · [MEDIA LICENSES](docs/MEDIA_LICENSES.md)

## Editorial rules (enforced in code, see `geonews/verify.py`)
* The model *proposes* statuses; the engine *decides*, and the model can only downgrade.
* A belligerent's own statement confirms that it **said** something, not that the fact is true.
* Casualty figures need a neutral official source or ≥2 independent outlets relaying a neutral body (UN, ICRC, IAEA…).
* Same publisher group (e.g. all BBC feeds) = **one** source.
* Every number on screen/in narration must appear in the evidence. Map coordinates come from the registry, never from the LLM.
* Section order is fixed: confirmed → reported → unverified → what to watch. Non-confirmed scenes must attribute and carry an on-screen label.

## Know before you monetise
* Feed terms differ (e.g. the BBC states its RSS is for non-commercial use). The pipeline uses feeds as *signals* and rewrites in original words, but review each publisher's terms for a monetised channel.
* YouTube may require disclosure for realistic synthetic content; set `youtube.contains_synthetic_media` after reading the current policy. Descriptions already disclose AI assistance.
* Map boundaries are Natural Earth (public domain, illustrative) — contested borders are sensitive; the footer says so.
* Official feed URLs for US State/NATO are disabled until `check-feeds` confirms them.
