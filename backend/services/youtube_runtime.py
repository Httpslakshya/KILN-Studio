"""Safe startup diagnostics and user-facing setup status for YouTube tooling."""
import importlib.metadata
import shutil


def get_youtube_runtime_status() -> dict:
    try:
        ytdlp_version = importlib.metadata.version("yt-dlp")
    except importlib.metadata.PackageNotFoundError:
        ytdlp_version = "missing"
    deno_path = shutil.which("deno")
    node_path = shutil.which("node")
    try:
        ejs_version = importlib.metadata.version("yt-dlp-ejs")
    except importlib.metadata.PackageNotFoundError:
        ejs_version = "missing"
    try:
        captions_version = importlib.metadata.version("youtube-transcript-api")
    except importlib.metadata.PackageNotFoundError:
        captions_version = "missing"
    messages = []
    if not deno_path and not node_path:
        messages.append("No JS runtime (Deno or Node.js) found in PATH. Install Deno or Node.js and restart Kiln for reliable YouTube extraction.")
    if ejs_version == "missing":
        messages.append("yt-dlp-ejs is missing. Install the backend requirements to enable YouTube JavaScript challenges.")
    if captions_version == "missing":
        messages.append("youtube-transcript-api is missing. Install the backend requirements to try public captions first.")
    return {
        "yt_dlp_version": ytdlp_version,
        "deno_available": bool(deno_path),
        "node_available": bool(node_path),
        "js_runtime": "deno" if deno_path else ("node" if node_path else "missing"),
        "ejs_installed": ejs_version != "missing",
        "ejs_version": ejs_version,
        "captions_installed": captions_version != "missing",
        "messages": messages,
    }


def ytdlp_js_options() -> dict:
    """Configure yt-dlp JS challenge runtime (Deno preferred, Node fallback)."""
    deno_path = shutil.which("deno")
    if deno_path:
        return {"js_runtimes": {"deno": {"path": deno_path}}}
    node_path = shutil.which("node")
    if node_path:
        return {"js_runtimes": {"node": {"path": node_path}}}
    return {}


def log_youtube_runtime_status() -> dict:
    from backend.utils.logging_config import logger
    status = get_youtube_runtime_status()
    logger.info("YouTube runtime: yt-dlp=%s, js_runtime=%s, yt-dlp-ejs=%s",
                status["yt_dlp_version"], status["js_runtime"], status["ejs_version"])
    return status
