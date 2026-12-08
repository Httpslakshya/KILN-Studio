# Kiln Studio — Full Roadmap Implementation Log

**Date:** 2026-12-07  
**Verification:**
- `npm --prefix frontend run build` (Vite v5.4.21): built cleanly in `1.76s` (`dist/` updated).
- `pytest kiln-publisher/tests/test_kiln_publisher.py tests/test_creator_collection_and_writing.py tests/test_kiln_fallback_chains.py -v`: **25 passed, 0 failed in 50.10s**.
- Cloud publisher (`kiln-publisher`) pushed to `https://github.com/Httpslakshya/kiln-publisher.git` (`main`, commit `ca8d914`).

---

## 1. Voice Note to Post (Telegram -> Vault)
- **What was built:** Recording/sending a Telegram voice note or audio file automatically transcribes speech and returns a title, 5–7 carousel slides, a 30–45s reel script, and an Instagram caption grounded strictly in what was spoken and styled using your Voice Profile, while saving the output into the Vault (`content` asset tagged `voice-note`, `original`).
- **How it was implemented:**
  - `backend/services/telegram_idea_bot.py`: Added `voice` / `audio` handling inside `_handle_update()`, `_download_telegram_file()`, and `_process_voice_note()` using `backend/services/transcription.transcribe_file()` + `call_llm(..., role="writer", tier="strong")` + `creator_library.create_asset()`.

## 2. Raw Footage to Reel (Auto Silence & Filler Removal + Jump Cuts)
- **What was built:** Uploading your own raw talking-head video strips pauses/silences and spoken filler words (`um`, `uh`, `ah`, `er`, `hmm`), stitches crisp jump cuts, applies your saved favorite default preset, burns aligned captions inside the Instagram safe zone, and generates a transcript-grounded social caption.
- **How it was implemented:**
  - `backend/services/shorts.py`: Added `_detect_ffmpeg_silences()`, `_has_audio_stream()`, and `raw_footage_to_reel()` using Whisper timestamps + FFmpeg `trim`/`atrim`/`concat` + `render_clip_variant()`.
  - `backend/api/creator.py`: Added `POST /api/creator/shorts/raw-to-reel` + background worker `_raw_to_reel_job()`.
  - `frontend/dashboard.html` & `frontend/src/creator_tools.js`: Added **Raw footage -> Reel (trim silence/fillers)** button (`#creator-video-raw-reel`).

## 3. Series Templates
- **What was built:** Recurring format templates (e.g., *"AI news in 60 seconds"*) storing format kind (`reel` / `carousel` / `linkedin_post`), CTA variant, and 3–5 hashtags, integrated into Calendar Fill-My-Week and Batch Day generation.
- **How it was implemented:**
  - `backend/services/creator_store.py`: Added `series_templates` table + `list_series_templates()`, `save_series_template()`, `delete_series_template()`.
  - `backend/api/creator.py`: Added `GET /api/creator/series`, `POST /api/creator/series`, and `DELETE /api/creator/series/{template_id}`.
  - `frontend/dashboard.html` & `frontend/src/creator_tools.js`: Added Series Templates manager inside the Voice & Brand screen.

## 4. Batch Day & Swipe-Style Approval
- **What was built:** Generates a 5–7 day batch of posts (mixing reels/carousels using your Trends, Series Templates, Voice Profile, and Performance Learnings) with interactive Approve / Regenerate / Skip buttons both in the Calendar UI and one-by-one swipe cards in Telegram (`/batch`).
- **How it was implemented:**
  - `backend/services/telegram_idea_bot.py`: Added `generate_and_push_batch_to_telegram()`, `_send_batch_card()`, `/batch` command, and `batch_ok:` / `batch_regen:` / `batch_skip:` callback handlers.
  - `backend/api/creator.py`: Added `POST /api/creator/batch/generate` and `POST /api/creator/batch/{batch_id}/action`.
  - `frontend/dashboard.html` & `frontend/src/creator_tools.js`: Added **Batch week (5d)** button (`#creator-calendar-batch`) and interactive `#creator-batch-panel`.

