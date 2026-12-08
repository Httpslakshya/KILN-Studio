# 🔥 KILN Studio

<div align="center">
  <img src="frontend/public/static/kiln-logo.png" alt="KILN Studio Logo" width="260" />
  <h3>Local-First AI Creator Studio, Video-to-Reels Forge, Faceless Explainer Studio &amp; Cited Intelligence Platform</h3>
  <p><strong>Turn long videos, spoken scripts, live news streams, and PDFs into verified writing, 27-template 1080px carousels, 2D animated explainers, and captioned vertical Reels with $0 local-first defaults.</strong></p>

  <p>
    <a href="https://kiln-studioai.vercel.app" target="_blank"><img src="https://img.shields.io/badge/Live%20App-kiln--studioai.vercel.app-FF5B22?style=for-the-badge&logo=vercel&logoColor=white" alt="Live App" /></a>
    <a href="https://pypi.org/project/agentprahari/" target="_blank"><img src="https://img.shields.io/badge/Security-AgentPrahari-7B61FF?style=for-the-badge&logo=pypi&logoColor=white" alt="AgentPrahari" /></a>
    <img src="https://img.shields.io/badge/Backend-FastAPI%20%7C%20SQLite-009688?style=for-the-badge&logo=fastapi&logoColor=white" alt="FastAPI" />
    <img src="https://img.shields.io/badge/Frontend-Vite%20%7C%20Tailwind-000000?style=for-the-badge&logo=vite&logoColor=white" alt="Vite" />
    <img src="https://img.shields.io/badge/Video-FFmpeg%20%2B%20Whisper-2563EB?style=for-the-badge" alt="FFmpeg + Whisper" />
    <img src="https://img.shields.io/badge/VectorDB-Qdrant-DC2626?style=for-the-badge&logo=qdrant&logoColor=white" alt="Qdrant" />
  </p>

  <p>
    <a href="https://kiln-studioai.vercel.app" target="_blank"><strong>Web App</strong></a> &nbsp;|&nbsp;
    <a href="https://docmind-8qsv.onrender.com" target="_blank"><strong>API</strong></a> &nbsp;|&nbsp;
    <a href="https://docmind-8qsv.onrender.com/docs" target="_blank"><strong>Swagger Docs (/docs)</strong></a>
  </p>
</div>

---

## Table of Contents

