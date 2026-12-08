import os
import sys
import asyncio
import contextlib
from pathlib import Path
from contextlib import asynccontextmanager

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from backend.api.auth import router as auth_router
from backend.api.documents import router as documents_router, seed_documents
from backend.api.chat import router as chat_router
from backend.api.live_rag import router as live_rag_router
from backend.api.creator import router as creator_router
from backend.middleware.security import setup_cors
from backend.utils.logging_config import logger
from backend.utils.subprocess_utils import install_windows_no_window_hook
from backend.config.settings import settings
from backend.services import creator_store

install_windows_no_window_hook()

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Executes lifecycle events, runs seeding pipelines on startup, and releases resources on shutdown."""
    logger.info("Starting up DocMind backend service...")
    from backend.services.youtube_runtime import log_youtube_runtime_status
    log_youtube_runtime_status()
    interrupted_jobs = creator_store.recover_interrupted_clip_jobs()
    if interrupted_jobs:
        logger.warning("Marked %s interrupted local clip job(s) as failed after restart", interrupted_jobs)
    try:
        # Run startup seeding for PDFs in Agentic_Ai/RAG
        seed_documents()
    except Exception as e:
        logger.error(f"Failed to seed files on startup: {e}", exc_info=True)
    from backend.services.creator_library import cleanup_expired_assets
    from backend.services.scheduled_publisher import recover_scheduled_posts, run_scheduled_publisher
    try:
        creator_store.backup_sqlite_db()
    except Exception as exc:
        logger.warning("Startup SQLite backup skipped: %s", exc)
    cleanup_expired_assets()
    recover_scheduled_posts()
    schedule_task = asyncio.create_task(run_scheduled_publisher(), name="kiln-scheduled-instagram-publisher")
    bot_task = None
    if settings.TELEGRAM_BOT_TOKEN and settings.TELEGRAM_CHAT_ID:
        from backend.services.telegram_idea_bot import run_telegram_idea_bot
        bot_task = asyncio.create_task(run_telegram_idea_bot(), name="kiln-telegram-idea-bot")
        logger.info("Telegram idea capture is active for the configured chat.")
    try:
        yield
    finally:
        schedule_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await schedule_task
        if bot_task:
            bot_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await bot_task
        logger.info("Shutting down DocMind backend service...")

# Initialize FastAPI App
app = FastAPI(
    title="DocMind API",
    description="A modular, production-ready full-stack backend serving PDF citations and LLM chat requests, live verified RAG, and AgentPrahari guardrails.",
    version="1.1.0",
    lifespan=lifespan
)

# Configure CORS Middleware
setup_cors(app)

# Register Sub-Routers
app.include_router(auth_router)
app.include_router(documents_router)
app.include_router(chat_router)
app.include_router(live_rag_router)
app.include_router(creator_router)
media_dir = settings.DATA_DIR / "kiln_media"
shorts_dir = media_dir / "shorts"
carousels_dir = media_dir / "carousels"
collection_dir = media_dir / "collection"
voiceovers_dir = media_dir / "voiceovers"
backgrounds_dir = Path(__file__).resolve().parent.parent / "visual_assets" / "backgrounds"
shorts_dir.mkdir(parents=True, exist_ok=True)
carousels_dir.mkdir(parents=True, exist_ok=True)
collection_dir.mkdir(parents=True, exist_ok=True)
voiceovers_dir.mkdir(parents=True, exist_ok=True)
backgrounds_dir.mkdir(parents=True, exist_ok=True)
app.mount("/media/shorts", StaticFiles(directory=str(shorts_dir)), name="creator-shorts")
app.mount("/media/carousels", StaticFiles(directory=str(carousels_dir)), name="creator-carousels")
app.mount("/media/collection", StaticFiles(directory=str(collection_dir)), name="creator-collection")
app.mount("/media/voiceovers", StaticFiles(directory=str(voiceovers_dir)), name="creator-voiceovers")
app.mount("/visual-assets/backgrounds", StaticFiles(directory=str(backgrounds_dir)), name="creator-backgrounds")

@app.get("/health")
def health_check():
    """Simple service health endpoint for Render or monitoring services."""
    return {"status": "healthy", "service": "DocMind Backend"}

if __name__ == "__main__":
    import uvicorn
    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "8000"))
    uvicorn.run("backend.main:app", host=host, port=port, reload=settings.KILN_AUTO_RELOAD)
