# ─────────────────────────────────────────────────────────────────────────────
# World Brief (EN) — main settings. Any value can be overridden at runtime with
# an env var:  GN_<PATH__WITH__DOUBLE_UNDERSCORES>  e.g.  GN_FORMATS__SHORT__PER_DAY=2
# Feature flags can also be overridden with  FF_<FLAG_NAME>  (set them as GitHub
# *Variables*, not Secrets — see docs/OPERATIONS.md).
# ─────────────────────────────────────────────────────────────────────────────
channel:
  name: "World Brief"            # shown in the on-screen header
  url_env: CANAL_YOUTUBE_URL     # optional secret, used for the description CTA
  disclosure: >-
    Script drafted with AI from public reporting and checked against source
    rules; narration is synthetic. Images are credited below.

flags:
  # SAFE DEFAULTS: nothing is uploaded until you flip publish_enabled to true.
  publish_enabled: false        # master switch for any YouTube upload
  telegram_notify: true          # send review message (+ video if small enough)
  telegram_approval: false     # wait for ✅/❌ in Telegram before uploading
  gdelt_radar: true              # GDELT = trending radar only, never evidence
  official_sources: true         # fetch official feeds for confirmation
  vision_check: false            # Gemini looks at candidate images (extra cost)
  pexels_fallback: false         # abstract backgrounds only, never news context
  burn_subtitles: true
  allow_developing: false        # allow stories with 0 confirmed claims (labelled)
  allow_share_alike: true        # accept CC BY-SA images (see docs/MEDIA_LICENSES.md)
  make_thumbnail: true           # long format only
  rate_limit_guard: true

formats:
  short:
    enabled: true
    per_day: 3
    width: 1080
    height: 1920
    fps: 30
    scenes: {min: 6, max: 9}
    words: {min: 95, max: 150}
  long:
    enabled: true
    per_day: 1
    width: 1920
    height: 1080
    fps: 24
    stories: 4                   # stories per daily briefing
    scenes_per_story: {min: 6, max: 11}
    words_per_story: {min: 230, max: 380}

selection:
  max_age_hours: 30
  dedupe_hours: 48
  dedupe_similarity: 0.5
  cluster_threshold: 0.30
  cluster_window_hours: 48
  min_independent_orgs: 2        # outlets (BBC feeds count as ONE org)
  max_candidates_tried: 6
  weights: {org: 2.0, official: 3.0, keyword: 1.0, recency: 3.0, radar: 1.5}

gemini:
  model: gemini-3.5-flash
  temperature: 0.3
  max_output_tokens: 16384
  thinking_budget: null          # e.g. 0 to disable thinking on 2.5 models
  repair_attempts: 2

tts:
  provider: auto                 # auto = Fish → Edge fallback | fish | edge | silent
  edge_voice: en-US-AndrewNeural
  edge_rate: "+0%"
  fish_speed: 1.0
  pad_seconds: 0.35

media:
  cache_dir: "~/.cache/geonews/media"
  min_width: 1000
  max_download_mb: 12
  max_event_photo_age_years: 6   # for military/crowd/event shots
  reject_unknown_date_for_events: true
  openverse: {enabled: true, page_size: 15}
  commons: {enabled: true, search_limit: 12}
  context_blocklist:
    - cosplay
    - reenactment
    - re-enactment
    - airsoft
    - video game
    - screenshot
    - film still
    - movie
    - parody
    - caricature
    - satire
    - mannequin
    - toy
    - memorial
    - graffiti
    - corpse
    - dead body
    - mutilat
    - nsfw
    - nude

youtube:
  privacy: private               # private | unlisted | public  (start private!)
  category_id: "25"              # News & Politics
  made_for_kids: false
  contains_synthetic_media: null # true/false to send the field; null = omit
  default_language: en
  short_hashtags: "#Shorts #WorldNews #Geopolitics"

safety:
  graphic_terms: [beheaded, decapitat, mutilat, dismember, gore, corpses, "dead bodies", torture video, execution video]
  hedge_cues: [according to, said, says, say, reported, reports, reportedly, claims, claimed, alleged, allegedly, unconfirmed, unverified, officials said, "has not been", "could not be", "cannot be"]

state:
  dir: state
  retention_days: 90

logging:
  dir: logs
  level: INFO
