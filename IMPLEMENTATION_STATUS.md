# Kiln Studio — Implementation Status

**Updated:** 7 December 2026  
**Project budget:** $0  
**Status:** Development implementation in place; live end-to-end operation is not yet confirmed.

## Summary

Kiln has grown from a long Creator Forge page into a multi-screen creator studio with a local-first approach. The project now contains routes and UI for Today, Create, Trends & Ideas, Competitors, Calendar, Voice, Video Clips, Library, Fact-Check, and Settings. The supporting code covers trend ingestion, provider routing, local video transcription, Telegram idea capture, calendar planning, and competitor feeds.

The main problems found were not just visual. Several workflows depended on a backend that was stopped, providers that were unavailable or misconfigured, and error handling that hid the actual cause. Fixes have been made in code, but the core flows still need live checks on the user's machine. At the last local process check, ports **5173** (frontend) and **8000** (backend) were not listening.

## What we set out to build

- A no-cost creator workspace, using SQLite and local processing where possible.
- A task-specific model fallback chain across Gemini, Groq, and Ollama.
- Region-aware trends from sources such as Google Trends, news feeds, YouTube, and optional APIs.
- A connected workflow from trend or saved idea to draft and calendar slot.
- Local transcription and short-clip rendering from long videos.
- Telegram link capture into the Idea Bank.
- Competitor feed collection and content-gap suggestions.
- A clearer screen structure based on the supplied design feedback.

Instructions inside the supplied plan and feature document informed the project direction; they were treated as project references, not as separate user requests.

## Work completed

### 1. Studio structure and connected flows

- Added a Today view with top trends, upcoming calendar slots, and ideas waiting to be decoded.
- Split the studio navigation into feature screens instead of keeping every tool on one long page.
- Added actions to use a topic in Create or add it to the calendar.
- Added workflow status and setup information to the UI.
- Added creator tool interactions for trends, competitors, ideas, calendar, voice, and clips.

Relevant files include `frontend/dashboard.html`, `frontend/src/dashboard.js`, and `frontend/src/creator_tools.js`.

### 2. Model routing and content generation

- Kept task-specific provider order settings for research, verification, writing, editing, repurposing, and general tasks.
- Migrated the Gemini call to the installed `google-genai` client; the earlier code expected the unavailable `google.generativeai` package.
- Reduced Groq output tokens to fit the 1,000-token-per-minute free-tier limit observed in the logs.
- Added an on-demand Ollama server start when the local fallback is called.
- Improved generation errors to identify provider failures.
- Replaced the Create screen's simulated “Supervisor consensus” progress messages with an elapsed timer and an honest note that agent events are not streamed.

The routing and local-service changes are in `backend/services/rag.py` and `backend/services/ollama_runtime.py`; the progress display is in `frontend/src/dashboard.js`.

### 3. Trends and RSS

- Added source aggregation and region parameters for trends, including YouTube's regional source path.
- Added support for public news/RSS sources and optional API-backed sources.
- Improved source-level status reporting so failures can be distinguished instead of shown as one generic fetch error.

The code cannot make rate-limited or unreachable sources available. Logs and screenshots showed DNS/network failures, GDELT HTTP 429 responses, Reddit without approved credentials, and NewsAPI without a configured key. Google News RSS and YouTube had returned results in a prior screenshot. RSS and trend refresh still need a live check after the backend is running.

### 4. Telegram Idea Bank and video transcription

- Added Telegram polling when the bot token and chat settings are configured.
- Added saving of public video/Reel links to the local Idea Bank and a Decode action.
- Added local Whisper transcription before idea analysis for supported public video links.
- Added a public Instagram fallback: after yt-dlp fails, Kiln can send the public Reel URL to the free InDown resolver, download the returned file within limits, and transcribe it locally. The fallback is controlled by `KILN_REEL_FALLBACK_ENABLED` and is on by default.
- Added a YouTube chain: yt-dlp first, pytubefix audio-only second, then public captions in the Telegram flow. Pytubefix uses the WEB client and its local Node-based PO-token generation; it uses no OAuth or account cookies.
- Added clearer fallback messages asking for notes or a transcript when a source remains unavailable.

Relevant files include `backend/services/telegram_idea_bot.py`, `backend/services/reel_transcript.py`, `backend/services/reel_download_fallback.py`, and `backend/api/creator.py`. The fallback uses public links only; it does not send account cookies or bot credentials to InDown. InDown is an independent service, so its availability and page format can change.

### 5. Long-video clips

- Uses local Faster-Whisper transcription and FFmpeg rendering.
- Added a compatibility wrapper for the PyAV 19 `metadata_errors` API change and constrained fresh installs to the compatible PyAV range.
- Added transcription progress based on transcript segments instead of leaving the job at 10% for the entire transcription phase.
- Added local heuristic clip selection when the model provider chain fails or returns unusable JSON.
- Added startup recovery so a clip job abandoned by a backend restart is marked interrupted instead of remaining in `processing` indefinitely.

