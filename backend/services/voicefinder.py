"""VoiceFinder Voyager-1 + Local $0 Kokoro-ONNX text-to-speech router for Kiln Studio."""
from __future__ import annotations

import base64
import time
from pathlib import Path
from uuid import uuid4

import requests

from backend.config.settings import settings
from backend.services import kokoro_tts
from backend.utils.logging_config import logger


MEDIA_ROOT = settings.DATA_DIR / "kiln_media"
VOICEOVER_ROOT = MEDIA_ROOT / "voiceovers"
BERNARD_VOICE_ID = "0e081502-1f00-480b-8ef4-54d3cd728add"
_VOICES_CACHE: tuple[float, list[dict]] | None = None
_VOICEFINDER_COOLDOWN_UNTIL: float = 0.0


def _headers() -> dict[str, str]:
    key = (settings.VOICEFINDER_API_KEY or "").strip()
    if not key:
        raise ValueError("VoiceFinder API key is missing. Set VOICEFINDER_API_KEY in .env.")
    return {"x-api-key": key}


def _should_use_local_only() -> bool:
    if getattr(settings, "TTS_PROVIDER", "auto") == "kokoro":
        return True
    if not (settings.VOICEFINDER_API_KEY or "").strip():
        return True
    return time.monotonic() < _VOICEFINDER_COOLDOWN_UNTIL


def _is_credit_or_auth_error(status_code: int, detail: str = "") -> bool:
    if status_code in {401, 402, 403, 429}:
        return True
    low = (detail or "").lower()
    return any(tok in low for tok in ("credit", "quota", "insufficient", "limit", "balance", "unauthorized", "payment"))


def fetch_catalog(force_refresh: bool = False) -> list[dict]:
    """Fetch combined catalog: local $0 Kokoro-ONNX voices + VoiceFinder catalog (graceful fallback)."""
    global _VOICES_CACHE, _VOICEFINDER_COOLDOWN_UNTIL
    now = time.monotonic()
    if not force_refresh and _VOICES_CACHE and now - _VOICES_CACHE[0] < 600:
        return _VOICES_CACHE[1]

    kokoro_entries = kokoro_tts.list_kokoro_voices()
    vf_entries: list[dict] = []
    vf_ok = False

    if not _should_use_local_only():
        try:
            url = f"{settings.VOICEFINDER_BASE_URL}/v1/voices"
            resp = requests.get(url, headers=_headers(), timeout=15)
            if resp.status_code < 400:
                payload = resp.json()
                raw = payload.get("voices", payload) if isinstance(payload, dict) else payload
                if isinstance(raw, list):
                    for item in raw:
                        vid = str(item.get("voice_id") or "").strip()
                        name = str(item.get("name") or "").strip()
                        if not vid or not name:
                            continue
                        labels = item.get("labels") or {}
                        vf_entries.append({
                            "voice_id": vid,
                            "name": name,
                            "language": str(item.get("language") or labels.get("language") or ""),
                            "gender": str(item.get("gender") or labels.get("gender") or ""),
                            "accent": str(labels.get("accent") or ""),
                            "use_case": str(labels.get("use_case") or ""),
                            "descriptive": str(labels.get("descriptive") or ""),
                            "preview_url": str(item.get("preview_url") or ""),
                            "provider": "voicefinder",
                        })
                    vf_ok = bool(vf_entries)
            elif _is_credit_or_auth_error(resp.status_code, resp.text):
                _VOICEFINDER_COOLDOWN_UNTIL = now + 300
                logger.warning("VoiceFinder unavailable (%s); prioritizing $0 Kokoro local voices", resp.status_code)
        except Exception as exc:
            logger.debug("VoiceFinder catalog skipped (%s); serving local Kokoro catalog", type(exc).__name__)

    vf_entries.sort(
        key=lambda v: (
            0 if v["voice_id"] == BERNARD_VOICE_ID or v["name"].casefold() == "bernard" else 1,
            v["name"].casefold(),
        )
    )
    # Put local $0 Kokoro first whenever VoiceFinder is unconfigured/exhausted, otherwise promote after top VF pick.
    if vf_ok:
        combined = vf_entries[:3] + kokoro_entries + vf_entries[3:]
    else:
        combined = kokoro_entries + vf_entries

    _VOICES_CACHE = (now, combined)
    return combined


