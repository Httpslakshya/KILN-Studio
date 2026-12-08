"""VoiceFinder Voyager-1 human text-to-speech integration for Kiln Studio."""
from __future__ import annotations

import base64
import time
from pathlib import Path
from uuid import uuid4

import requests

from backend.config.settings import settings
from backend.utils.logging_config import logger

MEDIA_ROOT = settings.DATA_DIR / "kiln_media"
VOICEOVER_ROOT = MEDIA_ROOT / "voiceovers"
BERNARD_VOICE_ID = "0e081502-1f00-480b-8ef4-54d3cd728add"
_VOICES_CACHE: tuple[float, list[dict]] | None = None


def _headers() -> dict[str, str]:
    key = (settings.VOICEFINDER_API_KEY or "").strip()
    if not key:
        raise ValueError("VoiceFinder API key is missing. Set VOICEFINDER_API_KEY in .env.")
    return {"x-api-key": key}


def fetch_catalog(force_refresh: bool = False) -> list[dict]:
    """Fetch and cache the VoiceFinder voice catalog."""
    global _VOICES_CACHE
    now = time.monotonic()
    if not force_refresh and _VOICES_CACHE and now - _VOICES_CACHE[0] < 600:
        return _VOICES_CACHE[1]

    url = f"{settings.VOICEFINDER_BASE_URL}/v1/voices"
    resp = requests.get(url, headers=_headers(), timeout=20)
    if resp.status_code >= 400:
        raise RuntimeError(f"VoiceFinder voices error ({resp.status_code}): {resp.text[:240]}")
    payload = resp.json()
    raw = payload.get("voices", payload) if isinstance(payload, dict) else payload
    if not isinstance(raw, list):
        raw = []

    normalized: list[dict] = []
    for item in raw:
        vid = str(item.get("voice_id") or "").strip()
        name = str(item.get("name") or "").strip()
        if not vid or not name:
            continue
        labels = item.get("labels") or {}
        normalized.append({
            "voice_id": vid,
            "name": name,
            "language": str(item.get("language") or labels.get("language") or ""),
            "gender": str(item.get("gender") or labels.get("gender") or ""),
            "accent": str(labels.get("accent") or ""),
            "use_case": str(labels.get("use_case") or ""),
            "descriptive": str(labels.get("descriptive") or ""),
            "preview_url": str(item.get("preview_url") or ""),
        })

    # Always promote Bernard to the top for one-click selection.
    normalized.sort(
        key=lambda v: (
            0 if v["voice_id"] == BERNARD_VOICE_ID or v["name"].casefold() == "bernard" else 1,
            v["name"].casefold(),
        )
    )
    _VOICES_CACHE = (now, normalized)
    return normalized


def list_voices(query: str = "", limit: int = 40) -> list[dict]:
    """Return matching VoiceFinder voices with Bernard featured first."""
    voices = fetch_catalog()
    q = (query or "").strip().casefold()
    if not q:
        return voices[:limit]
    matches = [
        v for v in voices
        if q in v["name"].casefold()
        or q in v["language"].casefold()
        or q in v["accent"].casefold()
        or q in v["use_case"].casefold()
        or q in v["descriptive"].casefold()
        or q == v["voice_id"].casefold()
    ]
    return matches[:limit]


def resolve_voice(voice_or_name: str = "") -> tuple[str, str]:
    """Resolve a UUID or voice name (defaulting to Bernard)."""
    raw = (voice_or_name or "").strip()
    if not raw or raw.casefold() == "bernard":
        return (settings.VOICEFINDER_DEFAULT_VOICE_ID or BERNARD_VOICE_ID, "Bernard")

    try:
        voices = fetch_catalog()
    except Exception:
        # Allow direct UUID use even if catalog fetch temporarily fails.
        return (raw, raw)

    for v in voices:
        if v["voice_id"].casefold() == raw.casefold() or v["name"].casefold() == raw.casefold():
            return (v["voice_id"], v["name"])
    for v in voices:
        if raw.casefold() in v["name"].casefold():
            return (v["voice_id"], v["name"])
    return (raw, raw)