The existing database had a clip job stuck at 10% and an earlier job that failed on the PyAV argument change. The active worker was no longer present when inspected. Restarting the backend should mark the stale job interrupted; upload the video again to retry. Relevant files include `backend/services/shorts.py`, `backend/services/creator_store.py`, and `backend/main.py`.

### 6. Competitor feeds

- Supports saving public YouTube channels and collecting their public RSS feed posts.
- Added detailed per-feed errors to the API and UI rather than silently swallowing collection failures.
- Fixed an empty channel resolver input edge case.

Resolving a channel name through YouTube Search requires the configured YouTube Data API key and available quota. A direct public channel URL or handle avoids some name-resolution ambiguity. Collection still depends on the backend having network access to YouTube RSS.

### 7. Zero-cost dependencies

- Creator data remains in local SQLite.
- Whisper, FFmpeg, and Ollama run locally.
- Gemini and Groq are optional free-tier providers; their quotas and availability vary.
- Added `pytubefix>=11.4.0` and `requests>=2.31.0` to both requirements files. Pytubefix 11.4.0 and its Node runtime dependency were installed in this workspace's `.venv`.
- No paid provider is enabled by default.

“$0” means no paid services are required by the default design. It does not mean that free APIs have unlimited quotas or that external sites will always be reachable.

## Problems found and how they were addressed

| Symptom | Cause found | Change made |
|---|---|---|
| Content generation failed or stalled | Gemini code used an unavailable SDK; Groq hit quota/connection errors; Ollama was not accepting connections | Updated Gemini SDK use, lowered Groq output size, added on-demand Ollama startup, improved errors |
| Create trace repeated “Supervisor consensus” | UI generated fake stage messages instead of receiving agent events | Replaced false stage updates with elapsed time and accurate status text |
| Clip job stayed at 10% | Whisper work had no intermediate progress updates; an old in-process job remained in SQLite after its worker stopped | Added progress callbacks and restart recovery |
| Clip job failed on `metadata_errors` | Installed Faster-Whisper/PyAV versions used incompatible `av.open` arguments | Added compatibility handling and constrained PyAV for new installs |
| Telegram returned raw yt-dlp anti-bot error | YouTube blocked anonymous extraction; Instagram could not resolve in the reported network error | Added pytubefix and public-caption fallback for YouTube, plus public-link InDown fallback for Instagram |
| Competitor collection gave little detail | Feed errors were hidden and channel resolution could fail silently | Return feed-specific errors and clarify channel-input errors |
| Many screens showed “Failed to fetch” | Both local frontend and backend ports were closed at the time of inspection | Requires starting the local servers; code changes cannot work in a stopped backend |

## Current feature status

“Implemented” below means a code path exists. It does **not** mean the feature has passed a live end-to-end run.

| Feature | Status | Remaining practical check |
|---|---|---|
| Today and studio navigation | Implemented | Open the running frontend and confirm screen navigation and data load |
| Content generation | Implemented with provider fallback | Run a real draft with the backend, configured keys, and/or Ollama running |
| Region-aware trends | Implemented with multiple sources | Refresh each source and inspect its status; network and free API quotas apply |
| Telegram capture and decode | Implemented | Restart backend, confirm bot polling, then save and decode a public link |
| Instagram Reel fallback | Implemented using InDown after yt-dlp | Try a public Reel; fallback requires outbound access to InDown and may break if its form changes |
| YouTube transcription | Implemented as captions, yt-dlp audio, then pytubefix audio | Try the previously failing public video; YouTube may still block it |
| Long-video clips | Implemented locally | Re-upload and run a video; confirm Whisper progress, clip selection, and FFmpeg output |
| Competitors and gaps | Implemented for public YouTube feeds | Save a channel URL/handle, collect posts, and refresh gaps |
| Voice profile | Implemented as local writing-pattern analysis | Submit 3–4 valid samples and review the result |
| Calendar planning | Implemented with local SQLite | Create slots and confirm that drafts/status updates persist |
| Library and Fact-Check | Existing routes/components remain available | Verify against the current local document store and source data |
| Instagram publishing | Explicitly confirmed calendar, carousel, and short-video posting paths | Configure Meta credentials and a public media URL/tunnel, then test a draft post |

## Verified by running

Checks completed in this implementation session on 7 December 2026:

- `\.venv\Scripts\python.exe -m compileall -q backend` — passed.
- `node --check frontend/src/dashboard.js` and `node --check frontend/src/creator_tools.js` — passed.
- `git diff --check` — passed; Git emitted only line-ending conversion notices.
- `\.venv\Scripts\python.exe -m pytest -vv -s tests/test_kiln_fallback_chains.py` — **6 passed**. Coverage includes transcript quality acceptance/rejection, isolated/cached trend sources, and YouTube caption/audio fallback order.
- GPU capability check in this workspace reported one CTranslate2 CUDA device, an NVIDIA GeForce RTX 3050 Laptop GPU with 6 GB memory, and FFmpeg's `h264_nvenc` encoder. This confirms detection only; it does not prove a clip encoded successfully on NVENC.
- `ffmpeg -version` — FFmpeg was detected in the earlier implementation check. Restart PowerShell after the installer changed PATH if a new terminal still cannot find it.
- Installed pytest 9.2.0 in this workspace's `.venv` to run the requested suite; it is a development tool, not a production service.