## 5. Pipeline Speed, Model Tiering, Caching & Live Streaming
- **What was built:**
  - Parallel execution of live RSS research and creator voice/learnings warmup.
  - Bounded 10-minute TTL LLM cache (`_LLM_CACHE`) for repeat calls (`use_cache=True`).
  - Automatic fast vs. strong model tiering (`GROQ_FAST_MODEL=llama-3.1-8b-instant` / `GEMINI_FAST_MODEL=gemini-2.5-flash-lite` for fast research/verification/initial draft; `GROQ_MODEL` / `GEMINI_MODEL` for final polish).
  - Real-time Server-Sent Events (SSE) step streaming in the Create Studio pipeline.
- **How it was implemented:**
  - `backend/config/settings.py`: Added `GROQ_FAST_MODEL`, `GEMINI_FAST_MODEL`, `SQLITE_BACKUP_RETENTION`.
  - `backend/services/rag.py`: Added `_select_model()`, TTL caching, and `tier` / `phase` / `use_cache` parameters in `call_llm()`.
  - `backend/services/content_pipeline/orchestrator.py`: Added `ThreadPoolExecutor` parallel warmup + `on_step` event callback.
  - `backend/services/content_pipeline/agents/writer.py`: Fast model for iteration 0 when revisions > 0, strong model for final polish.
  - `backend/api/live_rag.py` & `frontend/src/dashboard.js`: Added `POST /api/live-rag/research-pipeline/stream` SSE endpoint and live frontend reader (with automatic fallback to `/research-pipeline`).

## 6. Performance Loop & Meta Permission Requirements
- **What was built:** Checks Meta Insights requirements, pulls Instagram metrics (`reach`, `views`, `likes`, `comments`, `shares`, `saved`, `total_interactions`), summarizes best posting hours, top formats, and winning hook patterns into SQLite, and feeds those learnings automatically into `WriterAgent`, `ContentRepurposer`, clip captions, and Batch generation.
- **Meta Permission Requirements Verified:**
  - Instagram Login: `instagram_business_manage_insights`
  - Facebook Login: `instagram_manage_insights` + `instagram_basic` + `pages_read_engagement`
  - Legacy `plays` and `impressions` were deprecated by Meta in favor of unified `views` (`backend/services/instagram.py` already queries `views`).
- **How it was implemented:**
  - `backend/services/instagram.py`: Added `analyze_performance_learnings()`.
  - `backend/services/creator_store.py`: Added `performance_learnings` table + `posted_at_hour` & `format_kind` columns on `published_posts`.
  - `backend/api/creator.py`: Updated `POST /api/creator/instagram/refresh-insights` to recompute learnings automatically and added `GET /api/creator/instagram/learnings`.
  - `backend/services/content_pipeline/agents/writer.py` & `repurposer.py`: Inject `creator_store.get_performance_learnings()` into prompts.
  - `frontend/dashboard.html` & `frontend/src/creator_tools.js`: Displayed `#instagram-learnings-box` under Settings.

## 7. Usage Dashboard, Persistent Job Queue, System Health & SQLite Backups
- **What was built:**
  - Tracks Groq remaining quota headers (`x-ratelimit-remaining-requests`, `x-ratelimit-remaining-tokens`), 24h call volume/success per provider, and average/max latency per phase.
  - Persistent SQLite job queue (`persistent_jobs`) surviving restarts with timeout detection and manual/API resume (`POST /api/creator/jobs/{job_id}/resume`).
  - System Health dashboard checking Ollama, FFmpeg/FFprobe, configured API keys, Tunnel (`PUBLIC_BASE_URL`), Cloud Publisher (`last_tick`), Vault disk usage, and SQLite snapshots.
  - Automatic online SQLite backups (`sqlite3.Connection.backup()`) on backend startup + every 12h + on-demand button, retaining the latest 7 snapshots in `data/backups/`.
