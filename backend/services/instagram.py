"""Instagram Graph API helpers; tokens stay server-side and never enter logs."""
import json
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from urllib.parse import urlparse
from fractions import Fraction
from pathlib import Path
import shutil
import subprocess

from backend.config.settings import settings
from backend.utils.subprocess_utils import windows_no_window_kwargs


class InstagramAPIError(RuntimeError):
    pass


def _redact(message: object) -> str:
    text = str(message)
    for secret in (settings.IG_TOKEN, settings.SUPABASE_URL, settings.SUPABASE_KEY):
        if secret:
            text = text.replace(secret, "[redacted]")
    return text


def _base() -> str:
    base = settings.IG_API_BASE_URL.rstrip("/")
    if re.search(r"/v\d+\.\d+$", base):
        return base
    version = settings.GRAPH_VERSION.strip("/")
    return f"{base}/{version}"


def _require_credentials() -> None:
    if not settings.IG_USER_ID or not settings.IG_TOKEN:
        raise RuntimeError("Set IG_USER_ID and IG_TOKEN in the local environment first")


def _request(url: str, data: dict | None = None, timeout: int = 60, method: str = "GET") -> dict:
    _require_credentials()
    params = dict(data or {})
    params["access_token"] = settings.IG_TOKEN
    if method.upper() != "POST":
        separator = "&" if "?" in url else "?"
        request = Request(f"{url}{separator}{urlencode(params)}")
    else:
        request = Request(url, data=urlencode(params).encode("utf-8"),
                          headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        try:
            payload = json.loads(exc.read().decode("utf-8", errors="replace"))
        except (ValueError, TypeError):
            payload = {}
        detail = (payload.get("error") or {}).get("message") or f"Instagram Graph API returned HTTP {exc.code}"
        if (payload.get("error") or {}).get("code") == 190:
            detail = f"{detail} The Instagram token is invalid or expired; check IG_TOKEN in .env."
        raise InstagramAPIError(_redact(detail)) from None
    except (URLError, TimeoutError, OSError) as exc:
        raise InstagramAPIError(f"Could not reach Instagram Graph API ({type(exc).__name__}).") from None
    error = payload.get("error")
    if error:
        detail = error.get("message") or "Instagram Graph API request failed"
        if error.get("code") == 190:
            detail = f"{detail} The Instagram token is invalid or expired; check IG_TOKEN in .env."
        raise InstagramAPIError(_redact(detail))
    return payload


def account_info() -> dict:
    """Return basic account identity and counts; never return the token."""
    payload = _request(f"{_base()}/{settings.IG_USER_ID}", {
        "fields": "id,username,followers_count,media_count",
    }, timeout=30)
    return {
        "id": str(payload.get("id", "")),
        "username": payload.get("username", ""),
        "followers_count": payload.get("followers_count"),
        "media_count": payload.get("media_count"),
        "token_status": "accepted",
        "token_expiry": None,
        "token_expiry_note": "Meta did not return token expiry in the account-info response.",
    }


def list_media(limit: int = 25) -> list[dict]:
    limit = max(1, min(int(limit), 100))
    payload = _request(f"{_base()}/{settings.IG_USER_ID}/media", {
        "fields": "id,caption,media_type,permalink,timestamp,like_count,comments_count",
        "limit": limit,
    }, timeout=45)
    return payload.get("data", [])


def media_insights(media_id: str) -> dict:
    """Collect available insights independently; unsupported metrics are skipped."""
    _require_credentials()
    base = _base()
    result = {}
    try:
        media = _request(f"{base}/{media_id}", {"fields": "media_type,like_count,comments_count"}, timeout=30)
        result.update(likes=media.get("like_count"), comments=media.get("comments_count"))
    except InstagramAPIError as exc:
        if "token" in str(exc).casefold() or "permission" in str(exc).casefold():
            raise
    for metric in ("reach", "views", "likes", "comments", "shares", "saved", "total_interactions"):
        try:
            payload = _request(f"{base}/{media_id}/insights", {
                "metric": metric, "period": "lifetime",
            }, timeout=30)
            rows = payload.get("data") or []
            if rows:
                row = rows[0]
                result[metric] = row.get("values", [{}])[0].get("value", row.get("value"))
        except InstagramAPIError as exc:
            if "token" in str(exc).casefold() or "permission" in str(exc).casefold():
                raise
            continue
    return result


def _validate_public_url(value: str, *, image: bool = False) -> None:
    parsed = urlparse(value)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError("Instagram media must use a public HTTPS URL.")
    if image and not parsed.path.lower().endswith((".jpg", ".jpeg")):
        raise ValueError("Instagram image posts require a public JPEG URL ending in .jpg or .jpeg.")


def post_image(image_url: str, caption: str) -> tuple[str, str]:
    _validate_public_url(image_url, image=True)
    if len(caption) > 2200:
        raise ValueError("Instagram captions are limited to 2,200 characters.")
    base = _base()
    container = _request(f"{base}/{settings.IG_USER_ID}/media", {
        "image_url": image_url, "caption": caption,
    }, timeout=60, method="POST").get("id")
    if not container:
        raise InstagramAPIError("Instagram did not return an image container ID.")
    return _publish_container(container)


def post_carousel(image_urls: list[str], caption: str) -> tuple[str, str]:
    """Publish a user-approved carousel made from 2–10 public JPEG slides."""
    if not 2 <= len(image_urls) <= 10:
        raise ValueError("Instagram carousels need between 2 and 10 slides.")
    if len(caption) > 2200:
        raise ValueError("Instagram captions are limited to 2,200 characters.")
    child_ids = []
    for image_url in image_urls:
        _validate_public_url(image_url, image=True)
        container_id = _request(f"{_base()}/{settings.IG_USER_ID}/media", {
            "image_url": image_url, "is_carousel_item": "true",
        }, timeout=60, method="POST").get("id")
        if not container_id:
            raise InstagramAPIError("Instagram did not return a carousel slide container ID.")
        child_ids.append(str(container_id))
    carousel_id = _request(f"{_base()}/{settings.IG_USER_ID}/media", {
        "media_type": "CAROUSEL", "children": ",".join(child_ids), "caption": caption,
    }, timeout=60, method="POST").get("id")
    if not carousel_id:
        raise InstagramAPIError("Instagram did not return a carousel container ID.")
    wait_for_container(str(carousel_id), timeout=180)
    return _publish_container(str(carousel_id))


CTA_VARIANTS = {
    "comment": "Share your take in the comments below.",
    "save": "Save this post so you can revisit it later.",
    "follow": "Follow for more daily breakdowns.",
    "dm": "DM 'GUIDE' if you want the full workflow.",
    "share": "Send this to someone who needs to see it.",
    "none": "",
}


def generate_caption_with_hashtags(
    subject: str,
    source_text: str = "",
    *,
    cta_variant: str = "comment",
    max_hashtags: int = 4,
) -> str:
    """Build a readable, voice-aware caption with CTA variant and 3-5 relevant hashtags."""
    import unicodedata
    from backend.services.creator_store import get_performance_learnings, voice_profile

    cleaned_subject = " ".join(str(subject or "").split())[:180]
    raw_source = str(source_text or "").strip()
    if not raw_source and not cleaned_subject:
        raise ValueError("Add a title or content before generating an Instagram caption.")

    lines = [" ".join(line.split()) for line in raw_source.splitlines() if line.strip()]
    body_parts = []
    char_budget = 900
    for line in lines:
        if line.casefold() == cleaned_subject.casefold():
            continue
        if sum(len(part) for part in body_parts) + len(line) > char_budget:
            remaining = max(0, char_budget - sum(len(part) for part in body_parts))
            if remaining > 40:
                clipped = line[:remaining].rsplit(" ", 1)[0].rstrip(" ,;:")
                if clipped:
                    body_parts.append(clipped + ("." if clipped[-1] not in ".!?" else ""))
            break
        body_parts.append(line)

    caption_sections = [cleaned_subject] if cleaned_subject else []
    if body_parts:
        caption_sections.append("\n".join(body_parts[:6]))
    cta_line = CTA_VARIANTS.get(cta_variant, CTA_VARIANTS["comment"])
    if cta_line:
        caption_sections.append(cta_line)
    caption_body = "\n\n".join(caption_sections)[:1600].rstrip()

    # Keep voice/learnings touch non-breaking if present
    try:
        profile = voice_profile().get("voice_profile", {})
        if profile.get("contractions_per_100", 0) > 2:
            caption_body = caption_body.replace(" do not ", " don't ").replace(" cannot ", " can't ")
        get_performance_learnings()
    except Exception:
        pass

    cleaned_source = " ".join(lines)[:1200]
    words = re.findall(r"\w+", unicodedata.normalize("NFKC", f"{cleaned_subject} {cleaned_source}"), flags=re.UNICODE)
    stop = {
        "about", "after", "again", "also", "because", "could", "first", "from", "have", "into", "more", "most",
        "other", "should", "that", "their", "there", "these", "this", "those", "through", "using", "what", "when",
        "where", "which", "while", "with", "your", "they", "them", "will", "would", "than", "then", "slide", "step",
        "verified", "source", "sources", "takeaway", "takeaways", "point", "save", "later", "kiln", "studio",
    }
    cap_tags = max(3, min(5, int(max_hashtags or 4)))
    tags = []
    for word in words:
        tag = "".join(char for char in word if char.isalnum()).lower()
        if len(tag) < 3 or tag.isdigit() or tag in stop or tag in tags:
            continue
        tags.append(tag)
        if len(tags) == max(2, cap_tags - 1):
            break
    if "kilnstudio" not in tags:
        tags.append("kilnstudio")
    if len(tags) < 3:
        for fallback in ("creator", "tech", "insights"):
            if fallback not in tags:
                tags.append(fallback)
            if len(tags) >= 3:
                break
    hashtags = " ".join(f"#{tag}" for tag in tags[:5])
    caption = f"{caption_body}\n\n{hashtags}"
    return caption[:2200]


def analyze_performance_learnings() -> dict:
    """Analyze stored Instagram insights (views, reach, saved, interactions) into actionable Writer rules."""
    from collections import defaultdict
    from datetime import datetime
    from backend.services import creator_store

    posts = creator_store.rows(
        "SELECT remote_id, caption, insights_json, published_at, format_kind "
        "FROM published_posts WHERE creator_id=1 AND platform='instagram' ORDER BY published_at DESC LIMIT 60"
    )
    hour_scores: dict[int, list[float]] = defaultdict(list)
    format_scores: dict[str, list[float]] = defaultdict(list)
    scored_hooks: list[tuple[float, str, dict]] = []
    totals = {"views": 0, "reach": 0, "saved": 0, "likes": 0, "comments": 0, "shares": 0}
    for post in posts:
        try:
            m = json.loads(post.get("insights_json") or "{}")
        except (TypeError, json.JSONDecodeError):
            m = {}
        views = float(m.get("views") or m.get("plays") or 0)
        reach = float(m.get("reach") or 0)
        saved = float(m.get("saved") or 0)
        interactions = float(m.get("total_interactions") or (float(m.get("likes") or 0) + float(m.get("comments") or 0) + float(m.get("shares") or 0) + saved))
        for k in totals:
            totals[k] += int(m.get(k) or 0)
        score = reach + views * 0.4 + saved * 6.0 + interactions * 3.0
        cap = (post.get("caption") or "").strip()
        first_line = cap.splitlines()[0][:140] if cap else ""
        if first_line:
            scored_hooks.append((score, first_line, {"reach": int(reach), "views": int(views), "saved": int(saved)}))
        fmt = post.get("format_kind") or ("reel" if "reel" in str(post.get("remote_id") or "") else "post")
        format_scores[fmt].append(score)
        ts = str(post.get("published_at") or "")
        if ts:
            try:
                dt = datetime.fromisoformat(ts.replace("Z", "+00:00").replace(" ", "T"))
                hour_scores[dt.hour].append(score)
            except ValueError:
                pass

    best_hours = [
        f"{h:02d}:00 UTC"
        for h, vals in sorted(hour_scores.items(), key=lambda kv: sum(kv[1]) / max(1, len(kv[1])), reverse=True)[:3]
    ]
    top_formats = [
        fmt
        for fmt, vals in sorted(format_scores.items(), key=lambda kv: sum(kv[1]) / max(1, len(kv[1])), reverse=True)[:3]
    ]
    scored_hooks.sort(key=lambda item: item[0], reverse=True)
    winning_patterns = [f"Hook '{hook}' (reach={meta['reach']}, saved={meta['saved']})" for sc, hook, meta in scored_hooks[:3] if sc > 0]
    summary = {
        "posts_analyzed": len(posts),
        "totals": totals,
        "best_hours": best_hours,
        "top_formats": top_formats,
        "winning_patterns": winning_patterns,
        "permission_requirements": [
            "instagram_manage_insights (or instagram_business_manage_insights for Instagram Login)",
            "instagram_basic + pages_read_engagement (for Facebook Login)",
            "Note: Meta deprecated 'plays' & 'impressions' in favor of unified 'views'",
        ],
    }
    return creator_store.save_performance_learnings(summary)


def create_reel_container(video_url: str, caption: str) -> str:
    _validate_public_url(video_url)
    if len(caption) > 2200:
        raise ValueError("Instagram captions are limited to 2,200 characters.")
    container = _request(f"{_base()}/{settings.IG_USER_ID}/media", {
        "media_type": "REELS", "video_url": video_url,
        "caption": caption, "share_to_feed": "true",
    }, timeout=60, method="POST").get("id")
    if not container:
        raise InstagramAPIError("Instagram did not return a Reel media container ID.")
    return str(container)


def wait_for_container(container_id: str, timeout: int = 180) -> dict:
    deadline = time.monotonic() + max(30, min(int(timeout), 180))
    while time.monotonic() < deadline:
        status = _request(f"{_base()}/{container_id}", {"fields": "status_code,status"}, timeout=30)
        code = status.get("status_code")
        if code == "FINISHED":
            return status
        if code in {"ERROR", "EXPIRED"}:
            message = status.get("status") or code
            raise InstagramAPIError(f"Instagram media processing failed: {_redact(message)}")
        time.sleep(5)
    raise TimeoutError("Instagram Reel processing did not finish within 3 minutes.")


def _publish_container(container_id: str) -> tuple[str, str]:
    media_id = _request(f"{_base()}/{settings.IG_USER_ID}/media_publish", {
        "creation_id": container_id,
    }, timeout=60, method="POST").get("id")
    if not media_id:
        raise InstagramAPIError("Instagram did not return a published media ID.")
    permalink = _request(f"{_base()}/{media_id}", {"fields": "permalink"}, timeout=30).get("permalink", "")
    return str(media_id), permalink


def post_reel(video_url: str, caption: str) -> tuple[str, str]:
    container_id = create_reel_container(video_url, caption)
    wait_for_container(container_id, timeout=180)
    return _publish_container(container_id)


def validate_reel(video_url: str, caption: str) -> dict:
    """Create and wait for a Reel container; this function never publishes it."""
    container_id = create_reel_container(video_url, caption)
    status = wait_for_container(container_id, timeout=180)
    return {"status": status.get("status_code", "FINISHED"), "validated": True}


def validate_reel_file(local_path: str | Path) -> dict:
    """Check local media against configurable Graph API Reels constraints."""
    path = Path(local_path)
    if not path.is_file():
        raise ValueError("The attached Reel file is missing from local media storage.")
    if path.suffix.lower() not in {".mp4", ".mov"}:
        raise ValueError("Instagram Reels require an MP4 or MOV container.")
    max_bytes = settings.IG_REEL_MAX_SIZE_MB * 1024 * 1024
    if path.stat().st_size > max_bytes:
        raise ValueError(f"The Reel exceeds the configured {settings.IG_REEL_MAX_SIZE_MB} MB size limit.")
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        raise RuntimeError("Install FFmpeg (including ffprobe) to validate Instagram Reel media.")
    result = subprocess.run([ffprobe, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
                            capture_output=True, text=True, timeout=30, check=True, **windows_no_window_kwargs())
    details = json.loads(result.stdout)
    streams = details.get("streams", [])
    video = next((stream for stream in streams if stream.get("codec_type") == "video"), None)
    audio = next((stream for stream in streams if stream.get("codec_type") == "audio"), None)
    if not video:
        raise ValueError("The attached Reel has no video stream.")
    codec = (video.get("codec_name") or "").lower()
    if codec not in {"h264", "hevc"}:
        raise ValueError(f"Instagram Reels require H.264 or HEVC video; this file uses {codec or 'unknown'}.")
    if audio and (audio.get("codec_name") or "").lower() != "aac":
        raise ValueError("Instagram Reels require AAC audio when an audio stream is present.")
    width, height = int(video.get("width") or 0), int(video.get("height") or 0)
    if not width or not height or max(width, height) > settings.IG_REEL_MAX_DIMENSION:
        raise ValueError(f"Instagram Reel dimensions must be no larger than {settings.IG_REEL_MAX_DIMENSION} pixels on either side.")
    ratio = width / height
    if not settings.IG_REEL_MIN_RATIO <= ratio <= settings.IG_REEL_MAX_RATIO:
        raise ValueError("The attached Reel aspect ratio is outside the configured Instagram range.")
    duration = float(details.get("format", {}).get("duration") or 0)
    if not settings.IG_REEL_MIN_SECONDS <= duration <= settings.IG_REEL_MAX_SECONDS:
        raise ValueError(f"Instagram Reels must be {settings.IG_REEL_MIN_SECONDS:g}–{settings.IG_REEL_MAX_SECONDS:g} seconds.")
    raw_fps = video.get("avg_frame_rate") or video.get("r_frame_rate") or "0/1"
    try:
        fps = float(Fraction(raw_fps))
    except (ValueError, ZeroDivisionError):
        fps = 0
    if not settings.IG_REEL_MIN_FPS <= fps <= settings.IG_REEL_MAX_FPS:
        raise ValueError(f"Instagram Reel frame rate must be {settings.IG_REEL_MIN_FPS:g}–{settings.IG_REEL_MAX_FPS:g} FPS.")
    return {"container": path.suffix.lower().lstrip("."), "video_codec": codec,
            "audio_codec": (audio or {}).get("codec_name"), "width": width, "height": height,
            "aspect_ratio": round(ratio, 4), "duration_seconds": round(duration, 2), "frame_rate": round(fps, 2),
            "file_size_mb": round(path.stat().st_size / (1024 * 1024), 2)}


def _supabase_public_url(local_path: Path) -> str:
    """Upload media to the configured Supabase bucket and return a 1-hour signed HTTPS URL."""
    from uuid import uuid4
    from supabase import create_client

    if not settings.SUPABASE_URL or not settings.SUPABASE_KEY:
        raise RuntimeError(
            "Set PUBLIC_BASE_URL to the HTTPS address of the running Kiln backend, "
            "or configure SUPABASE_URL and SUPABASE_KEY for temporary HTTPS media hosting."
        )
    ext = local_path.suffix.lower()
    content_type = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".mp4": "video/mp4",
        ".mov": "video/quicktime",
    }.get(ext, "application/octet-stream")
    remote_key = f"kiln_ig_media/{uuid4().hex}{ext}"
    try:
        client = create_client(settings.SUPABASE_URL, settings.SUPABASE_KEY)
        bucket = client.storage.from_(settings.SUPABASE_BUCKET)
        with local_path.open("rb") as handle:
            bucket.upload(
                path=remote_key,
                file=handle,
                file_options={"content-type": content_type, "upsert": "true"},
            )
        signed = bucket.create_signed_url(remote_key, 3600)
        url = ""
        if isinstance(signed, dict):
            url = signed.get("signedURL") or signed.get("signedUrl") or ""
        if not url.startswith("https://"):
            raise RuntimeError("Supabase did not return a valid HTTPS signed URL.")
        return url
    except Exception as exc:
        raise RuntimeError(f"Could not host Instagram media on Supabase: {_redact(exc)}") from None


def upload_to_public_url(local_path: str) -> str:
    """Host generated Kiln media over HTTPS via PUBLIC_BASE_URL or Supabase signed URLs."""
    from pathlib import Path
    from backend.services.shorts import MEDIA_ROOT
    path = Path(local_path).resolve()
    root = MEDIA_ROOT.resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError("Only an existing generated Kiln clip can be hosted publicly.")
    if settings.PUBLIC_BASE_URL.startswith("https://"):
        return f"{settings.PUBLIC_BASE_URL.rstrip('/')}/media/{path.relative_to(root).as_posix()}"
    return _supabase_public_url(path)


def public_url_health() -> dict:
    if not settings.PUBLIC_BASE_URL.startswith("https://"):
        if settings.SUPABASE_URL and settings.SUPABASE_KEY:
            return {
                "configured": True,
                "healthy": True,
                "mode": "supabase_signed",
                "message": "Using Supabase Storage signed HTTPS URLs (no PUBLIC_BASE_URL tunnel needed).",
            }
        return {"configured": False, "healthy": False, "message": "Set PUBLIC_BASE_URL to a public HTTPS tunnel URL."}
    try:
        with urlopen(f"{settings.PUBLIC_BASE_URL.rstrip('/')}/health", timeout=10) as response:
            healthy = 200 <= response.status < 300
        return {"configured": True, "healthy": healthy,
                "message": "Public URL reaches Kiln." if healthy else "Public URL health check returned an error."}
    except Exception as exc:
        return {"configured": True, "healthy": False,
                "message": f"Public URL health check failed ({type(exc).__name__}). Start the HTTPS tunnel and retry."}


def get_hashtag_media(hashtag: str):
    """Not implemented: Meta App Review is required for hashtag search."""
    raise NotImplementedError("Instagram hashtag search is deferred until Meta App Review.")
