# 🔥 KILN Studio

<div align="center">
  <img src="frontend/public/static/kiln-logo.png" alt="KILN Studio Logo" width="240" />
  <h2>The All-in-One AI Creator Operating System</h2>
  <p><strong>Turn a topic, PDF, YouTube link, or raw clip into animated explainers, 10-style captioned Reels, 27-template carousels, fact-checked posts, and scheduled Instagram uploads — local-first at near-$0 cost.</strong></p>

  <p>
    <a href="https://kiln-studioai.vercel.app" target="_blank"><img src="https://img.shields.io/badge/Live%20App-kiln--studioai.vercel.app-FF5B22?style=for-the-badge&logo=vercel&logoColor=white" alt="Live App" /></a>
    <a href="https://pypi.org/project/agentprahari/" target="_blank"><img src="https://img.shields.io/badge/Security-AgentPrahari-7B61FF?style=for-the-badge&logo=pypi&logoColor=white" alt="AgentPrahari" /></a>
    <img src="https://img.shields.io/badge/Backend-FastAPI%20%7C%20SQLite-009688?style=for-the-badge&logo=fastapi&logoColor=white" alt="FastAPI" />
    <img src="https://img.shields.io/badge/Frontend-Vite%20%7C%20Tailwind-000000?style=for-the-badge&logo=vite&logoColor=white" alt="Vite" />
    <img src="https://img.shields.io/badge/Animation-Chrome%20CDP%20%2B%20FFmpeg-2563EB?style=for-the-badge" alt="Animation + FFmpeg" />
    <img src="https://img.shields.io/badge/Voice-VoiceFinder%20%2B%20Whisper-E11D48?style=for-the-badge" alt="VoiceFinder + Whisper" />
  </p>

  <p>
    <a href="https://kiln-studioai.vercel.app" target="_blank"><strong>Web App</strong></a> &nbsp;|&nbsp;
    <a href="https://docmind-8qsv.onrender.com" target="_blank"><strong>API</strong></a> &nbsp;|&nbsp;
    <a href="https://docmind-8qsv.onrender.com/docs" target="_blank"><strong>Swagger Docs (/docs)</strong></a>
  </p>
</div>

---

## Why Creators Use KILN Studio

Most creators juggle 6 separate subscriptions to research trends, verify facts, write scripts, record voiceovers, animate Reels, design carousels, and schedule Instagram posts. **KILN Studio replaces the entire stack in one fast, local-first studio:**

- **No Camera or Mic Needed**: Go from a 1-line topic or PDF to a **1080×1920 animated cartoon explainer** with natural human voiceover and word-timed captions.
- **Stop Publishing AI Slop**: Every article, script, and carousel can be cross-verified across independent sources and polished with viral hook frameworks and an AI-tell humanizer.
- **Built for Zero-Cost Defaults**: Runs locally on SQLite, FFmpeg, Whisper, and Ollama (`qwen3.5:4b`), seamlessly routing across Gemini and Groq free tiers — with local MP3 voice caching so styling tweaks cost **$0 extra**.

---

## Key Capabilities at a Glance

| What You Put In | What KILN Studio Ships Out | Where It Lives |
| :--- | :--- | :--- |
| **A Topic or 1-Line Title** | Animated 9:16 **Flat Vector** or **Stick Figure** video with Bernard voiceover & synced captions | Faceless Studio |
| **A Long YouTube Video / MP4** | Multiple editable 9:16 Reels with **10 caption styles**, face-tracking & custom fonts (Web + **Telegram Bot**) | Video Clips & Telegram |
| **A Dense PDF Document** | **60-second animated audio Reel** + page-cited Q&A, study notes & quizzes | Library |
| **Any Niche Keyword** | Ranked **Trending Topics from 5 Live Sources** (including **YouTube**) filtered to your niche | Today / Trend Radar |
| **Any YouTube / Reel / Short Link** | Decoded transcript, viral hook breakdown & angle saved to your **Idea Bank** (Web + Telegram) | Idea Bank |
| **A Topic or Breaking News Query** | **Fact-checked internet research** converted in 1 click into **LinkedIn Posts, IG Carousels, Reel Scripts, or Blogs** | Create & Fact-Check |
| **A Topic or Weekly Series** | Ready-to-post **27-template** 1080px Carousel (or **automated recurring Weekly Series**) published straight to IG | Carousel Forge & Series |
| **Any Raw or Edited Clip** | **Insta-Reel Ready** formatting, **humanized voiceover dubbing**, captions & handle watermark | Clip Editor |
| **Any Draft / Reel Script** | Multi-source **Fact-Check**, **3s Hook Doctor**, **Content Calendar** slots & **Autopost Schedule** with captions + hashtags | Fact-Check, Calendar & Vault |