def synthesize_speech(
    text: str,
    *,
    voice_id: str = "",
    speed: float = 1.0,
    stability: float = 0.5,
    output_format: str = "mp3",
    use_cache: bool = True,
) -> dict:
    """Generate human-sounding speech audio via VoiceFinder Voyager-1 and save/cache locally."""
    import shutil
    from backend.services import creator_store, tts_cache

    clean_text = (text or "").strip()
    if not clean_text:
        raise ValueError("Enter narration text before generating voice audio.")
    if len(clean_text) > 5000:
        clean_text = clean_text[:5000]

    resolved_id, voice_name = resolve_voice(voice_id)
    ext = "wav" if output_format == "wav" else "mp3"
    norm_speed = max(0.7, min(1.3, float(speed)))
    norm_stability = max(0.0, min(1.0, float(stability)))

    cache_key = tts_cache.make_cache_key(clean_text, resolved_id, norm_speed, norm_stability, ext)
    VOICEOVER_ROOT.mkdir(parents=True, exist_ok=True)

    if use_cache:
        try:
            hit = tts_cache.get_cached_audio(cache_key)
        except Exception:
            hit = None
        if hit and Path(hit["abs_path"]).is_file():
            out_path = VOICEOVER_ROOT / f"vo_{cache_key[:12]}.{ext}"
            shutil.copy2(hit["abs_path"], out_path)
            rel = out_path.relative_to(MEDIA_ROOT).as_posix()
            return {
                "voice_id": resolved_id,
                "voice_name": voice_name,
                "duration": round(float(hit.get("duration_s") or 0.0), 2),
                "path": rel,
                "abs_path": str(out_path),
                "cache_path": hit["abs_path"],
                "cache_key": cache_key,
                "cache_hit": True,
                "url": f"/media/{rel}",
            }

    t0 = time.monotonic()
    endpoint = f"{settings.VOICEFINDER_BASE_URL}/v1/text-to-speech/{resolved_id}"
    body = {
        "text": clean_text,
        "model_id": "voyager-1",
        "output_format": ext,
        "voice_settings": {
            "stability": norm_stability,
            "similarity_boost": 0.75,
            "speed": norm_speed,
        },
    }
    try:
        resp = requests.post(
            endpoint,
            headers={**_headers(), "Content-Type": "application/json"},
            json=body,
            timeout=60,
        )
    except Exception as exc:
        creator_store.record_llm_usage("voicefinder", "voyager-1", "tts", "voicefinder_tts", int((time.monotonic() - t0) * 1000), ok=False, error=str(exc))
        raise
    if resp.status_code >= 400:
        creator_store.record_llm_usage("voicefinder", "voyager-1", "tts", "voicefinder_tts", int((time.monotonic() - t0) * 1000), ok=False, error=resp.text[:240])
        raise RuntimeError(f"VoiceFinder TTS failed ({resp.status_code}): {resp.text[:260]}")

    ctype = (resp.headers.get("content-type") or "").lower()
    if "application/json" in ctype:
        data = resp.json()
        b64 = data.get("audio_base64") or data.get("audio") or ""
        audio_url = data.get("audio_url") or data.get("url") or ""
        if b64:
            audio_bytes = base64.b64decode(b64)
        elif audio_url:
            dl = requests.get(audio_url, timeout=30)
            dl.raise_for_status()
            audio_bytes = dl.content
        else:
            raise RuntimeError(f"Unexpected VoiceFinder JSON response: {str(data)[:240]}")
    else:
        audio_bytes = resp.content

    if len(audio_bytes) < 256:
        raise RuntimeError("VoiceFinder returned an empty audio stream.")

    out_path = VOICEOVER_ROOT / f"vo_{uuid4().hex[:10]}.{ext}"
    out_path.write_bytes(audio_bytes)

    from backend.services.shorts import _probe_duration
    dur = 0.0
    try:
        dur = round(float(_probe_duration(out_path)), 2)
    except Exception:
        logger.debug("Could not probe generated VoiceFinder audio duration")

    creator_store.record_llm_usage("voicefinder", "voyager-1", "tts", "voicefinder_tts", int((time.monotonic() - t0) * 1000), ok=True)

    cache_path = str(out_path)
    if use_cache:
        try:
            saved = tts_cache.put_cached_audio(cache_key, resolved_id, audio_bytes, ext=ext, duration_s=dur)
            cache_path = saved["abs_path"]
        except Exception as exc:
            logger.debug("TTS cache store skipped (%s)", type(exc).__name__)

    rel = out_path.relative_to(MEDIA_ROOT).as_posix()
    return {
        "voice_id": resolved_id,
        "voice_name": voice_name,
        "duration": dur,
        "path": rel,
        "abs_path": str(out_path),
        "cache_path": cache_path,
        "cache_key": cache_key,
        "cache_hit": False,
        "url": f"/media/{rel}",
    }
