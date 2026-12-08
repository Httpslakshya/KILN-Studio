"""Download public social videos and transcribe them on-device."""
import json
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlparse

from backend.utils.subprocess_utils import windows_no_window_kwargs


MAX_VIDEO_BYTES = 250 * 1024 * 1024
MAX_VIDEO_SECONDS = 15 * 60
VIDEO_HOSTS = {
    "instagram.com", "www.instagram.com", "m.instagram.com",
    "youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be",
}


def _video_duration(path: Path) -> float:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        raise RuntimeError("FFprobe is needed to check the downloaded video's duration")
    result = subprocess.run(
        [ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
        capture_output=True, text=True, timeout=20, check=True, **windows_no_window_kwargs(),
    )
    duration = float(json.loads(result.stdout).get("format", {}).get("duration", 0))
    if duration <= 0:
        raise RuntimeError("Could not read the downloaded video's duration")
    return duration


def _download_youtube_audio_with_pytubefix(url: str, destination: Path) -> tuple[Path, float]:
    """Use pytubefix as the independent YouTube-only fallback after yt-dlp."""
    try:
        from pytubefix import YouTube
    except ImportError as exc:
        raise RuntimeError("pytubefix is not installed; install backend/requirements.txt") from exc

    def check_download_size(stream, chunk, bytes_remaining):
        total = getattr(stream, "filesize", None)
        if total and total - bytes_remaining > MAX_VIDEO_BYTES:
            raise RuntimeError("The YouTube audio stream exceeds Kiln's 250 MB limit")

    # The WEB client lets pytubefix generate its free BotGuard PO token using
    # the bundled Node runtime. No OAuth/account cookies or paid API are used.
    # If YouTube still blocks the request, public captions are tried next.
    youtube = YouTube(
        url,
        client="WEB",
        on_progress_callback=check_download_size,
        use_oauth=False,
        allow_oauth_cache=False,
    )
    duration = float(getattr(youtube, "length", 0) or 0)
    if duration > MAX_VIDEO_SECONDS:
        raise RuntimeError("This video is longer than the 15-minute local transcription limit")

    streams = youtube.streams
    stream = streams.get_audio_only(subtype="mp4")
    if stream is None:
        audio_streams = streams.filter(only_audio=True).order_by("abr").desc()
        stream = audio_streams.first()
    if stream is None:
        raise RuntimeError("YouTube did not provide an audio-only stream")
    size = getattr(stream, "filesize", None)
    if size and size > MAX_VIDEO_BYTES:
        raise RuntimeError("The YouTube audio stream exceeds Kiln's 250 MB limit")

    extension = getattr(stream, "subtype", None) or "mp4"
    output = stream.download(
        output_path=str(destination),
        filename=f"youtube_fallback.{extension}",
        skip_existing=False,
        timeout=45,
        max_retries=1,
    )
    if not output:
        raise RuntimeError("pytubefix did not return a downloaded audio file")
    path = Path(output)
    if not path.is_file() or path.stat().st_size == 0:
        raise RuntimeError("pytubefix returned an empty audio file")
    if path.stat().st_size > MAX_VIDEO_BYTES:
        path.unlink(missing_ok=True)
        raise RuntimeError("The YouTube audio stream exceeds Kiln's 250 MB limit")
    return path, duration


def _download_youtube_audio_with_ytdlp(url: str, destination: Path) -> Path:
    """Download audio only. Never ask yt-dlp for a video format."""
    import yt_dlp
    from backend.services.youtube_runtime import ytdlp_js_options
    options = {
        "format": "bestaudio[ext=m4a]/bestaudio/best",
        "outtmpl": str(destination / "youtube_audio.%(ext)s"),
        "max_filesize": MAX_VIDEO_BYTES,
        "match_filter": yt_dlp.utils.match_filter_func(f"duration <= {MAX_VIDEO_SECONDS}"),
        "socket_timeout": 20, "retries": 1, "fragment_retries": 1,
        "noplaylist": True, "quiet": True, "no_warnings": True,
        "overwrites": True, "cookiesfrombrowser": None, "cookiefile": None,
        **ytdlp_js_options(),
    }
    with yt_dlp.YoutubeDL(options) as downloader:
        downloader.extract_info(url, download=True)
    candidates = [path for path in destination.glob("youtube_audio.*") if path.is_file() and path.stat().st_size]
    if not candidates:
        raise RuntimeError("yt-dlp did not return an audio file")
    path = max(candidates, key=lambda item: item.stat().st_size)
    if path.stat().st_size > MAX_VIDEO_BYTES:
        path.unlink(missing_ok=True)
        raise RuntimeError("YouTube audio exceeds Kiln's 250 MB limit")
    ffprobe = shutil.which("ffprobe")
    if ffprobe:
        probe = subprocess.run([ffprobe, "-v", "error", "-select_streams", "v:0", "-show_entries",
                                "stream=codec_type", "-of", "csv=p=0", str(path)],
                               capture_output=True, text=True, timeout=20, check=True, **windows_no_window_kwargs())
        if probe.stdout.strip():
            path.unlink(missing_ok=True)
            raise RuntimeError("yt-dlp selected a stream containing video; only audio is accepted")
    return path


def _transcribe_youtube_audio(path: Path) -> str:
    from backend.services.transcription import transcribe_file
    result = transcribe_file(path)
    from backend.utils.logging_config import logger
    logger.info("YouTube audio transcription step succeeded via %s", result.provider)
    return result.text[:30000]


def fetch_video_transcript(url: str) -> str:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or host not in VIDEO_HOSTS:
        raise ValueError("Only public YouTube videos and Instagram Reels can be downloaded")

    is_youtube = host == "youtu.be" or "youtube" in host
    if is_youtube:
        # Public captions are the free, low-bandwidth first choice.
        try:
            from backend.services.youtube_transcript import fetch_youtube_transcript
            transcript = fetch_youtube_transcript(url)
            from backend.services.transcription import validate_transcript
            validate_transcript(transcript)
            return transcript
        except Exception as caption_error:
            from backend.services.transcription import TranscriptQualityError
            if isinstance(caption_error, TranscriptQualityError):
                raise

        with TemporaryDirectory(prefix="kiln_youtube_audio_") as temp_dir:
            temp_path = Path(temp_dir)
            download_errors = []
            try:
                audio_path = _download_youtube_audio_with_ytdlp(url, temp_path)
                try:
                    return _transcribe_youtube_audio(audio_path)
                except Exception as exc:
                    from backend.services.transcription import TranscriptQualityError
                    if isinstance(exc, TranscriptQualityError):
                        raise
                    download_errors.append(f"yt-dlp audio transcription ({type(exc).__name__})")
            except Exception as exc:
                from backend.services.transcription import TranscriptQualityError
                if isinstance(exc, TranscriptQualityError):
                    raise
                download_errors.append(f"yt-dlp audio ({type(exc).__name__})")
            try:
                audio_path, _duration = _download_youtube_audio_with_pytubefix(url, temp_path)
                return _transcribe_youtube_audio(audio_path)
            except Exception as exc:
                from backend.services.transcription import TranscriptQualityError
                if isinstance(exc, TranscriptQualityError):
                    raise
                download_errors.append(f"pytubefix audio ({type(exc).__name__})")
            raise RuntimeError("YouTube captions and audio downloads failed (" + ", ".join(download_errors) + "). Send the video file or use /transcript with pasted text.")

    with TemporaryDirectory(prefix="kiln_reel_") as temp_dir:
        temp_path = Path(temp_dir)
        video_path = None
        video_info = {}
        primary_error = None
        download_error = ""
        options = {
            "format": "best[ext=mp4]/best",
            "outtmpl": str(temp_path / "reel.%(ext)s"),
            "max_filesize": MAX_VIDEO_BYTES,
            "match_filter": None,
            "socket_timeout": 20,
            "retries": 1,
            "extractor_retries": 1,
            "fragment_retries": 1,
            "noplaylist": True,
            "quiet": True,
            "no_warnings": True,
            "overwrites": True,
        }
        try:
            import yt_dlp
            options["match_filter"] = yt_dlp.utils.match_filter_func(
                f"duration <= {MAX_VIDEO_SECONDS}"
            )
            with yt_dlp.YoutubeDL(options) as downloader:
                video_info = downloader.extract_info(url, download=True) or {}
            videos = [path for path in temp_path.iterdir()
                      if path.is_file() and not path.name.endswith((".part", ".ytdl"))]
            if videos:
                video_path = max(videos, key=lambda path: path.stat().st_size)
            else:
                primary_error = RuntimeError("yt-dlp returned no video file")
        except Exception as exc:
            primary_error = exc

        is_instagram = host == "instagram.com" or host.endswith(".instagram.com")
        is_youtube = host == "youtu.be" or "youtube" in host
        if video_path is None and is_instagram:
            try:
                from backend.services.reel_download_fallback import download_public_reel
                video_path = download_public_reel(url, temp_path / "reel_fallback.mp4")
            except Exception as fallback_exc:
                fallback_detail = str(fallback_exc).replace("\n", " ")[:180]
                raise RuntimeError(
                    "yt-dlp could not download this Reel and the free Instagram fallback "
                    f"could not retrieve it: {fallback_detail}. "
                    "The Reel must be public and the resolver must be reachable."
                ) from primary_error
        elif video_path is None and is_youtube:
            try:
                video_path, fallback_duration = _download_youtube_audio_with_pytubefix(url, temp_path)
                if fallback_duration:
                    video_info = {"duration": fallback_duration}
            except Exception as fallback_exc:
                download_error = f"yt-dlp and pytubefix both failed ({type(fallback_exc).__name__})"

        if video_path is None:
            source = ("YouTube may require sign-in or be blocking automated access"
                      + (f"; {download_error}" if download_error else "") if is_youtube
                      else "the Reel may be private/login-gated or Instagram may be unreachable")
            raise RuntimeError(f"Could not download this public video; {source}.") from primary_error
        if video_path.stat().st_size > MAX_VIDEO_BYTES:
            raise RuntimeError("This video exceeds the 250 MB local transcription limit")

        duration = float(video_info.get("duration") or _video_duration(video_path))
        if duration > MAX_VIDEO_SECONDS:
            raise RuntimeError("This video is longer than the 15-minute local transcription limit")

        from backend.services.transcription import transcribe_file
        return transcribe_file(video_path).text[:30000]


def fetch_instagram_transcript(url: str) -> str:
    """Compatibility alias for existing callers."""
    return fetch_video_transcript(url)
