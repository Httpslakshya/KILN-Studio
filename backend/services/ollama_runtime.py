"""Start the local Ollama service on demand when the free local fallback is used."""
import os
import shutil
import subprocess
import threading
import time
import urllib.request
from urllib.parse import urlparse

from backend.config.settings import settings
from backend.utils.logging_config import logger
from backend.utils.subprocess_utils import windows_no_window_kwargs

_LOCK = threading.Lock()
_PROCESS: subprocess.Popen | None = None


def _reachable() -> bool:
    try:
        request = urllib.request.Request(f"{settings.OLLAMA_BASE_URL}/api/tags")
        with urllib.request.urlopen(request, timeout=1.5):
            return True
    except Exception:
        return False


def ensure_ollama_server(wait_seconds: float = 6.0) -> bool:
    """Use an existing server or quietly start the local Ollama app on demand."""
    global _PROCESS
    if _reachable():
        return True
    parsed = urlparse(settings.OLLAMA_BASE_URL)
    if parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
        return False

    with _LOCK:
        if _reachable():
            return True
        executable = shutil.which("ollama")
        if not executable:
            logger.warning("Local Ollama is unavailable and the ollama command is not on PATH")
            return False
        if _PROCESS is None or _PROCESS.poll() is not None:
            try:
                extra_kwargs = windows_no_window_kwargs()
                if os.name == "nt":
                    extra_kwargs["creationflags"] = (
                        getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                        | getattr(subprocess, "CREATE_NO_WINDOW", 0)
                    )
                _PROCESS = subprocess.Popen(
                    [executable, "serve"], stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    close_fds=True,
                    start_new_session=(os.name != "nt"),
                    **extra_kwargs,
                )
                logger.info("Started local Ollama service for the configured free model fallback")
            except Exception as exc:
                logger.warning("Could not start local Ollama (%s)", type(exc).__name__)
                return False

        deadline = time.monotonic() + wait_seconds
        while time.monotonic() < deadline:
            if _reachable():
                return True
            if _PROCESS.poll() is not None:
                logger.warning("The local Ollama process exited before its API became ready")
                return False
            time.sleep(0.5)
        logger.warning("Local Ollama did not become ready within %.1f seconds", wait_seconds)
        return False