- **How it was implemented:**
  - `backend/services/creator_store.py`: Added `llm_usage_events`, `persistent_jobs`, `record_llm_usage()`, `usage_summary()`, `create_persistent_job()`, `update_persistent_job()`, `mark_timed_out_jobs()`, `backup_sqlite_db()`, `list_sqlite_backups()`.
  - `backend/services/rag.py`: Used `client.chat.completions.with_raw_response.create(...)` on Groq to record remaining quota headers and duration into `record_llm_usage()`.
  - `backend/main.py` & `backend/services/scheduled_publisher.py`: Trigger startup backup + 12h maintenance backup + job timeout sweeps.
  - `backend/api/creator.py`: Added `GET /api/creator/usage-metrics`, `GET /api/creator/system-health`, `POST /api/creator/backups/run`, `POST /api/creator/jobs/{job_id}/resume`.
  - `frontend/dashboard.html` & `frontend/src/creator_tools.js`: Wired System Health, Backup DB Now, Usage & Quotas, and Job Resume controls into `#workspace-settings`.

## 8. Clips Upgrades & FFmpeg Deadlock Fix
- **What was built:**
  - Darker, stronger blurred 9:16 background (`boxblur=24:6,eq=brightness=-0.22:contrast=0.88:saturation=0.82`) so horizontal source text never bleeds through.
  - Safer Instagram Reels lower-third caption height: default bottom position moved from `76%` up to `67%` (range `16%–78%`) across backend, HTML sliders, JS editor, and Telegram defaults.
  - Score explanation (`score_reason`) returned and rendered on every clip candidate.
  - One-click **Auto-make best 3** (`POST /api/creator/shorts/auto-best-3`) using saved default preset.
  - **Save preset as default** (`GET/POST /api/creator/shorts/default-preset`) persisted in SQLite and synced across Web UI and Telegram bot.
  - **FFmpeg 7 Multi-Graph Deadlock Fix:** Solved a hang on Windows when `cinematic_letterbox` / `podcast_card` combined an infinite `color=` source with `-af loudnorm` by adding explicit `:d={clip_span + 0.5:.2f}:r=30` to `color=`, adding `-nostdin`, and moving audio filters (`loudnorm`/`afade`) inside the unified `-filter_complex` (`[0:a]...[finala]`) gated by `_has_audio_stream()`.

## 9. Captions Improvements
- **What was built:** Transcript-grounded clip captions (`_generate_clip_caption`), strict 3–5 relevant hashtag limit (`_enforce_hashtag_limit` & `generate_caption_with_hashtags`), selectable CTA variants (`comment`, `save`, `follow`, `dm`, `share`, `none`), and active injection of Voice Profile + Performance Learnings.
- **Files updated:** `backend/services/shorts.py`, `backend/services/instagram.py`, `backend/services/content_pipeline/repurposer.py`, `backend/api/creator.py`.

## 10. Vault, Calendar, Trends & Scheduler/Telegram Safety
- **Vault (`creator_library.py`, `creator.py`, `dashboard.html`, `creator_tools.js`):**
  - Pin (`pinned=1`) & Archive (`archived=1`) flags permanently protected from `cleanup_expired_assets()`.
  - Search query (`?q=`), `#tag` filter (`?tag=`), Archived filter (`?include_archived=`), storage used readout (`storage_stats()`), and duplicate warnings (`find_duplicate_assets()`).
- **Calendar & Trends (`creator.py`, `creator_tools.js`):**
  - Drag-and-drop calendar cards onto 7-day cells (`PATCH /api/creator/calendar/{id}` with `{slot_date}`).
  - **Fill my week** button (`POST /api/creator/calendar/fill-week`).
  - Trends display `freshness_label` (`m`/`h`/`d` ago) and `trend_reason`.
- **Scheduler & Telegram (`creator_library.py`, `telegram_idea_bot.py`, `kiln-publisher`):**
  - Pre-slot dry-run validation (`run_due_prechecks()`), permission gate, single-attempt no-double-post guard, and optional `require_confirm` + `POST /api/creator/collection/schedules/{id}/confirm`.
  - Bot #1 (`telegram_idea_bot.py`): `/status`, `/batch`, Voice Note to Post, persistent job timeouts, `[Step]` error labels, and two-step Confirm button (`tg_ig` -> `tg_ig_confirm`) before Instagram posting.
  - Bot #2 (`kiln-publisher` commit `ca8d914`): `/status` command, `confirm:<id>` callback, and `[Step]` prefixes (`[Signed URL]`, `[IG Create Container]`, `[IG Status]`, `[IG Publish]`).
