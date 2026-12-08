"""Caption-only YouTube fallback; never downloads video bytes."""
from __future__ import annotations

import re
import tempfile
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from backend.services.transcription import TranscriptQualityError, validate_transcript
from backend.utils.logging_config import logger


def _video_id(url: str) -> str:
    parsed = urlparse(url)
    if parsed.hostname in {"youtu.be", "www.youtu.be"}:
        return parsed.path.strip("/").split("/", 1)[0]
    if parsed.path == "/watch":
        return parse_qs(parsed.query).get("v", [""])[0]
    match = re.match(r"/(?:shorts|embed|live)/([^/?]+)", parsed.path)
    return match.group(1) if match else ""


def _caption_text(parts) -> str:
    lines = []
    for part in parts or []:
        text = part.get("text", "") if isinstance(part, dict) else getattr(part, "text", "")
        if text:
            lines.append(str(text).replace("\n", " ").strip())
    return re.sub(r"\s+", " ", " ".join(lines)).strip()


def _from_transcript_api(video_id: str) -> str:
    from youtube_transcript_api import YouTubeTranscriptApi
    api = YouTubeTranscriptApi()
    if hasattr(api, "fetch"):
        transcript = api.fetch(video_id, languages=["hi", "en"])
    else:  # Compatibility with older youtube-transcript-api releases.
        transcript = YouTubeTranscriptApi.get_transcript(video_id, languages=["hi", "en"])
    return _caption_text(transcript)


def _from_ytdlp_subtitles(url: str) -> str:
    import yt_dlp
    from backend.services.youtube_runtime import ytdlp_js_options
    with tempfile.TemporaryDirectory(prefix="kiln_youtube_captions_") as folder:
        options = {
            "skip_download": True, "writesubtitles": True, "writeautomaticsub": True,
            "subtitleslangs": ["hi", "en", "hi-orig", "en-orig"], "subtitlesformat": "vtt/best",
            "outtmpl": str(Path(folder) / "%(id)s.%(ext)s"), "noplaylist": True,
            "quiet": True, "no_warnings": True, "socket_timeout": 20, "retries": 1,
            **ytdlp_js_options(),
        }
        with yt_dlp.YoutubeDL(options) as downloader:
            downloader.extract_info(url, download=True)
        subtitle = next(iter(Path(folder).glob("*.vtt")), None)
        json3_subtitle = next(iter(Path(folder).glob("*.json3")), None)
        if not subtitle and json3_subtitle:
            import json
            payload = json.loads(json3_subtitle.read_text(encoding="utf-8", errors="replace"))
            lines = ["".join(part.get("utf8", "") for part in event.get("segs", []))
                     for event in payload.get("events", [])]
            return re.sub(r"\s+", " ", " ".join(lines)).strip()
        if not subtitle:
            raise RuntimeError("yt-dlp did not find Hindi or English subtitles")
        lines = []
        for line in subtitle.read_text(encoding="utf-8", errors="replace").splitlines():
            line = re.sub(r"<[^>]+>", "", line).strip()
            if not line or line == "WEBVTT" or "-->" in line or line.isdigit():
                continue
            lines.append(line)
        return re.sub(r"\s+", " ", " ".join(lines)).strip()


def fetch_youtube_transcript(url: str) -> str:
    """Try official public captions first, then yt-dlp subtitle files; quality gate both."""
    video_id = _video_id(url)
    if not video_id:
        raise RuntimeError("This is not a supported YouTube video URL.")
    errors = []
    for step, fetch in (("youtube-transcript-api", lambda: _from_transcript_api(video_id)),
                        ("yt-dlp subtitles", lambda: _from_ytdlp_subtitles(url))):
        try:
            transcript = fetch()
            validate_transcript(transcript)
            logger.info("YouTube caption step %s succeeded", step)
            return transcript[:30000]
        except TranscriptQualityError:
            logger.warning("YouTube caption step %s failed transcript quality gate", step)
            errors.append(f"{step}:unreliable")
        except Exception as exc:
            logger.info("YouTube caption step %s unavailable (%s)", step, type(exc).__name__)
            errors.append(f"{step}:{type(exc).__name__}")
    raise RuntimeError("No reliable public Hindi or English captions were found. Send the video file or use /transcript with pasted text.")