---

## Feature Showcase

### 1. Topic / Title → Animated 9:16 Video with Human Voiceover
Turn any topic, title, or script into a finished `1080×1920` vertical explainer — no camera, microphone, or video-editing timeline required:
- **2D Cartoon Animation Skills (`animation_reels.py`)**:
  - **Flat Vector Explainer**: Cosy sage-green illustrated room, ticking clock, animated chart poster, desk props, and an expressive cartoon hero synced to your narration.
  - **Stick Figure Cartoon**: Sky gradient, drifting clouds, bold thick-outlined red-cap stick hero, animated bar proof board, and comic speech bubbles.
  - **8 Built-in Ambient Loops, Gradients, Custom B-Roll & Carousel Decks**: Or swap in looping motion backgrounds, uploaded silent screen recordings/B-roll, or saved Carousel slides.
- **Natural Human Narration (`voicefinder.py`)**: Powered by **VoiceFinder Voyager-1** (**Bernard** featured default + searchable catalog) with expressive tags (`[friendly]`, `[dramatic]`, `[enigmatic]`, `[calm]`).
- **$0 Re-Renders via TTS Cache (`tts_cache.py`)**: Voiceovers cache locally in SQLite so you can test different caption styles, colors, or animation backdrops without spending extra TTS calls.

### 2. Long-Form Video → Multiple Editable Reels (10 Caption Styles) + Telegram Bot
Drop a YouTube link or upload a long podcast/tutorial video to turn one recording into an entire week of short-form Reels:
- **AI Topic Discovery (`POST /api/creator/shorts/analyze`)**: Transcribes audio via **Groq Whisper (`whisper-large-v3`)** with automatic local **`faster-whisper`** fallback, finds the highest-retention hooks, and lets you select exact clips and edit titles before cutting.
- **10 Burned-In Caption Styles**: Style word-timed Hinglish & English subtitles cleanly with **Classic**, **Highlight**, **Smash**, **Box**, **Push**, **Outline**, **Karaoke**, **Glow**, **Paper**, or **Dark Box** (+ **Off**), custom accent swatches, position slider, and auto **Devanagari / Hindi (`Nirmala UI`)** support.
- **5 Reel Framing Templates + Face-Track Crop**: *Viral Reel Pop*, *Cinematic Letterbox*, *Creator Studio Card*, *Kinetic Zoom*, and *Clean Minimal*.
- **Full Telegram Bot Integration (`telegram_idea_bot.py`)**: Send a long YouTube link directly to your Kiln Telegram Bot, pick topics, customize title/handle settings, pick caption styles, and receive finished Reels straight in chat.

### 3. Make Any Video Insta-Reel Ready + Add Humanized Voiceover to Any Video
Already filmed a short clip, demo, or talking-head snippet?
- **1-Click Insta-Reel Ready (`POST /api/creator/shorts/import-ready`)**: Upload any MP4/MOV/WebM clip to auto-probe, optionally transcribe, normalize loudness to Instagram-friendly `-14 LUFS`, burn your handle watermark + captions, and prep captions & hashtags in seconds.
- **Clip Audio Dubbing / Voiceover Replacement (`POST /api/creator/shorts/{id}/voiceover`)**: Inside the non-destructive **Clip Editor**, replace or mix a clip's original audio with **Bernard** or any VoiceFinder voiceover via FFmpeg while keeping your visual trims and captions intact.

### 4. 1-Click PDF → 60s Animated Audio Reel
Have a whitepaper, study guide, pitch deck, or long PDF?
- Upload any PDF into **Library** (indexed into Qdrant for page-cited chat, notes, and quizzes) and click **`1-Click PDF → 60s Audio Reel`**.
- Kiln distills the core insight into a crisp 45–60s spoken script, narrates it via VoiceFinder, aligns 2–3 word Hinglish/English captions, and renders a finished `9:16` animated Reel.