The repository-wide `pytest` run collected 20 tests but stalled in the existing `backend/test_api.py::TestAPI::test_auth_check_unauthenticated` integration test. I stopped that run after it made no progress. The stale `indexing_jobs` import was fixed with a backwards-compatible alias, and the requested focused suite then passed. The API test hang still needs diagnosis.

## NOT VERIFIED

- Live Gemini/Groq/Ollama generation and provider fallback; free-tier quotas and local model availability depend on the user's machine and keys.
- Groq/local Whisper transcription, GPU selection, long-video clip rendering, NVENC, FFmpeg output, and actual rendered layout.
- Telegram polling and idea capture/decode. Use one public link, confirm it appears in Idea Bank, then tap Decode; if caption/download fallback fails, send `/transcript` plus pasted text.
- Public YouTube captions, yt-dlp audio, and pytubefix against the previously failing video. No browser cookies are used. The installed yt-dlp was detected earlier, but Deno, `yt-dlp-ejs`, and `youtube-transcript-api` were not present then; install backend requirements and Deno if Settings reports them missing.
- Trend RSS/API availability, region results, source status chips, YouTube category 28, HN, Google News, and GDELT behavior under the user's live network/quota.
- Competitor channel collection and per-feed counts/errors, live status of the Supabase indexing job, and indexing cancellation against the remote service.
- Instagram account lookup, insights, media validation, container dry-run, public URL/tunnel health, and publishing. Calendar publishing requires approval plus an attached clip; the newer direct carousel/short actions require their own caption review and confirmation click.
- Direct Carousel Forge carousel posting and the per-short **Post to Instagram** action are implemented with editable autogenerated captions/hashtags and a confirmation click, but neither path has been exercised against Meta. Carousels require 2–10 JPEG slides.
- The full repository pytest suite; its legacy API integration test stalled as described above.
- Actual local Whisper CUDA inference and FFmpeg NVENC clip encoding; the UI now reports which renderer was used, but a new clip job must confirm it.
- The caption-preview endpoint over the running backend. Its route is registered in source/OpenAPI, but no backend process was listening on port 8000 during this check. A backend that was left running before this route was added will return 404 until restarted.

## Manual checks and restart commands

1. Open PowerShell at the project root and start the backend without reload so long-running in-process jobs are not killed:

   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
   ```

2. In a second terminal, start the frontend:

   ```powershell
   Set-Location frontend
   npm run dev -- --host 127.0.0.1
   ```

3. Test one workflow at a time: generate one draft; refresh trends and inspect source chips; save and decode one public Telegram link; render clips from a short local video. New clip jobs prefer local CUDA transcription (`local,groq`) and try NVENC rendering, then fall back to CPU if either GPU path fails; the resulting clip card shows the selected video encoder. Collect a public YouTube competitor feed; test voice and calendar persistence.
4. For Instagram, configure a public HTTPS `PUBLIC_BASE_URL` and run the Settings account check. Then test a Carousel Forge post with 2–10 slides and a rendered short. Each flow shows an editable caption/hashtags and asks for confirmation. A no-cost Cloudflare Quick Tunnel can be started with `cloudflared tunnel --url http://127.0.0.1:8000`; set `PUBLIC_BASE_URL` to the printed HTTPS hostname. The URL changes when a quick tunnel restarts.
5. If something fails, share the exact UI error and a sanitized log excerpt. Never include token values or private URLs.

## Environment variables added or used by these tasks

The defaults are in `.env.example`; do not copy live secret values into reports.

- Transcription: `TRANSCRIBE_ORDER`, `TRANSCRIBE_MODEL`, `TRANSCRIBE_LOCAL_MODEL`, `TRANSCRIBE_DEVICE`, `TRANSCRIBE_COMPUTE_TYPE`, `TRANSCRIBE_MIN_WORDS`, `TRANSCRIBE_MIN_AVG_LOGPROB`.
- Jobs and video links: `KILN_AUTO_RELOAD`, `INDEX_JOB_STALE_SECONDS`, `KILN_REEL_FALLBACK_ENABLED`.
- Instagram: `IG_TOKEN` (existing `IG_ACCESS_TOKEN` remains a compatibility fallback), `IG_USER_ID`, `GRAPH_VERSION`, `IG_API_BASE_URL`, `PUBLIC_BASE_URL`, and configurable `IG_REEL_*` validation limits.
- Region/source settings: `TRENDS_GEO`, `YOUTUBE_REGION`, `YOUTUBE_API_KEY`; Reddit and NewsAPI remain optional and are skipped unless credentials exist.

These changes keep the default workflow local-first and do not require a paid service. Free cloud API quotas, public-site availability, and tunnel URLs are outside Kiln's control.
