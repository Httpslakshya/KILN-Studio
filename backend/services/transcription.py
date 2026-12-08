"""Shared, quality-gated transcription with Groq and serialized local fallback."""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import tempfile
import threading
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable

from backend.config.settings import settings
from backend.utils.logging_config import logger
from backend.utils.subprocess_utils import windows_no_window_kwargs

Progress = Callable[[str, int, str], None]
_LOCAL_LOCK = threading.Lock()
_MODEL_CACHE: dict[tuple[str, str, str], object] = {}
_WORD_RE = re.compile(r"[^\W_]+(?:['’][^\W_]+)*", re.UNICODE)
_CHUNK_SECONDS = 600
_GROQ_FREE_FILE_LIMIT = 25 * 1024 * 1024
_HINGLISH_WHISPER_PROMPT = "Haan bhai, aaj hum AI, tech, aur career ke baare mein baat karenge."
_HALLUCINATION_RE = re.compile(
    r"(?:dhe?vanagari\s+script|romanized\s+(?:hinglish|english)|latin\s+letters\s+only|"
    r"this\s+method\s+is\s+used\s+to\s+practice|transcribe\s+hindi\s+or\s+mixed)",
    re.IGNORECASE,
)


@dataclass
class TranscriptResult:
    text: str
    segments: list[dict]
    provider: str
    mean_avg_logprob: float | None
    word_count: int
    from_cache: bool = False


class TranscriptQualityError(RuntimeError):
    """Transcript was too short or too uncertain to send to an LLM."""


def validate_transcript(text: str, mean_avg_logprob: float | None = None) -> int:
    words = len(_WORD_RE.findall(text or ""))
    min_words = max(1, int(settings.TRANSCRIBE_MIN_WORDS))
    min_logprob = float(settings.TRANSCRIBE_MIN_AVG_LOGPROB)
    problems = []
    if words < min_words:
        problems.append(f"only {words} words; at least {min_words} are required")
    if mean_avg_logprob is not None and mean_avg_logprob < min_logprob:
        problems.append(f"mean avg_logprob {mean_avg_logprob:.2f} is below {min_logprob:.2f}")
    if problems:
        raise TranscriptQualityError(
            "Transcript is unreliable (" + "; ".join(problems) + "). "
            "Send the video file or paste a transcript. Kiln did not send this transcript to the model."
        )
    return words


def _file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _cache_path(digest: str) -> Path:
    root = settings.DATA_DIR / "transcription-cache"
    root.mkdir(parents=True, exist_ok=True)
    return root / f"{digest}.v2.json"


def _read_cache(path: Path) -> TranscriptResult | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        result = TranscriptResult(**data)
        validate_transcript(result.text, result.mean_avg_logprob)
        result.from_cache = True
        return result
    except (OSError, ValueError, TypeError, json.JSONDecodeError, TranscriptQualityError):
        return None


def _write_cache(path: Path, result: TranscriptResult) -> None:
    temp = path.with_suffix(f".{threading.get_ident()}.tmp")
    temp.write_text(json.dumps(asdict(result), ensure_ascii=False), encoding="utf-8")
    temp.replace(path)