### 5. Enter a Topic → Ready-to-Post Carousel (27 Templates) & Automated Weekly Series
Stop spending hours aligning text boxes in Canva:
- **27 Designer Carousel Templates**: Generate and customize pixel-exact `1080×1350` (4:5 Portrait) and `1080×1080` (1:1 Square) slides across **27 aesthetic themes**:
  - **16 New Studio Designs**: *Amber CRT, Swiss Teal, Caution Tape, Sticky Notebook, Y2K Chrome, Dark Bento, Thermal Receipt, Soft Clay, Oxblood Cover, Pixel Arcade, Breaking Ticker, Lock Screen Alert, Dev Feed, Blueprint, Front Page,* and *Big Number*.
  - **11 Classic Flagship Themes**: *KILN Neobrutalist Gold, Aura Glow & Glass, LinkedIn Red & White, Bold Kinetic Condensed, Retro Pill Stack & Chat, Boho Roadmap & Flow Arrow, Minimal Serif Publication, Cobalt & Acid Lime, Klowt Punch Purple, Monochrome Editorial & Asterisk,* and *Forest Slate & Citrus Lime*.
- **Direct Instagram Publishing & ZIP Export**: Generate slides, tweak text live, download a full PNG ZIP deck, save to your 7-Day Vault, or **Post Directly to Instagram** with AI-generated caption + hashtags.
- **Automated Daily / Weekly Carousel Series (`series_carousel.py`)**: Pick any of the 27 Carousel Studio templates, enter a recurring topic (e.g., *AI & Tech news*), and let Kiln automatically create fresh 5-slide carousels on schedule straight into your **Collection Vault** (or trigger on demand via **Generate Carousel** & Batch Week).

### 6. 5-Source Niche Trend Radar & Share-to-Idea-Bank Decoder
Never stare at a blank screen wondering what to post next:
- **Trending Topics Across 5 Live Sources (`rss_fetcher.py`)**: Pull real-time breakout signals for *any* niche and country (`TRENDS_GEO` / `YOUTUBE_REGION`) from:
  1. **YouTube Trending** (`YOUTUBE_API_KEY`)
  2. **Google Trends**
  3. **Google News RSS**
  4. **Hacker News**
  5. **GDELT News API** *(plus optional Reddit & NewsAPI)*
  Scores velocity & freshness and filters out off-niche noise automatically.
- **Share Any YouTube Video, Reel, or Short → Decode & Save to Idea Bank**: Paste any URL (or send it to your Telegram Bot). Kiln extracts the full transcript (`youtube-transcript-api` → `yt-dlp` → `pytubefix` → Whisper audio fallback), reverse-engineers the hook, pacing, and takeaway, and saves the structured idea in your searchable **Idea Bank**.

### 7. 1-Click Verified Internet Research → Multi-Format Content + Script Fact-Checker
Back every post and Reel with real sources:
- **4-Agent Verified Research Pipeline (`Researcher → Verifier → Writer → Critic`)**: Fetches live articles and PDF chunks, cross-checks claims across independent domains, writes in your **Voice Profile**, humanizes AI phrasing (`viral_skills.py`), and scores clarity before outputting.
- **1-Click Format Converter (`POST /api/live-rag/repurpose`)**: Convert verified research instantly into:
  - **LinkedIn Posts**
  - **Instagram Carousel Decks** (opens straight in Carousel Forge)
  - **Instagram Reel Scripts** (1-click **Generate Faceless Reel (Bernard)** right from the output!)
  - **Infometry / Blog Posts**
- **Fact-Check Your Reel Script or Content**: Run any claim, draft, or Reel script through **Live Fact-Check** and **AgentPrahari** guardrails to corroborate sources, catch hallucinations, and convert the verified verdict into a **60s Audio Reel** or post.

### 8. Smart Content Calendar, 7-Day Vault & Instagram Autopost Scheduler
Manage everything from ideation to publishing in one place:
- **Smart Content Calendar**: Auto-fill your week (`Fill My Week`), drag/reschedule dates, draft posts matched to your voice profile, approve drafts, and link rendered Reels or Carousels directly to calendar slots.
- **7-Day Collection Vault & Smart Filters**: Store Carousels (with editable JSON for `$0` zero-LLM re-edits), Reels, and written drafts locally. Filter instantly by **Not Uploaded**, **Scheduled**, **Published First**, **Pinned + Newest**, **Expiring Soonest**, `#tag`, search text, or asset category.
- **Autopost & Scheduled Publishing (`scheduled_publisher.py` + `cloud_schedule.py`)**: Schedule Reels or Carousels with confirmation, auto-generated captions & hashtags, dry-run validation, Supabase signed-URL delivery (`PUBLIC_BASE_URL` optional), and a collapsible Scheduled Queue that automatically clears posts once uploaded.

