# 🔥 KILN Studio

<div align="center">
  <img src="frontend/public/static/kiln-logo.png" alt="KILN Studio Logo" width="260" />
  <h3>Local-First AI Creator Studio, Video-to-Reels Forge & Cited Intelligence Platform</h3>
  <p><strong>Turn long videos, live news streams, and PDFs into verified writing, 1080px carousels, and captioned vertical Reels with $0 local-first defaults.</strong></p>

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
- [Core Modules](#core-modules)
  - [1. Two-Step AI Video-to-Reels Studio](#1-two-step-ai-video-to-reels-studio)
  - [2. Autonomous 4-Agent Creator Forge & Repurposer](#2-autonomous-4-agent-creator-forge--repurposer)
  - [3. Carousel Forge & 1080px Deck Exporter](#3-carousel-forge--1080px-deck-exporter)
  - [4. Profile, 7-Day Collection Vault & Autopost Scheduler](#4-profile-7-day-collection-vault--autopost-scheduler)
  - [5. Cited PDF Knowledge Base & Live News Radar](#5-cited-pdf-knowledge-base--live-news-radar)
  - [6. Security & MCP Server](#6-security--mcp-server)
- [Architecture & Project Structure](#architecture--project-structure)
- [Local Setup & Running](#local-setup--running)
- [Environment Configuration (Zero-Cost Mode)](#environment-configuration-zero-cost-mode)
- [Testing & Verification](#testing--verification)
- [API Reference](#api-reference)
- [Author](#author)

---

## Overview

**KILN Studio** unifies research, writing, short-form video production, carousel design, and social publishing in one local-first workspace:

- **Zero-cost local-first defaults**: Creator ideas, voice profiles, trend caches, content calendars, short clips, 7-day vault items, and scheduled posts live locally in SQLite (`data/kiln_creator.db`) and `data/kiln_media/`.
- **Smart free-tier routing + local fallback**: Research, verification, drafting, and critique chain across Gemini, Groq, and local Ollama (`qwen3.5:4b`), while audio transcription prioritizes fast Groq `whisper-large-v3` with automatic local `faster-whisper` fallback.
- **Explicit publishing control**: Saving to the 7-day Collection Vault or Content Calendar never auto-publishes; Instagram direct publishing and scheduled autoposts always require user confirmation.

---

## Core Modules

### 1. Two-Step AI Video-to-Reels Studio

Upload a long horizontal or talking-head video and let Kiln find the best moments before cutting:

- **Step 1 — Transcribe & Discover 5–6 Topics (`POST /api/creator/shorts/analyze`)**:
  - Transcribes speech via `TRANSCRIBE_ORDER` (`groq,local` by default, using Groq `whisper-large-v3` with `faster-whisper` + 16 kHz FFmpeg WAV fallback).
  - Samples long transcripts cleanly to propose 5–6 candidate moments across the beginning, middle, and end of the video with viral score, start/end timestamps, hook, and subtitle cue counts.
- **Step 2 — Pick Clips, Customize Styling & Render (`POST /api/creator/shorts/render`)**:
  - Check/uncheck the exact topics you want to cut and edit any clip's on-video title before rendering.
  - **5 Reel Editing Templates**:
    1. `viral_pop` — Blurred 9:16 backdrop, vibrant color pop, hook banner, white/gold captions
    2. `cinematic_letterbox` — Dark studio frame bars, filmic contrast, lower pill captions
    3. `podcast_card` — Creator studio card frame with amber top bar and dark-pill captions
    4. `kinetic_zoom` — Full 9:16 center crop, `1.1x` snappy pacing, yellow bold Reel captions
    5. `clean_minimal` — Natural framing with subtle fade transitions and crisp captions
  - **Title Typography, Placement & Branding**:
    - Selectable **Title Font** (`Impact Bold`, `Arial Black`, `Segoe UI Bold`, `Georgia Bold`, `Consolas Bold`, `Nirmala UI`) and **Title Font Size** slider (`28px`–`64px`) with dynamic multi-line wrapping.
    - **Title Placement** (`Top of Video`, `Bottom of Video`, or `Off`), **Caption Placement** (`Bottom` recommended, `Center`, or `Top`), and persistent **Page Name / IG Handle** watermark (`@yourpage`).
    - Automatic **Devanagari / Hindi font switching** (`Nirmala UI`) in both ASS captions and FFmpeg `drawtext` overlays when Devanagari script is detected.
  - **Burned-In ASS Captions**: Automatically chunks speech into 3–5 word cues and burns them cleanly via FFmpeg `libass` (`Bold White Pop`, `Yellow Bold Reel`, `Dark Pill Box`, or `No Captions`).
- **Non-Destructive Clip & Caption Editor (`POST /api/creator/shorts/{id}/edit`)**:
  - Keeps raw extracted segments (`raw_path`) so you can adjust start/end trim, rewrite timestamped captions, swap templates, switch fonts/sizes, move title/caption positions, or change playback speed (`1.0x`–`1.25x`) in seconds without re-transcribing.

---

### 2. Autonomous 4-Agent Creator Forge & Repurposer

Inside `dashboard.html` and `live_rag.html`, Kiln replaces generic ungrounded prompting with a supervised pipeline:

```text
Topic + Audience + Tone (+ Optional PDF / Live News)
   │
   ▼
1. Researcher Agent ──▶ Pulls live RSS / web streams & Qdrant PDF chunks
   ▼
2. Verifier Agent   ──▶ Cross-checks claims across >=2 independent domains
   ▼
3. Writer Agent     ──▶ Generates grounded, publication-ready drafts
   ▼
4. Critic / Editor  ──▶ Scores clarity/tone & triggers self-correction
```

- **Instant Repurposing (`POST /api/live-rag/repurpose`)**: Convert verified research or drafts into **Technical Articles**, **LinkedIn Posts**, **Carousel JSON Decks**, **Reel/Short Scripts**, or **Infometry Blogs**.
- **Creator Intelligence Suite**:
  - **Trend Radar**: Multi-source no-cost signals across Google Trends (`TRENDS_GEO`), YouTube (`YOUTUBE_REGION`), Hacker News, Reddit/RSS, and GDELT.
  - **Idea Bank & Transcript Decoder**: Paste notes or decode public YouTube videos (captions via `youtube-transcript-api` / `yt-dlp` with Node/Deno `yt-dlp-ejs`, then `yt-dlp` audio, then `pytubefix`) and public Reels (`yt-dlp`, optional `InDown`, or Whisper fallback).
  - **Voice Profile & Competitor Gaps**: Measure your pacing/hook metrics locally from sample transcripts/videos and monitor public YouTube channels for uncovered topics.
  - **Content Calendar**: Plan multi-day slots, draft content in your voice profile, and mark items approved before publishing.

---

### 3. Carousel Forge & 1080px Deck Exporter

Built in `carousel.html` (`carousel_forge.js`) for designing and exporting social carousels:

- **11 Aesthetic Themes**: Neobrutalist Gold, Aura Glow & Glass, LinkedIn Authority, Bold Kinetic Condensed, Retro Pill Stack & Chat, Boho Roadmap, Minimal Editorial, Cobalt & Acid Lime, Klowt Punch, Mono Asterisk, and Forest Lime.
- **Live WYSIWYG Slide Studio**: Multiline headline breaks, dynamic font-fitting, inline highlight pills, and slide add/duplicate/reorder/delete controls.
- **High-Resolution Export & Publishing**:
  - Exports **1080×1350** (portrait) or **1080×1080** (square) PNGs via `html-to-image` and bundles full **ZIP archives** via `jszip`.
  - **Save (7d)**, **Schedule**, or **Post to Instagram** directly from Carousel Forge after reviewing generated hashtags and captions.

---

### 4. Profile, 7-Day Collection Vault & Autopost Scheduler

Manage saved assets under **Profile & Collection**:

- **7-Day Local Retention**: Save carousels (JPEG slides + editable JSON), rendered Reels, and written drafts locally in `data/kiln_media/collection`. Unscheduled assets automatically expire and clean up after 7 days.
- **Zero-API Reopen**: Reopen saved carousels directly in Carousel Forge with slides and theme intact, or reload drafts into Create without spending extra LLM calls.
- **Scheduled Instagram Autoposting**: Pick a date/time and confirm your caption. Saved scheduled posts are retained past the 7-day TTL and published by the background scheduler loop (checking every 15s while the backend is running).
- **Automatic HTTPS Media Delivery for Meta Graph API**: If `PUBLIC_BASE_URL` is unset and `SUPABASE_URL` / `SUPABASE_KEY` are set, Kiln automatically uploads Reel/Carousel files to Supabase Storage (`SUPABASE_BUCKET`) and generates 1-hour signed HTTPS URLs for Instagram—no tunnel required.

---

### 5. Cited PDF Knowledge Base & Live News Radar

- **Cited Document Chat (`chat.html` & `document.html`)**: Upload PDFs, index chunks in Qdrant (or local store), and chat with clickable page-level citations, quick summaries, study guides, and quizzes.
- **Live Fact-Check & News Radar (`live_rag.html`)**: Query real-time RSS feeds with cross-source corroboration and 1-click repurposing into Creator Studio posts or carousels.

---

### 6. Security & MCP Server

- **AgentPrahari Guardrails**: Integrated from [`agentprahari`](https://pypi.org/project/agentprahari/) to scan prompts and model outputs for prompt injections, jailbreaks, and credential/PII leaks.
- **Dual-Layer Auth**: Supabase Auth paired with a local salted PBKDF2-HMAC-SHA256 store (`data/users.json`) and instant guest session support.
- **Anthropic MCP Server (`mcp_server/server.py`)**: Exposes `forge_content`, `live_fact_check`, and `check_guardrails` to Claude Desktop, Cursor, or any MCP client:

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
│   ├── main.py                     # FastAPI entrypoint, static/media serving, background scheduler
│   ├── config/settings.py          # Environment config, model fallback chains, storage/IG flags
│   ├── api/                        # auth, creator, upload, chat, documents, live_rag routers
│   ├── middleware/                 # CORS, security & session middleware
│   ├── services/
│   │   ├── shorts.py               # 2-step video analysis, FFmpeg templates, ASS captions, font engine
│   │   ├── transcription.py        # Groq Whisper API + faster-whisper WAV transcription
│   │   ├── creator_library.py      # 7-day Collection Vault, cleanup, & scheduled autopost worker
│   │   ├── creator_store.py        # SQLite schema & queries (kiln_creator.db)
│   │   ├── instagram.py            # Meta Graph API publisher + Supabase signed-URL fallback
│   │   ├── trends.py / scraper.py  # No-cost trend aggregation & news/RSS scrapers
│   │   ├── youtube_transcript.py   # Captions -> yt-dlp (Node/Deno EJS) -> pytubefix chain
│   │   ├── content_pipeline/       # Researcher, Verifier, Writer, Critic & Repurposer agents
│   │   └── live_rag/               # Real-time RSS RAG engine
│   └── vectorstore/                # Qdrant retrieval helpers
├── frontend/
│   ├── index.html / signup.html    # Auth & guest entry
│   ├── dashboard.html              # Creator Studio (Trends, Ideas, Calendar, Clips, Collection)
│   ├── carousel.html               # 11-theme Carousel Forge & exporter
│   ├── live_rag.html               # Live News Radar & 4-agent forge
│   ├── chat.html / document.html   # Cited PDF workspace
│   └── src/                        # ES modules (creator_tools.js, dashboard.js, carousel_forge.js, ...)
├── mcp_server/
│   └── server.py                   # MCP server exposing Kiln Studio tools
└── tests/
    ├── test_creator_collection_and_writing.py
    └── test_kiln_fallback_chains.py
```

---

## Local Setup & Running

### Prerequisites

- **Python 3.11+**
- **Node.js 18+ & npm** (used for Vite frontend and `yt-dlp-ejs` YouTube extraction)
- **FFmpeg & ffprobe** on `PATH` (with `libass` / `drawtext` support for Reel rendering & captions)
- Optional: **Ollama** (`qwen3.5:4b`) for offline $0 LLM generation, **Groq / Gemini** free-tier API keys, **Qdrant**, **Supabase**, and **Instagram Graph API** credentials

### 1. Install Dependencies

```powershell
git clone https://github.com/Httpslakshya/KILN-Studio.git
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
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

```powershell
# Terminal 2 (Frontend on http://127.0.0.1:5173)
Set-Location frontend
npm run dev -- --host 127.0.0.1
```

---

## Environment Configuration (Zero-Cost Mode)

Copy `.env.example` to `.env` and fill only the services you use:

```env
# Deployment / Runtime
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

# Speech Transcription (Groq cloud Whisper -> local faster-whisper)
TRANSCRIBE_ORDER=groq,local
TRANSCRIBE_MODEL=whisper-large-v3
TRANSCRIBE_LOCAL_MODEL=small
TRANSCRIBE_DEVICE=cuda

# Regional Trends & Optional APIs
TRENDS_GEO=IN
YOUTUBE_REGION=IN

# Qdrant Vector Store (for PDF RAG)
QDRANT_URL=
QDRANT_API_KEY=

# Supabase (Auth + automatic signed HTTPS URLs for Instagram publishing)
SUPABASE_URL=
SUPABASE_KEY=
SUPABASE_BUCKET=docmind

# Instagram Graph API (explicit confirmation required to publish/schedule)
IG_USER_ID=
IG_TOKEN=
GRAPH_VERSION=v26.0
IG_API_BASE_URL=https://graph.facebook.com
PUBLIC_BASE_URL=
```

> **Note**: When `PUBLIC_BASE_URL` is blank and Supabase credentials are set, Kiln automatically uploads media temporarily to `SUPABASE_BUCKET` (`kiln_ig_media/`) and sends 1-hour signed HTTPS URLs to Meta. Alternatively, point `PUBLIC_BASE_URL` at a Cloudflare Tunnel (`cloudflared tunnel --url http://127.0.0.1:8000`).

---

## Testing & Verification

Run the offline backend test suite, syntax checks, and production frontend build:

```powershell
# Python compilation + JS syntax check
.\.venv\Scripts\python.exe -m compileall -q backend
node --check frontend/src/creator_tools.js

# Focused creator, video-to-clips, collection & fallback tests
.\.venv\Scripts\python.exe -m pytest -vv tests/test_creator_collection_and_writing.py tests/test_kiln_fallback_chains.py

# Production Vite build
Set-Location frontend
npm run build
```

---

## API Reference

| Group | Endpoints | Purpose |
| :--- | :--- | :--- |
| **Auth** | `POST /api/signup`, `POST /api/login`, `POST /api/logout`, `GET /api/auth/check` | Account management, cookies & session validation |
| **2-Step Video Clips** | `POST /api/creator/shorts/analyze`, `POST /api/creator/shorts/render`, `POST /api/creator/shorts`, `GET /api/creator/shorts/jobs/{job_id}`, `GET /api/creator/shorts/templates`, `POST /api/creator/shorts/{id}/edit` | Topic discovery (`analyzed`), selective cutting, Reel templates, fonts/sizes, ASS captions & non-destructive editing |
| **Collection & Schedules** | `GET /api/creator/collection`, `POST /api/creator/collection/carousel\|clips/{id}\|content`, `PATCH /api/creator/collection/{id}/caption`, `DELETE /api/creator/collection/{id}`, `POST /api/creator/collection/{id}/publish\|schedule`, `GET /api/creator/collection/schedules`, `POST /api/creator/collection/schedules/{id}/cancel` | 7-day local asset vault & scheduled Instagram autoposting |
| **Instagram** | `GET /api/creator/instagram/status`, `POST /api/creator/instagram/caption-preview`, `POST /api/creator/instagram/post-clip`, `POST /api/creator/instagram/post-carousel`, `GET /api/creator/instagram/my-posts` | Meta readiness checks, caption/hashtag generation & publishing |
| **Creator Tools** | `GET /api/creator/providers\|features\|trending\|gaps`, `POST /api/creator/voice-profile`, `GET\|POST /api/creator/ideas`, `POST /api/creator/ideas/{id}/decode`, `POST /api/creator/calendar/plan\|{id}/draft`, `PATCH /api/creator/calendar/{id}`, `POST /api/creator/competitors` | Model telemetry, trend radar, idea decoder, voice metrics, calendar & competitor tracking |
| **Forge & Live RAG** | `POST /api/live-rag/research-pipeline`, `POST /api/live-rag/repurpose`, `POST /api/live-rag/search`, `POST /api/live-rag/guardrails/check` | 4-agent pipeline, repurposing, live RSS verification & AgentPrahari scan |
| **PDF RAG** | `POST /api/upload`, `POST /api/chat` | Document upload/chunking & cited PDF Q&A |

---

## Author

**Lakshya Dharkar**
- Creator of [**AgentPrahari**](https://pypi.org/project/agentprahari/) on PyPI
- AI/ML Engineer • Full Stack Developer • Agentic Systems Architect

If you find **KILN Studio** useful, consider giving the repository a star.