- [Overview](#overview)
- [What's New](#whats-new)
- [Core Modules](#core-modules)
  - [1. Faceless Script → 9:16 Reel Visuals & 2D Cartoon Engines](#1-faceless-script--916-reel-visuals--2d-cartoon-engines)
  - [2. Voiceover Studio, Ready-Short Upload & Viral Hook Doctor](#2-voiceover-studio-ready-short-upload--viral-hook-doctor)
  - [3. Carousel Forge (27 Templates) & Weekly Series Auto-Generator](#3-carousel-forge-27-templates--weekly-series-auto-generator)
  - [4. Two-Step AI Video-to-Reels Studio](#4-two-step-ai-video-to-reels-studio)
  - [5. Autonomous 4-Agent Creator Forge & Repurposer](#5-autonomous-4-agent-creator-forge--repurposer)
  - [6. Profile, 7-Day Collection Vault & Autopost Scheduler](#6-profile-7-day-collection-vault--autopost-scheduler)
  - [7. Cited PDF Knowledge Base, Live News Radar & Telegram Bot](#7-cited-pdf-knowledge-base-live-news-radar--telegram-bot)
  - [8. Security & MCP Server](#8-security--mcp-server)
- [Architecture & Project Structure](#architecture--project-structure)
- [Local Setup & Running](#local-setup--running)
- [Environment Configuration](#environment-configuration)
- [Testing & Verification](#testing--verification)
- [API Reference](#api-reference)
- [Author](#author)

---

## Overview

**KILN Studio** unifies research, writing, voice synthesis, 2D cartoon animation, short-form video production, carousel design, and Instagram scheduling in one local-first workspace:

- **Zero-cost local-first defaults**: Creator ideas, voice profiles, TTS caches, trend signals, weekly series configs, short clips, 7-day vault items, and scheduled posts live locally in SQLite (`data/kiln_creator.db`) and `data/kiln_media/`.
- **Smart free-tier routing + local fallback**: Research, verification, drafting, and critique chain across Gemini, Groq, and local Ollama (`qwen3.5:4b`), while audio transcription prioritizes Groq `whisper-large-v3` with automatic local `faster-whisper` fallback.
- **Explicit publishing control**: Saving to the 7-day Collection Vault or Content Calendar never auto-publishes; Instagram direct publishing and scheduled autoposts always require user confirmation.

---

## What's New

- **Faceless Script → 9:16 Reel Engine (`POST /api/creator/shorts/faceless-reel`)**: Turn any script from Create (`4. Reel Script`), Voice & Series, Video Clips, Library PDFs, or Fact-Check into a finished `1080×1920` captioned Reel narrated by **Bernard** (or any VoiceFinder catalog voice).
- **1-Click Research → 60s Audio Reel (`POST /api/creator/shorts/from-research`)**: Convert a Library PDF summary or Live Fact-Check synthesis directly into a 45–60s narrated 9:16 Reel.
- **Flat Vector & Stick Figure 2D Animation Skills (`animation_reels.py`)**: Two Canvas 2D animated explainer backdrop modes (`flat_vector` & `stick_figure`) rendered frame-by-frame via headless Chrome CDP + FFmpeg (`1080×1920`) and synced to VoiceFinder narration.
- **TTS Audio Caching (`tts_cache.py`) & Exact Script-Word Alignment**: Cached VoiceFinder MP3s keyed by `(text, voice_id, speed, stability, format)` let you tweak captions or backgrounds and re-render for `$0` extra TTS calls, paired with `align_script_to_audio` + `chunk_caption_cues` (2–3 word Hinglish/English chunks).
- **27 Carousel Studio Templates (16 New + 11 Classic)**: Added *Amber CRT, Swiss Teal, Caution Tape, Sticky Notebook, Y2K Chrome, Dark Bento, Thermal Receipt, Soft Clay, Oxblood Cover, Pixel Arcade, Breaking Ticker, Lock Screen Alert, Dev Feed, Blueprint, Front Page,* and *Big Number*.
- **Weekly Series Auto-Carousel (`series_carousel.py`)**: Choose any of the 27 Carousel Studio templates + a recurring topic (e.g., `AI & Tech news`) to auto-create a 5-slide carousel every week into the 7-Day Collection Vault (plus 1-click **Generate Carousel**).
- **Voiceover Studio, Ready-Short Upload & Clip Dubbing**: Standalone VoiceFinder studio with emotion tags (`[friendly]`, `[dramatic]`, `[enigmatic]`, `[calm]`), direct upload for pre-edited shorts (`POST /api/creator/shorts/import-ready`), and non-destructive FFmpeg voiceover dubbing (`POST /api/creator/shorts/{id}/voiceover`).
- **Claude Content Skills (`viral_skills.py`)**: Integrated **3-Second Viral Hook Doctor** (`POST /api/creator/skills/hooks`) and **AI-Tell Humanizer** (`POST /api/creator/skills/humanize`).
- **Enhanced Collection Vault & Autopost UI**: Added **Not Uploaded** and **Scheduled** filters, collapsible Scheduled Autoposts queue that hides already-published posts, and Telegram Bot ideation/reels triggers.

---

## Core Modules

### 1. Faceless Script → 9:16 Reel Visuals & 2D Cartoon Engines

Launch the **Faceless 9:16 Reel** studio from 5 workflows:
1. **Create → `4. Reel Script`** → `Generate Faceless Reel (Bernard)` (automatically strips markdown & visual directions to extract spoken VO lines)
2. **Voice & Series** → `Faceless 9:16 Reel`
3. **Video Clips** → `Create Faceless Reel` (or `Re-render` on existing faceless cards with `$0` cached audio)
4. **Library** → `1-Click PDF → 60s Audio Reel`
5. **Live Fact-Check** → `60s Audio Reel`

- **6 Visual Background Modes (`#fl-bg-mode`)**:
  - `ambient_loop`: 8 built-in 9:16 looping visual backdrops (`cobalt_wave`, `cyber_particles`, `emerald_grid`, `mono_grain`, `navy_drift`, `neon_flow`, `obsidian_pulse`, `warm_sunset`) in `visual_assets/backgrounds/`.
  - `flat_vector`: **Flat Vector Explainer** — cosy sage-room cartoon hero, ticking clock, animated chart poster, wood desk props, and speech bubbles synced to narration (`window.DURATION` / `window.seek(t)` via Chrome CDP + FFmpeg, with OpenCV fallback).
  - `stick_figure`: **Stick Figure Cartoon** — light-blue sky, drifting clouds, bold thick-outlined red-cap stick hero, proof chart board, and comic speech bubble synced to narration.
  - `ambient_gradient`: Smooth dark vertical ambient gradient.
  - `uploaded_broll`: Upload silent B-roll / screen recording; auto duration-fits (loops or trims) under Bernard's narration.
  - `carousel_slides`: Animate any saved Carousel deck from the Collection Vault behind your narration and captions.
- **Word-Timed Hinglish & English Captions**: `align_script_to_audio` aligns script tokens against Whisper word timestamps, strips `[stage]` tags, romanizes Devanagari via `hinglish.py`, and renders `pop_highlight`, `auto`, `karaoke_fill`, `clean_bottom`, or `bold_center` ASS subtitles plus `-14 LUFS` loudness normalization.
- **Optional Remotion Renderer (`remotion-renderer/`)**: Selectable `Remotion (Beta)` engine with automatic fallback to the FFmpeg pipeline when Remotion dependencies are not installed.

---

### 2. Voiceover Studio, Ready-Short Upload & Viral Hook Doctor

- **Standalone Voiceover Studio (`voicefinder.py`, `tts_cache.py`)**:
  - Paste any script, insert expression tags (`[friendly]`, `[enigmatic]`, `[dramatic]`, `[calm]`), adjust speed (`0.7x`–`1.3x`), select **Bernard** or search VoiceFinder's catalog, preview inline, and download MP3s cached locally in `data/kiln_media/voiceovers/`.
- **Ready-Short Upload & Audio Dubbing**:
  - Already have an edited short? Upload MP4/MOV/WebM via **Upload Ready Short** (`POST /api/creator/shorts/import-ready`) for optional auto-transcription, Clip Editor styling, 7-day Vault storage, or scheduling.
  - Replace or mix a clip's audio track with VoiceFinder narration directly in the Clip Editor (`POST /api/creator/shorts/{id}/voiceover`).
- **3-Second Viral Hook Doctor & AI-Tell Humanizer (`viral_skills.py`)**:
  - Generates 10 concise first-3-second hooks (`<= 12` words), 3–5 word on-screen banners, first-line captions, hashtags, and strips cliché AI phrasing from copy.

---

### 3. Carousel Forge (27 Templates) & Weekly Series Auto-Generator

Built in `carousel.html` (`carousel_forge.js`, `carousel_templates.js`, `carousel_templates_v2.js`):

- **27 Aesthetic Templates** across two collections:
  - **16 New Designs**: *Amber CRT, Swiss Teal, Caution Tape, Sticky Notebook, Y2K Chrome, Dark Bento, Thermal Receipt, Soft Clay, Oxblood Cover, Pixel Arcade, Breaking Ticker, Lock Screen Alert, Dev Feed, Blueprint, Front Page,* and *Big Number*.
  - **11 Classic Themes**: *KILN Neobrutalist Gold, Aura Glow & Glass, LinkedIn Red & White, Bold Kinetic Condensed, Retro Pill Stack & Chat, Boho Roadmap & Flow Arrow, Minimal Serif Publication, Cobalt & Acid Lime, Klowt Punch Purple, Monochrome Editorial & Asterisk,* and *Forest Slate & Citrus Lime*.
- **Live WYSIWYG Export (`1080×1350` & `1080×1080`)**: Multiline headline breaks, inline highlighted spans, ZIP archive export (`jszip`), **Save (7d)**, **Schedule**, and **Post to Instagram**.
- **Weekly Series Auto-Carousel (`series_carousel.py`)**:
  - Configure a recurring Weekly Series in **Voice & Series** with a Carousel Studio template, topic (e.g., `AI & Tech news`), aspect ratio, `@handle`, CTA, and hashtags.
  - Automatically checks cadence in `scheduled_publisher.py` (`run_due_weekly_series`) every 7 days — or click **Generate Carousel** (`POST /api/creator/series/{id}/generate-carousel`) anytime — to generate a 5-slide carousel from live signals and save rendered JPEG slides directly to the Collection Vault.

---

### 4. Two-Step AI Video-to-Reels Studio

Upload a long horizontal video or paste a link and let Kiln identify top moments before rendering:

- **Step 1 — Transcribe & Discover Topics (`POST /api/creator/shorts/analyze`)**:
  - Transcribes speech via `TRANSCRIBE_ORDER` (`groq,local` using Groq `whisper-large-v3` + `faster-whisper` + 16 kHz FFmpeg WAV fallback) and ranks candidate highlights with viral scores and timestamps.
- **Step 2 — Customize & Render (`POST /api/creator/shorts/render`)**:
  - Choose **5 Reel Templates** (`viral_pop`, `cinematic_letterbox`, `podcast_card`, `kinetic_zoom`, `clean_minimal`), face-crop or blurred framing, color filters, voice boost (`-14 LUFS`), custom title fonts/sizes (`28px`–`64px`), Hindi/Devanagari auto-font (`Nirmala UI`), caption styles, and handle watermark.
- **Non-Destructive Clip Editor (`POST /api/creator/shorts/{id}/edit`)**: Re-trim start/end timestamps, edit subtitle cues, change caption colors/positions, or re-dub audio without re-transcribing.

---

### 5. Autonomous 4-Agent Creator Forge & Repurposer

Inside `dashboard.html` and `live_rag.html`, Kiln replaces ungrounded prompting with a 4-stage pipeline:

```text
Topic + Audience + Tone (+ Optional PDF / Live News)
   │
   ▼
1. Researcher Agent ──▶ Pulls live RSS / web streams & Qdrant PDF chunks
   ▼
2. Verifier Agent   ──▶ Cross-checks claims across >=2 independent domains
   ▼
3. Writer Agent     ──▶ Generates grounded, humanized drafts
   ▼
4. Critic / Editor  ──▶ Scores clarity/tone & triggers self-correction
```

- **Instant Repurposing (`POST /api/live-rag/repurpose`)**: Convert verified research into **Articles**, **LinkedIn Posts**, **Carousel JSON Decks**, **Reel/Short Scripts**, or **Infometry Blogs**.
- **Creator Intelligence Suite**: Multi-source **Trend Radar**, **Idea Bank & Transcript Decoder** (YouTube via `youtube-transcript-api` / `yt-dlp` / `pytubefix` and Reels via `yt-dlp` / optional `InDown` / Whisper), **Voice Profile**, **Competitor Gaps**, and **Content Calendar**.

---

### 6. Profile, 7-Day Collection Vault & Autopost Scheduler

- **7-Day Local Vault & Filtering**: Save carousels, rendered Reels/clips, and written drafts in `data/kiln_media/collection`. Filter by category (`All`, `Carousels`, `Videos & Reels`, `Drafts`), search, `#tag`, archived toggle, and sort/filter selector (**Pinned + Newest**, **Newest**, **Oldest**, **Expiring Soonest**, **Not Uploaded**, **Scheduled**, **Published First**, **Title A–Z**).
- **Collapsible Scheduled Queue & Publishing**: View pending autoposts (already-uploaded posts automatically clear from the pending queue), reschedule, cancel, or publish directly with confirmation.
- **Optional Cloud Autoposting (`cloud_schedule.py`) & Signed Delivery**: Supports Supabase Storage signed URLs and external cloud scheduler execution when `CLOUD_SCHEDULING=true`.

---

### 7. Cited PDF Knowledge Base, Live News Radar & Telegram Bot

- **Cited Document Chat (`chat.html` & `document.html`)**: Upload PDFs, index chunks in Qdrant, chat with page-level citations, generate notes/quizzes, or launch **1-Click PDF → 60s Audio Reel**.
- **Live Fact-Check & News Radar (`live_rag.html`)**: Multi-source RSS verification with 1-click repurposing or **60s Audio Reel**.
- **Telegram Idea & Reels Bot (`telegram_idea_bot.py`)**: Save links/notes from mobile, generate daily content batches, trigger automated Reels cutting, and edit title/handle settings remotely.

---

### 8. Security & MCP Server

- **AgentPrahari Guardrails**: Integrated from [`agentprahari`](https://pypi.org/project/agentprahari/) to scan prompts and outputs for prompt injections, jailbreaks, and credential/PII leaks.
- **Dual-Layer Auth**: Supabase Auth paired with a salted PBKDF2-HMAC-SHA256 local store (`data/users.json`) and instant guest session support.
- **Anthropic MCP Server (`mcp_server/server.py`)**: Exposes `forge_content`, `live_fact_check`, and `check_guardrails`:

```json
{
  "mcpServers": {
    "kiln-studio": {
      "command": "python",
      "args": ["-m", "mcp_server.server"],
      "cwd": "/absolute/path/to/Kiln Studio"
    }
  }
}
```

---

## Architecture & Project Structure

```text
Kiln Studio/
├── backend/
│   ├── main.py                     # FastAPI app, media static mounts & background scheduler
│   ├── config/settings.py          # Model fallback chains, VoiceFinder, IG, Supabase & Telegram settings
│   ├── api/                        # auth, creator, upload, chat, documents, live_rag routers
│   ├── middleware/                 # CORS, security & session middleware
│   ├── services/
│   │   ├── shorts.py               # 2-step clip cutting, Faceless 9:16 Reel, ready-short import, voiceover dub
│   │   ├── animation_reels.py      # Flat-Vector & Stick-Figure Canvas 2D + Chrome CDP MP4 renderer
│   │   ├── voicefinder.py          # VoiceFinder Voyager-1 voice catalog & speech synthesis
│   │   ├── tts_cache.py            # SQLite-backed VoiceFinder MP3 cache for $0 re-renders
│   │   ├── series_carousel.py      # Weekly Series auto-carousel generator across 27 templates
│   │   ├── viral_skills.py         # 3-Second Viral Hook Doctor & AI-tell humanizer
│   │   ├── transcription.py        # Groq Whisper API + faster-whisper WAV transcription
│   │   ├── creator_library.py      # 7-day Collection Vault, sorting/filtering & autopost publisher
│   │   ├── creator_store.py        # SQLite schema & queries (kiln_creator.db)
│   │   ├── scheduled_publisher.py  # Background autopost & weekly series scheduler loop
│   │   ├── cloud_schedule.py       # Optional Supabase cloud scheduling adapter
│   │   ├── instagram.py            # Meta Graph API publisher + Supabase signed-URL fallback
│   │   ├── telegram_idea_bot.py    # Telegram bot polling for ideas, batches & reels
│   │   ├── content_pipeline/       # Researcher, Verifier, Writer, Critic & Repurposer agents
│   │   └── live_rag/               # Real-time RSS RAG engine
│   └── vectorstore/                # Qdrant retrieval helpers
├── frontend/
│   ├── index.html / signup.html    # Auth & guest entry
│   ├── dashboard.html              # Creator Studio (Create, Voice & Series, Clips, Faceless Modal, Vault)
│   ├── carousel.html               # 27-theme Carousel Forge & exporter
│   ├── live_rag.html               # Live News Radar & 4-agent forge
│   ├── chat.html / document.html   # Cited PDF workspace
│   └── src/                        # creator_tools.js, dashboard.js, carousel_forge.js, carousel_templates_v2.js, ...
├── visual_assets/backgrounds/      # 8 looping 9:16 visual assets & thumbnails
├── remotion-renderer/              # Optional Beta Remotion composition for Faceless Reels
├── tools/                          # Utility scripts (e.g. render_background_loops.py)
├── mcp_server/server.py            # MCP server exposing Kiln Studio tools
└── tests/                          # Pytest suite (creator, faceless reel, animation, series, fallbacks)
```

---

## Local Setup & Running

### Prerequisites

- **Python 3.11+**
- **Node.js 18+ & npm** (Vite frontend + `yt-dlp-ejs` / optional Remotion)
- **FFmpeg & ffprobe** on `PATH` (with `libass` & `drawtext` filters)
- Optional: **Google Chrome or Microsoft Edge** (for headless pixel-accurate Weekly Series Carousel PNGs & 2D Canvas animation rendering), **Ollama** (`qwen3.5:4b`), **VoiceFinder API key**, **Groq / Gemini** free-tier keys, **Qdrant**, **Supabase**, and **Instagram Graph API** credentials

### 1. Install Dependencies

```powershell
git clone https://github.com/Httpslakshya/DocMind.git
cd "Kiln Studio"

python -m venv .venv
.\.venv\Scripts\activate      # Linux/macOS: source .venv/bin/activate

pip install -r requirements.txt
pip install agentprahari

cd frontend
npm install
cd ..
```

### 2. Start Backend & Frontend

Run the backend **without** `--reload` during long transcription, video rendering, or scheduled publishing jobs:

```powershell
# Terminal 1 (Backend on http://127.0.0.1:8000)
.\.venv\Scripts\python.exe -m backend.main
```

```powershell
# Terminal 2 (Frontend on http://localhost:5173)
Set-Location frontend
npm run dev
```

---

## Environment Configuration

Copy `.env.example` to `.env` and populate only the integrations you want to enable (never commit `.env` or real keys):

```env
# Runtime & Storage
ENVIRONMENT=development
FRONTEND_URL=http://127.0.0.1:5173
CREATOR_DB_PATH=data/kiln_creator.db
STORAGE_PROVIDER=local

# Free-Tier + Local Ollama Model Routing
OLLAMA_BASE_URL=http://127.0.0.1:11434
OLLAMA_MODEL=qwen3.5:4b
KILN_LLM_ORDER=
KILN_LLM_ORDER_RESEARCHER=gemini,groq,ollama
KILN_LLM_ORDER_VERIFIER=groq,gemini,ollama
KILN_LLM_ORDER_WRITER=gemini,groq,ollama
KILN_LLM_ORDER_EDITOR=groq,gemini,ollama
KILN_LLM_ORDER_REPURPOSER=groq,gemini,ollama
KILN_LLM_ORDER_GENERAL=ollama,gemini,groq
KILN_ALLOW_PAID_PROVIDERS=false

GROQ_MODEL=qwen/qwen3.8-27b
GEMINI_MODEL=gemini-2.5-flash
GROQ_API_KEY=
GEMINI_API_KEY=

# VoiceFinder Voyager-1 TTS (Voiceover Studio & Faceless Reels)
VOICEFINDER_API_KEY=
VOICEFINDER_BASE_URL=https://api.voicefinder.io
VOICEFINDER_DEFAULT_VOICE_ID=0e081502-1f00-480b-8ef4-54d3cd728add

# Speech Transcription (Groq cloud Whisper -> local faster-whisper)
TRANSCRIBE_ORDER=groq,local
TRANSCRIBE_MODEL=whisper-large-v3
TRANSCRIBE_LOCAL_MODEL=small
TRANSCRIBE_DEVICE=cuda

# Regional Trends & Telegram Bot (optional)
TRENDS_GEO=IN
YOUTUBE_REGION=IN
TELEGRAM_BOT_TOKEN=
TELEGRAM_CHAT_ID=
TELEGRAM_USER_ID=

# Qdrant, Supabase & Instagram Graph API (optional)
QDRANT_URL=
QDRANT_API_KEY=
SUPABASE_URL=
SUPABASE_KEY=
SUPABASE_BUCKET=docmind
CLOUD_SCHEDULING=false
CLOUD_BUCKET=scheduled-media
IG_USER_ID=
IG_TOKEN=
GRAPH_VERSION=v26.0
IG_API_BASE_URL=https://graph.facebook.com
PUBLIC_BASE_URL=
```

---

## Testing & Verification

Run offline unit/API tests, syntax checks, Python compilation, and production frontend build:

```powershell
# Python compilation & JS syntax checks
.\.venv\Scripts\python.exe -m compileall -q backend
node --check frontend/src/creator_tools.js
node --check frontend/src/carousel_templates_v2.js

# Creator Studio, Faceless Reel, Animation, Weekly Series & Collection test suite
.\.venv\Scripts\python.exe -m pytest -vv tests/test_animation_reels.py tests/test_weekly_series_carousel.py tests/test_ready_short_voicefinder_and_collection.py tests/test_faceless_reel.py tests/test_creator_collection_and_writing.py

# Production Vite build
Set-Location frontend
npm run build
```

---

## API Reference

| Group | Endpoints | Purpose |
| :--- | :--- | :--- |
| **Auth** | `POST /api/signup`, `POST /api/login`, `POST /api/logout`, `GET /api/auth/check` | Account management, cookies & session validation |
| **Faceless & Animation Reels** | `GET /api/creator/shorts/backgrounds`, `GET /api/creator/shorts/faceless-estimate`, `POST /api/creator/shorts/faceless-reel`, `POST /api/creator/shorts/from-research` | Script-to-Reel 9:16 generation (`ambient_loop`, `flat_vector`, `stick_figure`, `uploaded_broll`, `carousel_slides`), research reels & duration estimates |
| **VoiceFinder & Viral Skills** | `GET /api/creator/voicefinder/voices`, `POST /api/creator/voicefinder/tts`, `POST /api/creator/shorts/{id}/voiceover`, `POST /api/creator/skills/hooks`, `POST /api/creator/skills/humanize` | Voice catalog, cached TTS audio, clip dubbing, 3s hook doctor & humanizer |
| **Video Clips & Ready Shorts** | `POST /api/creator/shorts/analyze`, `POST /api/creator/shorts/render`, `POST /api/creator/shorts/import-ready`, `GET /api/creator/shorts/jobs/{job_id}`, `GET /api/creator/shorts/templates`, `POST /api/creator/shorts/{id}/edit` | Topic discovery, selective cutting, pre-edited short import, templates & non-destructive editor |
| **Weekly Series & Carousels** | `GET /api/creator/carousel/themes`, `GET\|POST\|DELETE /api/creator/series`, `POST /api/creator/series/{id}/generate-carousel` | 27-template catalog, recurring series config & weekly carousel generation |
| **Collection & Schedules** | `GET /api/creator/collection`, `POST /api/creator/collection/carousel\|clips/{id}\|content`, `PATCH /api/creator/collection/{id}/caption`, `DELETE /api/creator/collection/{id}`, `POST /api/creator/collection/{id}/publish\|schedule`, `GET /api/creator/collection/schedules`, `POST /api/creator/collection/schedules/{id}/cancel` | 7-day Collection Vault (`pinned_newest`, `newest`, `oldest`, `expiring`, `not_uploaded`, `scheduled`, `published`, `title`) & autopost scheduling |
| **Instagram & Cloud** | `GET /api/creator/instagram/status`, `GET /api/creator/cloud-health`, `POST /api/creator/instagram/caption-preview`, `POST /api/creator/instagram/post-clip`, `POST /api/creator/instagram/post-carousel`, `GET /api/creator/instagram/my-posts` | Meta readiness checks, Supabase cloud health, caption generation & publishing |
| **Creator Tools** | `GET /api/creator/providers\|features\|trending\|gaps`, `POST /api/creator/voice-profile`, `GET\|POST /api/creator/ideas`, `POST /api/creator/ideas/{id}/decode`, `POST /api/creator/calendar/plan\|{id}/draft`, `PATCH /api/creator/calendar/{id}`, `POST /api/creator/competitors` | Telemetry, trend radar, idea decoder, voice metrics, calendar & competitor tracking |
| **Forge, Live RAG & PDF** | `POST /api/live-rag/research-pipeline`, `POST /api/live-rag/repurpose`, `POST /api/live-rag/search`, `POST /api/live-rag/guardrails/check`, `POST /api/upload`, `POST /api/chat` | 4-agent pipeline, repurposing, live RSS verification, AgentPrahari scan & cited PDF Q&A |

---

## Author

**Lakshya Dharkar**
- Creator of [**AgentPrahari**](https://pypi.org/project/agentprahari/) on PyPI
- AI/ML Engineer • Full Stack Developer • Agentic Systems Architect

If you find **KILN Studio** useful, consider giving the repository a star.
