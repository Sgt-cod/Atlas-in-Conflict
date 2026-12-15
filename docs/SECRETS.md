# Secrets for the new (English) repository

Extracted from the reference repo's `.github/workflows/*.yml` and Python code (`os.environ`). Only names that are
actually referenced are listed. **Never paste values in chat/issues** — register them in
*Settings → Secrets and variables → Actions*.

## A. Register these in the NEW repo

| Secret | Purpose | Required? | Canal 55 → EN | Where to get it |
|---|---|---|---|---|
| `GEMINI_API_KEY` | Claim extraction + scene JSON (+ optional image vision check) | **Required** | Reusable (same key; shares quota) | aistudio.google.com/apikey |
| `FISH_API_KEY` | Primary TTS (Fish Audio `/v1/tts`) | Optional — without it Edge TTS (no key) is used | Reusable | fish.audio → API keys |
| `FISH_VOICE_ID` | Fish voice (`reference_id`) | Optional, but required if `FISH_API_KEY` is set | Reusable **only if** that voice sounds good in English, else new | fish.audio → voice page → id |
| `YOUTUBE_CREDENTIALS` | OAuth JSON (`client_id`, `client_secret`, `refresh_token`) for upload + rollback | **Required to publish/rollback** (not for dry-runs) | **NEW — must be the English channel** | `python scripts/youtube_auth.py` (see below) |
| `TELEGRAM_BOT_TOKEN` | Review/approval bot | Recommended; **required** if `FF_TELEGRAM_APPROVAL=true` | **NEW bot** | @BotFather → /newbot |
| `TELEGRAM_CHAT_ID` | Chat that receives previews/approvals | Same as above | **NEW chat** | Message the new bot, open `https://api.telegram.org/bot<TOKEN>/getUpdates`, read `chat.id` |
| `CANAL_YOUTUBE_URL` | "Subscribe" link in descriptions | Optional | **NEW** (EN channel URL) | YouTube Studio → channel URL |
| `PEXELS_API_KEY` | Abstract backgrounds only; used only if `FF_PEXELS_FALLBACK=true` (off by default) | Optional | Reusable | pexels.com/api |
| `OPENVERSE_CLIENT_ID` / `OPENVERSE_CLIENT_SECRET` | Higher Openverse rate limits | Optional | New (only if you want them) | api.openverse.org → register |
| `WIKIMEDIA_CONTACT` | E-mail/URL put in the HTTP User-Agent (Wikimedia/Openverse etiquette) | Optional, recommended | New | your e-mail or repo URL |

`GITHUB_TOKEN` is provided automatically by Actions (used to push the small `state` branch) — do not create it.

### Repository **Variables** (not secrets; safe defaults if empty)
`PIPELINE_ENABLED` (kill switch, `false` stops all runs) · `FF_PUBLISH_ENABLED` (**default off**) · `FF_TELEGRAM_APPROVAL` ·
`FF_TELEGRAM_NOTIFY` · `FF_VISION_CHECK` · `FF_GDELT_RADAR` · `FF_OFFICIAL_SOURCES` · `FF_PEXELS_FALLBACK` · `FF_ALLOW_SHARE_ALIKE` ·
`YOUTUBE_PRIVACY` (`private`→`unlisted`→`public`) · `GEMINI_MODEL` · `FISH_MODEL` (the reference hard-codes `s2.1-pro-free`) ·
`SHORTS_PER_DAY` · `LONG_PER_DAY` · `LONG_STORIES` · `CHANNEL_NAME`.

### YouTube notes that bite
1. Create the OAuth client in a **separate Google Cloud project** if you can: upload quota is per project (`videos.insert` ≈ 1,600 units of the default
   10,000/day). Canal 55's ~8 uploads/day already use most of it; 4 more would exceed it.
2. API projects that have not passed YouTube's API compliance audit can have uploads **locked to private**. If you create a new project and your
   videos stay private after you set `YOUTUBE_PRIVACY=public`, request the audit — or reuse Canal 55's *client* (client_id/secret) with a *new refresh token
   for the English channel* (shares quota, keeps audit status). Your call.
3. Publish the OAuth consent screen to **In production**; in *Testing* the refresh token dies after 7 days.
4. During consent pick the **English channel's brand account**; the script prints the channel title so you can verify.

## B. Referenced by the reference repo but deliberately NOT carried over

| Name | Where it appears in the reference | Why not |
|---|---|---|
| `TELEGRAM_CANAL_ID` | workflows, `distribuidor.py` | Cross-posting to a public Telegram channel — out of scope |
| `TELEGRAM_LONG_BOT_TOKEN` (+ code aliases `TELEGRAM_LONG_CHAT_ID`, `TELEGRAM_TOKEN`, `TELEGRAM_USER_ID`) | `video-longo.yml`, `telegram_curator_longo.py` | Interactive curation bot; the new repo uses one bot with an approval gate |
| `BLOGGER_BLOG_ID`, `BLOGGER_CREDENTIALS` | workflows, `distribuidor.py` | Blogger publishing — out of scope |
| `TWITTER_API_KEY`, `TWITTER_API_SECRET`, `TWITTER_ACCESS_TOKEN`, `TWITTER_ACCESS_TOKEN_SECRET` | workflows, `distribuidor.py` | X publishing — out of scope |
| `INSTAGRAM_USERNAME`, `INSTAGRAM_PASSWORD` (+ code-only `INSTAGRAM_SESSION`) | workflows, `distribuidor.py` | Password-based Instagram automation is fragile/ToS-risky |
| `TIKTOK_CLIENT_KEY`, `TIKTOK_CLIENT_SECRET`, `TIKTOK_ACCESS_TOKEN`, `KOFI_URL`, `KIRVANO_URL` | code only (`tiktok_uploader.py`, `distribuidor.py`); not in workflows | Not wired in the reference workflows; PT/BR monetisation links |
