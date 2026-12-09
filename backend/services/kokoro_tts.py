"""Local offline $0 Apache-2.0 text-to-speech engine powered by Kokoro-ONNX."""
from __future__ import annotations

import re
import subprocess
import tempfile
import threading
import urllib.request
import wave
from pathlib import Path
from typing import Any

import numpy as np

from backend.config.settings import settings
from backend.utils.logging_config import logger
from backend.utils.subprocess_utils import windows_no_window_kwargs


KOKORO_MODEL_URL = (
    "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.fp16.onnx"
)
KOKORO_VOICES_URL = (
    "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin"
)
DEFAULT_KOKORO_VOICE_ID = "kokoro:bm_george"

_STAGE_TAG_RE = re.compile(r"\[[a-zA-Z0-9 _-]{2,28}\]")
_DEVANAGARI_RE = re.compile(r"[\u0900-\u097f]")

_KOKORO_CATALOG: list[dict[str, str]] = [
    {
        "voice_id": "kokoro:bm_george",
        "kokoro_name": "bm_george",
        "name": "Kokoro George ($0 Local · Bernard Style)",
        "language": "en-gb",
        "gender": "male",
        "accent": "British · Warm",
        "use_case": "narration",
        "descriptive": "warm deep storytelling",
    },
    {
        "voice_id": "kokoro:am_michael",
        "kokoro_name": "am_michael",
        "name": "Kokoro Michael ($0 Local)",
        "language": "en-us",
        "gender": "male",
        "accent": "American",
        "use_case": "explainer",
        "descriptive": "confident conversational male",
    },
    {
        "voice_id": "kokoro:bm_daniel",
        "kokoro_name": "bm_daniel",
        "name": "Kokoro Daniel ($0 Local)",
        "language": "en-gb",
        "gender": "male",
        "accent": "British",
        "use_case": "documentary",
        "descriptive": "crisp documentary narrator",
    },
    {
        "voice_id": "kokoro:am_adam",
        "kokoro_name": "am_adam",
        "name": "Kokoro Adam ($0 Local)",
        "language": "en-us",
        "gender": "male",
        "accent": "American",
        "use_case": "shorts",
        "descriptive": "bold crisp creator",
    },
    {
        "voice_id": "kokoro:am_fenrir",
        "kokoro_name": "am_fenrir",
        "name": "Kokoro Fenrir ($0 Local)",
        "language": "en-us",
        "gender": "male",
        "accent": "American",
        "use_case": "dramatic",
        "descriptive": "energetic punchy",
    },
    {
        "voice_id": "kokoro:af_heart",
        "kokoro_name": "af_heart",
        "name": "Kokoro Heart ($0 Local)",
        "language": "en-us",
        "gender": "female",
        "accent": "American",
        "use_case": "storytelling",
        "descriptive": "warm expressive host",
    },
    {
        "voice_id": "kokoro:af_bella",
        "kokoro_name": "af_bella",
        "name": "Kokoro Bella ($0 Local)",
        "language": "en-us",
        "gender": "female",
        "accent": "American",
        "use_case": "social",
        "descriptive": "bright fast-paced host",
    },
    {
        "voice_id": "kokoro:bf_emma",
        "kokoro_name": "bf_emma",
        "name": "Kokoro Emma ($0 Local)",
        "language": "en-gb",
        "gender": "female",
        "accent": "British",
        "use_case": "educator",
        "descriptive": "clean articulate tutor",
    },
    {
        "voice_id": "kokoro:hm_omega",
        "kokoro_name": "hm_omega",
        "name": "Kokoro Omega ($0 Local Hindi)",
        "language": "hi",
        "gender": "male",
        "accent": "Hindi",
        "use_case": "narration",
        "descriptive": "hindi male narration",
    },
    {
        "voice_id": "kokoro:hf_alpha",
        "kokoro_name": "hf_alpha",
        "name": "Kokoro Alpha ($0 Local Hindi)",
        "language": "hi",
        "gender": "female",
        "accent": "Hindi",
        "use_case": "narration",
        "descriptive": "hindi female narration",
    },
]

_ENGINE_LOCK = threading.Lock()
_ENGINE_INSTANCE: Any = None


def kokoro_model_dir() -> Path:
    return settings.DATA_DIR / "models" / "kokoro"


def _resolve_model_paths() -> tuple[Path, Path]:
    custom_m = Path(settings.KOKORO_MODEL_PATH) if getattr(settings, "KOKORO_MODEL_PATH", "") else None
    custom_v = Path(settings.KOKORO_VOICES_PATH) if getattr(settings, "KOKORO_VOICES_PATH", "") else None
    base = kokoro_model_dir()
    model_path = custom_m if (custom_m and custom_m.is_file()) else (base / "kokoro-v1.0.fp16.onnx")
    if not model_path.is_file() and (base / "kokoro-v1.0.int8.onnx").is_file():
        model_path = base / "kokoro-v1.0.int8.onnx"
    if not model_path.is_file() and (base / "kokoro-v1.0.onnx").is_file():
        model_path = base / "kokoro-v1.0.onnx"
    voices_path = custom_v if (custom_v and custom_v.is_file()) else (base / "voices-v1.0.bin")
    return model_path, voices_path