### 9. Security & Anthropic MCP Server
- **AgentPrahari Guardrails**: Scans prompts and outputs against prompt injection, jailbreaks, and secret/PII leakage.
- **Dual-Layer Auth**: Supabase Auth paired with salted PBKDF2-HMAC-SHA256 local accounts (`data/users.json`) and instant guest mode.
- **MCP Server (`mcp_server/server.py`)**: Connect Kiln Studio (`forge_content`, `live_fact_check`, `check_guardrails`) directly to Claude Desktop, Cursor, or any MCP client:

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
│   ├── main.py                     # FastAPI server, static media mounts & scheduler loop
│   ├── config/settings.py          # LLM routing, VoiceFinder, IG, Supabase, YouTube & Telegram config
│   ├── api/                        # auth, creator, upload, chat, documents, live_rag routers
│   ├── middleware/                 # CORS, security & session middleware
│   ├── services/
│   │   ├── shorts.py               # 2-step clip cutting, Faceless 9:16 Reel, ready-short import, voiceover dub
│   │   ├── animation_reels.py      # Flat-Vector & Stick-Figure Canvas 2D + Chrome CDP MP4 renderer
│   │   ├── voicefinder.py          # VoiceFinder Voyager-1 voice catalog & TTS synthesis
│   │   ├── tts_cache.py            # SQLite MP3 cache for $0 caption/background re-renders
│   │   ├── series_carousel.py      # Weekly Series auto-carousel generator across 27 templates
│   │   ├── viral_skills.py         # 3-Second Viral Hook Doctor & AI-tell humanizer
│   │   ├── transcription.py        # Groq Whisper + faster-whisper WAV transcription
│   │   ├── creator_library.py      # 7-day Collection Vault, sorting/filtering & autopost publisher
│   │   ├── creator_store.py        # SQLite schema & queries (kiln_creator.db)
│   │   ├── scheduled_publisher.py  # Background autopost & weekly series scheduler loop
│   │   ├── cloud_schedule.py       # Optional Supabase cloud scheduling adapter
│   │   ├── instagram.py            # Meta Graph API publisher + Supabase signed-URL fallback
│   │   ├── telegram_idea_bot.py    # Telegram bot for ideas, batch approvals & Long-to-Reels
│   │   ├── content_pipeline/       # Researcher, Verifier, Writer, Critic & Repurposer agents
│   │   └── live_rag/               # Real-time 5-source RSS/Trend & verification engine
│   └── vectorstore/                # Qdrant retrieval helpers
├── frontend/
│   ├── index.html / signup.html    # Auth & guest workspace entry
│   ├── dashboard.html              # Creator Studio (Today, Create, Voice & Series, Clips, Vault)
│   ├── carousel.html               # 27-theme Carousel Forge & exporter
│   ├── live_rag.html               # Live Fact-Check & News Radar
│   ├── chat.html / document.html   # Cited PDF workspace
│   └── src/                        # creator_tools.js, dashboard.js, carousel_forge.js, carousel_templates_v2.js, ...
├── visual_assets/backgrounds/      # 8 looping 9:16 visual backgrounds & thumbnails
├── remotion-renderer/              # Optional Beta Remotion composition for Faceless Reels
├── tools/                          # Utility scripts (e.g. render_background_loops.py)
├── mcp_server/server.py            # MCP server exposing Kiln Studio tools
└── tests/                          # Pytest suite covering clips, animations, series, TTS & vault
```

---

## Local Setup & Running

### Prerequisites

- **Python 3.11+**
- **Node.js 18+ & npm** (Vite frontend + `yt-dlp-ejs` / optional Remotion)
- **FFmpeg & ffprobe** on `PATH` (with `libass` & `drawtext` support)
- Optional: **Google Chrome or Microsoft Edge** (for pixel-accurate Weekly Series Carousel PNGs & 2D Canvas animation rendering), **Ollama** (`qwen3.5:4b`), **VoiceFinder API key**, **Groq / Gemini** keys, **YouTube Data API key**, **Qdrant**, **Supabase**, **Telegram Bot token**, and **Instagram Graph API** credentials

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

Run the backend **without** `--reload` during long video rendering, transcription, or scheduled publishing jobs:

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

Copy `.env.example` to `.env` and fill only the services you use (never commit `.env` or real credentials):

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

# VoiceFinder Voyager-1 Human Voiceover
VOICEFINDER_API_KEY=
VOICEFINDER_BASE_URL=https://api.voicefinder.io
VOICEFINDER_DEFAULT_VOICE_ID=0e081502-1f00-480b-8ef4-54d3cd728add

# Speech Transcription (Groq cloud Whisper -> local faster-whisper)
TRANSCRIBE_ORDER=groq,local
TRANSCRIBE_MODEL=whisper-large-v3
TRANSCRIBE_LOCAL_MODEL=small
TRANSCRIBE_DEVICE=cuda

# 5-Source Trends & Telegram Bot (optional)
TRENDS_GEO=IN
YOUTUBE_REGION=IN
YOUTUBE_API_KEY=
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

Run offline tests, Python compilation, JS syntax checks, and the production Vite build:

```powershell
# Python compilation & JS syntax checks
.\.venv\Scripts\python.exe -m compileall -q backend
node --check frontend/src/creator_tools.js
node --check frontend/src/carousel_templates_v2.js

