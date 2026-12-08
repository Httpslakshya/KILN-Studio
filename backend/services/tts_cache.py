"""Content-addressed local disk cache + LRU pruner for VoiceFinder TTS audio."""
from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path

from backend.config.settings import settings
from backend.services import creator_store

TTS_CACHE_ROOT = settings.DATA_DIR / "tts_cache"
TTS_CACHE_MAX_MB = max(20, int(os.getenv("TTS_CACHE_MAX_MB", "300")))


def _extract_mood_tags(text: str) -> list[str]:
    return [m.lower() for m in re.findall(r"\[([a-zA-Z0-9_-]{2,24})\]", text or "")]


def make_cache_key(
    text: str,
    voice_id: str,
    speed: float = 1.0,
    stability: float = 0.5,
    output_format: str = "mp3",
) -> str:
    """Compute a deterministic SHA-256 key over script text, mood tags, voice_id, speed, stability, and format."""
    tags = ",".join(_extract_mood_tags(text))
    payload = f"{text.strip()}|{voice_id.strip().lower()}|{float(speed):.2f}|{float(stability):.2f}|{tags}|{output_format.lower()}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def get_cached_audio(key: str) -> dict | None:
    """Look up a cached audio entry; returns metadata and refreshes LRU timestamp on hit."""
    rows = creator_store.rows("SELECT key, path, duration_s, voice_id FROM tts_cache WHERE key=?", (key,))
    if not rows:
        return None
    row = rows[0]
    root = TTS_CACHE_ROOT.resolve()
    rel = Path(row["path"])
    candidate = (root / rel).resolve() if not rel.is_absolute() else rel.resolve()
    if not candidate.is_relative_to(root) or not candidate.is_file():
        with creator_store.connect() as db:
            db.execute("DELETE FROM tts_cache WHERE key=?", (key,))
        return None

    with creator_store.connect() as db:
        db.execute("UPDATE tts_cache SET last_used_at=CURRENT_TIMESTAMP WHERE key=?", (key,))
    return {
        "key": key,
        "abs_path": str(candidate),
        "rel_path": candidate.relative_to(root).as_posix(),
        "duration_s": float(row.get("duration_s") or 0.0),
        "voice_id": str(row.get("voice_id") or ""),
    }


def put_cached_audio(
    key: str,
    voice_id: str,
    audio_bytes: bytes,
    *,
    ext: str = "mp3",
    duration_s: float = 0.0,
    max_mb: int | None = None,
) -> dict:
    """Persist TTS bytes in data/tts_cache and enforce LRU folder budget."""
    TTS_CACHE_ROOT.mkdir(parents=True, exist_ok=True)
    clean_ext = "wav" if str(ext).lower().lstrip(".") == "wav" else "mp3"
    filename = f"{key[:24]}.{clean_ext}"
    dest = TTS_CACHE_ROOT / filename
    dest.write_bytes(audio_bytes)

    with creator_store.connect() as db:
        db.execute(
            """INSERT OR REPLACE INTO tts_cache
               (key, path, duration_s, voice_id, created_at, last_used_at)
               VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)""",
            (key, filename, float(duration_s or 0.0), voice_id),
        )
    prune_tts_cache(max_mb=TTS_CACHE_MAX_MB if max_mb is None else max_mb)
    return {
        "key": key,
        "abs_path": str(dest),
        "rel_path": filename,
        "duration_s": float(duration_s or 0.0),
        "voice_id": voice_id,
    }


def prune_tts_cache(max_mb: int | None = None) -> int:
    """Evict least-recently-used TTS cache files once total size exceeds max_mb."""
    budget_mb = TTS_CACHE_MAX_MB if max_mb is None else max(0, int(max_mb))
    budget_bytes = budget_mb * 1024 * 1024
    if not TTS_CACHE_ROOT.is_dir():
        return 0

    rows = creator_store.rows("SELECT key, path FROM tts_cache ORDER BY last_used_at ASC, rowid ASC")
    root = TTS_CACHE_ROOT.resolve()
    entries: list[tuple[str, Path, int]] = []
    total_bytes = 0
    for row in rows:
        target = (root / row["path"]).resolve()
        if not target.is_relative_to(root) or not target.is_file():
            with creator_store.connect() as db:
                db.execute("DELETE FROM tts_cache WHERE key=?", (row["key"],))
            continue
        sz = target.stat().st_size
        total_bytes += sz
        entries.append((row["key"], target, sz))

    if total_bytes <= budget_bytes:
        return 0

    removed = 0
    with creator_store.connect() as db:
        for key, target, sz in entries:
            if total_bytes <= budget_bytes:
                break
            target.unlink(missing_ok=True)
            db.execute("DELETE FROM tts_cache WHERE key=?", (key,))
            total_bytes -= sz
            removed += 1
    return removed