def _ensure_model_files() -> tuple[Path, Path]:
    model_path, voices_path = _resolve_model_paths()
    model_path.parent.mkdir(parents=True, exist_ok=True)
    for target, url in ((model_path, KOKORO_MODEL_URL), (voices_path, KOKORO_VOICES_URL)):
        if target.is_file() and target.stat().st_size > 100_000:
            continue
        logger.info("Downloading Kokoro-ONNX model asset %s ...", target.name)
        tmp = target.with_suffix(target.suffix + ".part")
        urllib.request.urlretrieve(url, tmp)
        tmp.replace(target)
    return model_path, voices_path


def _get_engine():
    global _ENGINE_INSTANCE
    with _ENGINE_LOCK:
        if _ENGINE_INSTANCE is not None:
            return _ENGINE_INSTANCE
        from kokoro_onnx import Kokoro

        model_path, voices_path = _ensure_model_files()
        _ENGINE_INSTANCE = Kokoro(str(model_path), str(voices_path))
        return _ENGINE_INSTANCE


def is_kokoro_voice(voice_or_name: str = "") -> bool:
    raw = (voice_or_name or "").strip().casefold()
    if not raw:
        return False
    if raw.startswith("kokoro:"):
        return True
    return any(v["kokoro_name"] == raw or v["name"].casefold() == raw for v in _KOKORO_CATALOG)


def resolve_kokoro_voice(voice_or_name: str = "") -> tuple[str, str, str]:
    """Return (public_id, kokoro_speaker_name, display_name)."""
    raw = (voice_or_name or "").strip()
    low = raw.casefold()
    if low.startswith("kokoro:"):
        low = low.split(":", 1)[1].strip()
    for v in _KOKORO_CATALOG:
        if low in {v["kokoro_name"], v["voice_id"].casefold(), v["name"].casefold()}:
            return (v["voice_id"], v["kokoro_name"], v["name"])
    for v in _KOKORO_CATALOG:
        if low and low in v["name"].casefold():
            return (v["voice_id"], v["kokoro_name"], v["name"])
    default = _KOKORO_CATALOG[0]
    return (default["voice_id"], default["kokoro_name"], default["name"])


def list_kokoro_voices() -> list[dict[str, str]]:
    """Return normalized voice metadata entries matching the VoiceFinder catalog schema."""
    return [
        {
            "voice_id": v["voice_id"],
            "name": v["name"],
            "language": v["language"],
            "gender": v["gender"],
            "accent": v["accent"],
            "use_case": v["use_case"],
            "descriptive": v["descriptive"],
            "preview_url": "",
            "provider": "kokoro",
        }
        for v in _KOKORO_CATALOG
    ]


def _pick_lang(text: str, kokoro_name: str) -> str:
    if kokoro_name.startswith("h") or _DEVANAGARI_RE.search(text):
        return "hi"
    if kokoro_name.startswith("b"):
        return "en-gb"
    return "en-us"


def _strip_stage_directions(text: str) -> str:
    cleaned = _STAGE_TAG_RE.sub(" ", text or "")
    cleaned = cleaned.replace("—", ", ").replace("–", ", ")
    return re.sub(r"\s+", " ", cleaned).strip()


def synthesize_kokoro_bytes(
    text: str,
    *,
    voice_or_name: str = DEFAULT_KOKORO_VOICE_ID,
    speed: float = 1.0,
    output_format: str = "mp3",
) -> tuple[bytes, str, str]:
    """Synthesize speech locally via Kokoro-ONNX and return (audio_bytes, voice_id, display_name)."""
    spoken = _strip_stage_directions(text)
    if not spoken:
        spoken = "Here is the update."

    pub_id, spk_name, disp_name = resolve_kokoro_voice(voice_or_name)
    norm_speed = max(0.7, min(1.3, float(speed)))
    lang = _pick_lang(spoken, spk_name)

    engine = _get_engine()
    try:
        samples, sample_rate = engine.create(spoken, voice=spk_name, speed=norm_speed, lang=lang)
    except Exception:
        # Fallback cleanly to default English US/GB voice if a specific voice/lang combo errors
        samples, sample_rate = engine.create(spoken, voice="bm_george", speed=norm_speed, lang="en-gb")
        pub_id, disp_name = DEFAULT_KOKORO_VOICE_ID, _KOKORO_CATALOG[0]["name"]

    arr = np.asarray(samples, dtype=np.float32)
    pcm = (np.clip(arr, -1.0, 1.0) * 32767.0).astype("<i2").tobytes()

    with tempfile.TemporaryDirectory(prefix="kiln_kokoro_") as tmp:
        wav_p = Path(tmp) / "raw.wav"
        with wave.open(str(wav_p), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(int(sample_rate or 24000))
            wf.writeframes(pcm)

        if output_format == "wav":
            return wav_p.read_bytes(), pub_id, disp_name

        mp3_p = Path(tmp) / "out.mp3"
        subprocess.run(
            [
                "ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-y",
                "-i", str(wav_p),
                "-ar", "44100", "-ac", "1", "-c:a", "libmp3lame", "-q:a", "3",
                str(mp3_p),
            ],
            check=True,
            capture_output=True,
            timeout=60,
            **windows_no_window_kwargs(),
        )
        return mp3_p.read_bytes(), pub_id, disp_name