# Core Creator Studio test suite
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
| **Animated & Faceless Reels** | `GET /api/creator/shorts/backgrounds`, `GET /api/creator/shorts/faceless-estimate`, `POST /api/creator/shorts/faceless-reel`, `POST /api/creator/shorts/from-research` | Topic/script/PDF → `1080×1920` animated (`flat_vector`, `stick_figure`, loops, B-roll, carousel) Reels with VoiceFinder TTS |
| **Voiceover & Viral Skills** | `GET /api/creator/voicefinder/voices`, `POST /api/creator/voicefinder/tts`, `POST /api/creator/shorts/{id}/voiceover`, `POST /api/creator/skills/hooks`, `POST /api/creator/skills/humanize` | VoiceFinder catalog, cached MP3 generation, clip voiceover dubbing, 3s hook doctor & humanizer |
| **Video Clips & Ready Shorts** | `POST /api/creator/shorts/analyze`, `POST /api/creator/shorts/render`, `POST /api/creator/shorts/import-ready`, `GET /api/creator/shorts/jobs/{job_id}`, `GET /api/creator/shorts/templates`, `POST /api/creator/shorts/{id}/edit` | Long-to-Reels discovery, 10 caption styles, ready-short upload, templates & Clip Editor |
| **Carousels & Weekly Series** | `GET /api/creator/carousel/themes`, `GET\|POST\|DELETE /api/creator/series`, `POST /api/creator/series/{id}/generate-carousel` | 27-template catalog, recurring series config & automated/on-demand carousel generation |
| **Vault & Autopost Schedules** | `GET /api/creator/collection`, `POST /api/creator/collection/carousel\|clips/{id}\|content`, `PATCH /api/creator/collection/{id}/caption`, `DELETE /api/creator/collection/{id}`, `POST /api/creator/collection/{id}/publish\|schedule`, `GET /api/creator/collection/schedules`, `POST /api/creator/collection/schedules/{id}/cancel` | 7-day Vault (`not_uploaded`, `scheduled`, `published`, `pinned_newest`, etc.) & IG autopost queue |
| **Instagram & Cloud** | `GET /api/creator/instagram/status`, `GET /api/creator/cloud-health`, `POST /api/creator/instagram/caption-preview`, `POST /api/creator/instagram/post-clip`, `POST /api/creator/instagram/post-carousel`, `GET /api/creator/instagram/my-posts` | Meta readiness checks, cloud health, captions/hashtags & direct publishing |
| **Trends, Ideas & Calendar** | `GET /api/creator/trending\|gaps`, `POST /api/creator/voice-profile`, `GET\|POST /api/creator/ideas`, `POST /api/creator/ideas/{id}/decode`, `POST /api/creator/calendar/plan\|{id}/draft`, `PATCH /api/creator/calendar/{id}`, `POST /api/creator/competitors` | 5-source Trend Radar, URL transcript decoder, Idea Bank, voice metrics & Smart Calendar |
| **Fact-Check, Repurpose & PDF** | `POST /api/live-rag/search`, `POST /api/live-rag/research-pipeline`, `POST /api/live-rag/repurpose`, `POST /api/live-rag/guardrails/check`, `POST /api/upload`, `POST /api/chat` | Internet verification, multi-format converter, AgentPrahari guardrails & cited PDF Q&A |

---

## Author

**Lakshya Dharkar**
- Creator of [**AgentPrahari**](https://pypi.org/project/agentprahari/) on PyPI
- AI/ML Engineer • Full Stack Developer • Agentic Systems Architect

If **KILN Studio** helps you ship faster, give the repository a star.