def list_voices(query: str = "", limit: int = 40) -> list[dict]:
    """Return matching Kokoro + VoiceFinder voices."""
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
    """Resolve a Kokoro voice, VoiceFinder UUID, or voice name."""
    raw = (voice_or_name or "").strip()
    if kokoro_tts.is_kokoro_voice(raw):
        pub_id, _, disp = kokoro_tts.resolve_kokoro_voice(raw)
        return (pub_id, disp)

    if not raw or raw.casefold() == "bernard":
        if getattr(settings, "TTS_PROVIDER", "auto") == "kokoro" or not (settings.VOICEFINDER_API_KEY or "").strip():
            pub_id, _, disp = kokoro_tts.resolve_kokoro_voice(kokoro_tts.DEFAULT_KOKORO_VOICE_ID)
            return (pub_id, disp)
        return (settings.VOICEFINDER_DEFAULT_VOICE_ID or BERNARD_VOICE_ID, "Bernard")

    try:
        voices = fetch_catalog()
    except Exception:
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
    """Generate speech via VoiceFinder Voyager-1 or local $0 Kokoro-ONNX (with automatic fallback)."""
    global _VOICEFINDER_COOLDOWN_UNTIL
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
                "provider": "kokoro" if kokoro_tts.is_kokoro_voice(resolved_id) else "voicefinder",
                "url": f"/media/{rel}",
            }

    t0 = time.monotonic()
    local_only = _should_use_local_only()
    use_kokoro = kokoro_tts.is_kokoro_voice(resolved_id) or local_only
    provider = "kokoro"
    fallback_used = local_only and not kokoro_tts.is_kokoro_voice(resolved_id)
    audio_bytes = b""

    if not use_kokoro:
        try:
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
            resp = requests.post(
                endpoint,
                headers={**_headers(), "Content-Type": "application/json"},
                json=body,
                timeout=45,
            )
            if resp.status_code >= 400:
                creator_store.record_llm_usage(
                    "voicefinder", "voyager-1", "tts", "voicefinder_tts",
                    int((time.monotonic() - t0) * 1000), ok=False, error=resp.text[:240],
                )
                if _is_credit_or_auth_error(resp.status_code, resp.text):
                    _VOICEFINDER_COOLDOWN_UNTIL = time.monotonic() + 300
                raise RuntimeError(f"VoiceFinder TTS failed ({resp.status_code}): {resp.text[:200]}")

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
                    raise RuntimeError(f"Unexpected VoiceFinder JSON response: {str(data)[:200]}")
            else:
                audio_bytes = resp.content

            if len(audio_bytes) < 256:
                raise RuntimeError("VoiceFinder returned an empty audio stream.")
            provider = "voicefinder"
        except Exception as exc:
            logger.warning("VoiceFinder TTS unavailable (%s); auto-falling back to local Kokoro-ONNX", exc)
            use_kokoro = True
            fallback_used = True

    if use_kokoro:
        target_kokoro = resolved_id if kokoro_tts.is_kokoro_voice(resolved_id) else kokoro_tts.DEFAULT_KOKORO_VOICE_ID
        audio_bytes, k_id, k_name = kokoro_tts.synthesize_kokoro_bytes(
            clean_text,
            voice_or_name=target_kokoro,
            speed=norm_speed,
            output_format=ext,
        )
        resolved_id = k_id
        voice_name = f"{k_name} (Fallback)" if fallback_used else k_name
        provider = "kokoro"
        cache_key = tts_cache.make_cache_key(clean_text, resolved_id, norm_speed, norm_stability, ext)

    out_path = VOICEOVER_ROOT / f"vo_{uuid4().hex[:10]}.{ext}"
    out_path.write_bytes(audio_bytes)

    from backend.services.shorts import _probe_duration
    dur = 0.0
    try:
        dur = round(float(_probe_duration(out_path)), 2)
    except Exception:
        logger.debug("Could not probe generated TTS audio duration")

    creator_store.record_llm_usage(
        provider,
        "kokoro-v1.0" if provider == "kokoro" else "voyager-1",
        "tts",
        f"{provider}_tts",
        int((time.monotonic() - t0) * 1000),
        ok=True,
    )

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
        "provider": provider,
        "fallback": fallback_used,
        "url": f"/media/{rel}",
    }