def _attr(obj, name: str, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _is_whisper_hallucination(text: str, avg_logprob: float | None = None) -> bool:
    cleaned = " ".join((text or "").split())
    if not cleaned:
        return True
    if _HALLUCINATION_RE.search(cleaned):
        return True
    if avg_logprob is not None and avg_logprob < -1.35 and len(cleaned.split()) <= 6:
        return True
    return False


def _split_long_segment_with_words(segment: dict, max_span_s: float = 6.5, max_words: int = 14) -> list[dict]:
    """Split long Whisper segments into crisp 2-6s sub-segments using word timestamps."""
    words = segment.get("words") or []
    s0 = float(segment.get("start", 0.0))
    s1 = float(segment.get("end", 0.0))
    if not words or (s1 - s0 <= max_span_s and len(words) <= max_words):
        return [segment]

    sub_segments: list[dict] = []
    bucket: list[dict] = []
    for idx, w in enumerate(words):
        bucket.append(w)
        b_start = float(bucket[0]["start"])
        b_end = float(bucket[-1]["end"])
        w_text = str(w.get("word", "")).strip()
        next_gap = (float(words[idx + 1]["start"]) - b_end) if idx + 1 < len(words) else 0.0
        sentence_end = bool(w_text) and w_text[-1] in ".!?"
        should_flush = (
            idx == len(words) - 1
            or (sentence_end and len(bucket) >= 4)
            or (next_gap >= 0.42 and len(bucket) >= 3)
            or len(bucket) >= max_words
            or (b_end - b_start >= max_span_s and len(bucket) >= 3)
        )
        if should_flush:
            txt = " ".join(str(item.get("word", "")).strip() for item in bucket).strip()
            if txt:
                sub = {
                    "start": round(b_start, 3),
                    "end": round(max(b_start + 0.1, b_end), 3),
                    "text": txt,
                    "words": bucket,
                }
                if "avg_logprob" in segment:
                    sub["avg_logprob"] = segment["avg_logprob"]
                sub_segments.append(sub)
            bucket = []
    return sub_segments or [segment]


def _attach_words_to_segments(segments: list[dict], chunk_words: list[dict]) -> list[dict]:
    """Attach chunk-level word timestamps onto their enclosing segments and split overly long blocks."""
    if not segments:
        return []
    if not chunk_words:
        return segments
    w_idx = 0
    n_words = len(chunk_words)
    enriched: list[dict] = []
    for seg in segments:
        s_start = float(seg["start"])
        s_end = float(seg["end"])
        while w_idx < n_words and ((float(chunk_words[w_idx]["start"]) + float(chunk_words[w_idx]["end"])) * 0.5) < s_start - 0.15:
            w_idx += 1
        seg_words: list[dict] = []
        cursor = w_idx
        while cursor < n_words:
            w = chunk_words[cursor]
            mid = (float(w["start"]) + float(w["end"])) * 0.5
            if mid <= s_end + 0.15:
                seg_words.append(w)
                cursor += 1
            else:
                break
        w_idx = cursor
        item = dict(seg)
        if seg_words:
            item["words"] = seg_words
        enriched.extend(_split_long_segment_with_words(item))
    return enriched


def _groq_transcribe(path: Path, require_timestamps: bool,
                     progress_callback: Progress | None) -> TranscriptResult:
    groq_keys = settings.groq_keys
    if not groq_keys:
        raise RuntimeError("GROQ_API_KEY is not configured")
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("FFmpeg is unavailable for Groq audio preparation")
    try:
        from openai import OpenAI
    except ImportError as exc:
        raise RuntimeError("The OpenAI-compatible Groq client is not installed") from exc

    with tempfile.TemporaryDirectory(prefix="kiln_transcribe_groq_") as temp_dir:
        chunk_pattern = str(Path(temp_dir) / "chunk_%03d.mp3")
        command = [
            ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(path),
            "-map", "0:a:0", "-vn", "-ar", "16000", "-ac", "1",
            "-c:a", "libmp3lame", "-b:a", "48k", "-f", "segment",
            "-segment_time", str(_CHUNK_SECONDS), "-reset_timestamps", "1", chunk_pattern,
        ]
        if progress_callback:
            progress_callback("audio_extract", 5, "Extracting 16 kHz mono MP3 audio")
        try:
            subprocess.run(command, capture_output=True, timeout=1200, check=True, **windows_no_window_kwargs())
        except (OSError, subprocess.SubprocessError) as exc:
            raise RuntimeError(f"FFmpeg audio preparation failed ({type(exc).__name__})") from exc

        chunks = sorted(Path(temp_dir).glob("chunk_*.mp3"))
        if not chunks:
            raise RuntimeError("FFmpeg did not produce audio chunks")
        all_segments = []
        texts = []
        logprobs = []
        offset = 0.0
        for index, chunk in enumerate(chunks):
            size = chunk.stat().st_size
            if size > _GROQ_FREE_FILE_LIMIT:
                raise RuntimeError("Prepared audio chunk exceeds Groq's 25 MB Free-tier limit")
            if progress_callback:
                progress = 10 + int(22 * index / max(1, len(chunks)))
                progress_callback("transcribing", progress,
                                  f"Transcribing Groq audio chunk {index + 1} of {len(chunks)}")
            response = None
            last_error = None
            for key in groq_keys:
                client = OpenAI(api_key=key, base_url="https://api.groq.com/openai/v1",
                                timeout=180.0, max_retries=0)
                for granularities in (["word", "segment"], ["segment"]):
                    try:
                        with chunk.open("rb") as audio:
                            response = client.audio.transcriptions.create(
                                file=(chunk.name, audio), model=settings.TRANSCRIBE_MODEL,
                                response_format="verbose_json", timestamp_granularities=granularities,
                                temperature=0,
                                prompt=_HINGLISH_WHISPER_PROMPT,
                            )
                        break
                    except Exception as exc:
                        last_error = exc
                        if "timestamp_granularities" in str(exc).lower() and granularities == ["word", "segment"]:
                            continue
                        break
                if response is not None:
                    break
            if response is None:
                # Provider exception may include request details. Log only its type.
                raise RuntimeError(f"Groq transcription failed ({type(last_error).__name__})") from last_error

            response_segments = _attr(response, "segments", []) or []
            if require_timestamps and not response_segments:
                raise RuntimeError("Groq returned no segment timestamps; trying local Whisper")

            raw_words = _attr(response, "words", []) or []
            chunk_words: list[dict] = []
            for w in raw_words:
                w_text = str(_attr(w, "word", "") or "").strip()
                if not w_text:
                    continue
                try:
                    w_start = float(_attr(w, "start", 0.0)) + offset
                    w_end = max(w_start + 0.03, float(_attr(w, "end", 0.0)) + offset)
                except (TypeError, ValueError):
                    continue
                chunk_words.append({"word": w_text, "start": round(w_start, 3), "end": round(w_end, 3)})

            chunk_segments: list[dict] = []
            for item in response_segments:
                segment_text = str(_attr(item, "text", "") or "").strip()
                try:
                    start = float(_attr(item, "start", 0.0)) + offset
                    end = float(_attr(item, "end", 0.0)) + offset
                except (TypeError, ValueError):
                    continue
                avg_logprob_raw = _attr(item, "avg_logprob")
                avg_lp = None
                if avg_logprob_raw is not None:
                    try:
                        avg_lp = float(avg_logprob_raw)
                    except (TypeError, ValueError):
                        avg_lp = None
                if _is_whisper_hallucination(segment_text, avg_lp):
                    continue
                segment: dict = {"start": start, "end": end, "text": segment_text}
                if avg_lp is not None:
                    segment["avg_logprob"] = avg_lp
                    logprobs.append(avg_lp)
                chunk_segments.append(segment)

            chunk_segments = _attach_words_to_segments(chunk_segments, chunk_words)
            all_segments.extend(chunk_segments)
            chunk_text = " ".join(s["text"] for s in chunk_segments).strip() or str(_attr(response, "text", "") or "").strip()
            if chunk_text and not _is_whisper_hallucination(chunk_text):
                texts.append(chunk_text)
            offset += _audio_duration(chunk) or _CHUNK_SECONDS

        text = " ".join(texts).strip()
        if not text:
            text = " ".join(segment["text"] for segment in all_segments).strip()
        mean_logprob = sum(logprobs) / len(logprobs) if logprobs else None
        words = validate_transcript(text, mean_logprob)
        return TranscriptResult(text, all_segments, "groq", mean_logprob, words)


def _audio_duration(path: Path) -> float | None:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return None
    try:
        result = subprocess.run(
            [ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
            capture_output=True, text=True, timeout=20, check=True, **windows_no_window_kwargs(),
        )
        return float(result.stdout.strip())
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _add_cuda_dll_paths() -> None:
    import os
    import sys
    if not hasattr(os, "add_dll_directory"):
        return
    nvidia_root = Path(sys.prefix) / "Lib" / "site-packages" / "nvidia"
    if not nvidia_root.is_dir():
        return
    for dll_dir in nvidia_root.glob("*/bin"):
        if dll_dir.is_dir():
            try:
                os.add_dll_directory(str(dll_dir))
            except OSError:
                pass


def _load_local_model(model_name: str, device: str, compute_type: str):
    import os
    key = (model_name, device, compute_type)
    if key not in _MODEL_CACHE:
        _add_cuda_dll_paths()
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:
            raise RuntimeError("Local transcription requires faster-whisper") from exc
        kwargs = {"device": device, "compute_type": compute_type}
        if device == "cpu":
            kwargs["cpu_threads"] = min(8, os.cpu_count() or 4)
        _MODEL_CACHE[key] = WhisperModel(model_name, **kwargs)
    return _MODEL_CACHE[key]


def _local_once(path: Path, model_name: str, device: str, compute_type: str,
                progress_callback: Progress | None) -> TranscriptResult:
    try:
        import av
        av_major = int(av.__version__.split(".", 1)[0])
        if av_major >= 19 and not getattr(av.open, "_kiln_pyav19_compat", False):
            original_open = av.open

            def pyav19_compatible_open(*args, **kwargs):
                kwargs.pop("metadata_errors", None)
                return original_open(*args, **kwargs)

            pyav19_compatible_open._kiln_pyav19_compat = True
            av.open = pyav19_compatible_open
    except (ImportError, AttributeError, ValueError):
        pass
    model = _load_local_model(model_name, device, compute_type)
    ffmpeg = shutil.which("ffmpeg")
    temp_ctx = None
    audio_source = path
    if ffmpeg and path.suffix.lower() != ".wav":
        temp_ctx = tempfile.TemporaryDirectory(prefix="kiln_local_wav_")
        wav_path = Path(temp_ctx.name) / "audio_16k.wav"
        try:
            subprocess.run(
                [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(path),
                 "-vn", "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", str(wav_path)],
                capture_output=True, timeout=300, check=True, **windows_no_window_kwargs(),
            )
            if wav_path.is_file() and wav_path.stat().st_size > 0:
                audio_source = wav_path
        except (OSError, subprocess.SubprocessError):
            pass
    try:
        raw_segments, info = model.transcribe(
            str(audio_source),
            beam_size=3,
            word_timestamps=True,
            condition_on_previous_text=False,
            vad_filter=True,
            initial_prompt=_HINGLISH_WHISPER_PROMPT,
        )
        duration = float(getattr(info, "duration", 0) or 0)
        segments = []
        last_progress = 8
        for segment in raw_segments:
            segment_text = str(segment.text).strip()
            avg_logprob = getattr(segment, "avg_logprob", None)
            avg_lp = float(avg_logprob) if avg_logprob is not None else None
            if _is_whisper_hallucination(segment_text, avg_lp):
                continue
            item: dict = {"start": float(segment.start), "end": float(segment.end), "text": segment_text}
            if avg_lp is not None:
                item["avg_logprob"] = avg_lp
            raw_words = getattr(segment, "words", None) or []
            seg_words = []
            for w in raw_words:
                w_txt = str(getattr(w, "word", "") or "").strip()
                if not w_txt:
                    continue
                ws = float(getattr(w, "start", item["start"]))
                we = max(ws + 0.03, float(getattr(w, "end", item["end"])))
                seg_words.append({"word": w_txt, "start": round(ws, 3), "end": round(we, 3)})
            if seg_words:
                item["words"] = seg_words
            segments.extend(_split_long_segment_with_words(item))
            if progress_callback and duration > 0:
                percent = min(34, 10 + int(max(0.0, float(segment.end) / duration) * 24))
                if percent >= last_progress + 2:
                    progress_callback("transcribing", percent,
                                      f"Local Whisper transcribed {min(float(segment.end), duration):.0f}/{duration:.0f} seconds")
                    last_progress = percent
    finally:
        if temp_ctx is not None:
            temp_ctx.cleanup()
    text = " ".join(segment["text"] for segment in segments).strip()
    logs = [segment["avg_logprob"] for segment in segments if "avg_logprob" in segment]
    mean_logprob = sum(logs) / len(logs) if logs else None
    words = validate_transcript(text, mean_logprob)
    return TranscriptResult(text, segments, f"local-{device}", mean_logprob, words)


def _local_transcribe(path: Path, progress_callback: Progress | None) -> TranscriptResult:
    model_name = settings.TRANSCRIBE_LOCAL_MODEL
    preferred_device = settings.TRANSCRIBE_DEVICE or "cuda"
    if settings.TRANSCRIBE_COMPUTE_TYPE:
        preferred_compute = settings.TRANSCRIBE_COMPUTE_TYPE
    else:
        preferred_compute = "int8_float16" if preferred_device == "cuda" else "int8"
    with _LOCAL_LOCK:
        if progress_callback:
            progress_callback("transcribing", 9, f"Loading local Whisper {model_name} on {preferred_device}")
        try:
            return _local_once(path, model_name, preferred_device, preferred_compute, progress_callback)
        except TranscriptQualityError:
            raise
        except Exception as exc:
            if preferred_device != "cuda":
                raise
            cpu_model = "base" if model_name in {"small", "medium", "large", "large-v2", "large-v3"} else model_name
            logger.warning("Local CUDA transcription failed (%s); retrying CPU int8 (%s)", type(exc).__name__, cpu_model)
            _MODEL_CACHE.pop((model_name, preferred_device, preferred_compute), None)
            if progress_callback:
                progress_callback("transcribing", 10, f"CUDA Whisper unavailable; retrying with fast CPU int8 ({cpu_model})")
            return _local_once(path, cpu_model, "cpu", "int8", progress_callback)


def _cuda_available() -> bool:
    try:
        import ctranslate2
        return ctranslate2.get_cuda_device_count() > 0
    except (ImportError, RuntimeError):
        return False


def transcribe_file(path: str | Path, *, require_timestamps: bool = False,
                    progress_callback: Progress | None = None,
                    provider_order: str | None = None) -> TranscriptResult:
    source = Path(path)
    if not source.is_file():
        raise FileNotFoundError("Transcription source file was not found")
    digest = _file_hash(source)
    cache_file = _cache_path(digest)
    configured_order = provider_order or settings.TRANSCRIBE_ORDER
    order = [name.strip().lower() for name in configured_order.split(",") if name.strip()]
    from backend.services.hinglish import (
        HAS_DEVANAGARI_RE,
        ensure_hinglish_text,
        polish_transcript_segments,
    )

    cached = _read_cache(cache_file)
    if cached and (not require_timestamps or any(s.get("end", 0) > s.get("start", 0) for s in cached.segments)):
        if HAS_DEVANAGARI_RE.search(cached.text or "") or any(HAS_DEVANAGARI_RE.search(str(s.get("text", ""))) for s in cached.segments):
            cached.segments = polish_transcript_segments(cached.segments)
            cached.text = " ".join(s.get("text", "") for s in cached.segments).strip() or ensure_hinglish_text(cached.text)
            _write_cache(cache_file, cached)
        logger.info("Transcription provider cache(%s) handled file hash %s", cached.provider, digest[:12])
        if progress_callback:
            progress_callback("transcribing", 34, f"Using cached {cached.provider} transcript")
        return cached

    errors = []
    for provider in order:
        try:
            if provider == "groq":
                if not settings.GROQ_API_KEY:
                    errors.append("groq:not_configured")
                    continue
                result = _groq_transcribe(source, require_timestamps, progress_callback)
            elif provider == "local":
                result = _local_transcribe(source, progress_callback)
            else:
                errors.append(f"{provider}:unsupported")
                continue
            if progress_callback:
                progress_callback("transcribing", 33, "Polishing Hinglish & English captions")
            result.segments = polish_transcript_segments(result.segments)
            result.text = " ".join(s.get("text", "") for s in result.segments).strip() or ensure_hinglish_text(result.text)
            result.word_count = validate_transcript(result.text, result.mean_avg_logprob)
            _write_cache(cache_file, result)
            logger.info("Transcription provider %s handled file hash %s (%s words)",
                        result.provider, digest[:12], result.word_count)
            return result
        except TranscriptQualityError:
            raise
        except Exception as exc:
            errors.append(f"{provider}:{type(exc).__name__}")
            logger.warning("Transcription provider %s failed (%s); trying next provider",
                           provider, type(exc).__name__)

    if errors and all(error.endswith(":not_configured") or error.endswith(":unsupported") for error in errors):
        raise RuntimeError("No transcription provider is configured. Add GROQ_API_KEY or install local Faster-Whisper.")
    raise RuntimeError("Transcription failed for configured providers (" + ", ".join(errors) + ").")
