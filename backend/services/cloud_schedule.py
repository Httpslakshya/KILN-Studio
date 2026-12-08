"""Laptop-side client for Kiln's Render + Supabase Cloud Reel Publisher."""
from __future__ import annotations

import subprocess
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path

import httpx

from backend.config.settings import settings
from backend.utils.logging_config import logger
from backend.utils.subprocess_utils import windows_no_window_kwargs

ALLOWED_PERMISSIONS = ("granted", "own_content")
# Supabase Storage free tier rejects objects above 50 MB with 400 Bad Request.
MAX_CLOUD_UPLOAD_BYTES = 47 * 1024 * 1024


def _creds() -> tuple[str, str, str]:
    sb = settings.SUPABASE_URL.strip().rstrip("/")
    key = (settings.SUPABASE_SERVICE_KEY or settings.SUPABASE_KEY).strip()
    bucket = (settings.CLOUD_BUCKET or "scheduled-media").strip()
    if not sb or not key:
        raise RuntimeError("Configure SUPABASE_URL and SUPABASE_SERVICE_KEY to use cloud scheduling.")
    return sb, key, bucket


def _headers(key: str, *, json_body: bool = False) -> dict[str, str]:
    h = {"apikey": key} if key.startswith("sb_secret_") else {"apikey": key, "Authorization": f"Bearer {key}"}
    if json_body:
        h["Content-Type"] = "application/json"
        h["Prefer"] = "return=representation"
    return h


def is_cloud_enabled() -> bool:
    return bool(
        settings.CLOUD_SCHEDULING
        and settings.SUPABASE_URL.strip()
        and (settings.SUPABASE_SERVICE_KEY or settings.SUPABASE_KEY).strip()
    )


def _compress_for_cloud_upload(src: Path, target_mb: float = 44.0) -> Path:
    """Compress an oversized Reel MP4 to fit comfortably under Supabase Storage's 50 MB upload cap."""
    from backend.services.shorts import _probe_duration

    dur = max(1.0, float(_probe_duration(src) or 60.0))
    total_kbps = (target_mb * 8.0 * 1024.0) / dur
    audio_kbps = 128
    video_kbps = max(450, min(6000, int(total_kbps - audio_kbps)))
    max_kbps = int(video_kbps * 1.15)
    buf_kbps = int(video_kbps * 2)

    tmp_dir = Path(tempfile.mkdtemp(prefix="kiln_cloud_"))
    out = tmp_dir / f"{src.stem}_cloud.mp4"
    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
        "-i", str(src),
        "-c:v", "libx264", "-preset", "veryfast",
        "-b:v", f"{video_kbps}k", "-maxrate", f"{max_kbps}k", "-bufsize", f"{buf_kbps}k",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", f"{audio_kbps}k",
        "-movflags", "+faststart",
        str(out),
    ]
    subprocess.run(cmd, check=True, capture_output=True, timeout=300, **windows_no_window_kwargs())
    return out


def upload(local_path: str | Path) -> str:
    sb, key, bucket = _creds()
    src = Path(local_path)
    if not src.is_file():
        raise FileNotFoundError(f"Video file missing for cloud upload: {src}")

    upload_src = src
    compressed_tmp: Path | None = None
    try:
        size_bytes = src.stat().st_size
        if size_bytes > MAX_CLOUD_UPLOAD_BYTES:
            logger.info(
                "Compressing %.2f MB Reel before Supabase cloud upload (50 MB cap)",
                size_bytes / (1024 * 1024),
            )
            compressed_tmp = _compress_for_cloud_upload(src)
            upload_src = compressed_tmp

        name = f"{uuid.uuid4().hex}{upload_src.suffix.lower() or '.mp4'}"
        with upload_src.open("rb") as fh:
            r = httpx.post(
                f"{sb}/storage/v1/object/{bucket}/{name}",
                headers={**_headers(key), "Content-Type": "video/mp4", "x-upsert": "true"},
                content=fh.read(),
                timeout=600,
            )
        if r.status_code >= 400:
            raise RuntimeError(f"Supabase Storage upload error ({r.status_code}): {r.text[:260]}")
        return name
    finally:
        if compressed_tmp is not None:
            compressed_tmp.unlink(missing_ok=True)
            try:
                compressed_tmp.parent.rmdir()
            except OSError:
                pass


def schedule_reel(
    local_path: str | Path,
    caption: str,
    publish_at_utc_iso: str,
    title: str,
    permission_status: str,
    source_creator: str | None = None,
    source_url: str | None = None,
    proof_note: str | None = None,
    dry_run: bool = False,
) -> int:
    if permission_status not in ALLOWED_PERMISSIONS:
        raise ValueError("Permission not granted: not sent to the cloud queue.")
    sb, key, _ = _creds()
    path = upload(local_path)
    r = httpx.post(
        f"{sb}/rest/v1/scheduled_posts",
        headers=_headers(key, json_body=True),
        json={
            "title": title[:200],
            "kind": "reel",
            "media_paths": [path],
            "caption": caption[:2200],
            "publish_at": publish_at_utc_iso,
            "permission_status": permission_status,
            "source_creator": source_creator or None,
            "source_url": source_url or None,
            "proof_note": proof_note or None,
            "dry_run": bool(dry_run),
        },
        timeout=30,
    )
    r.raise_for_status()
    return int(r.json()[0]["id"])


def cancel(row_id: int) -> None:
    sb, key, _ = _creds()
    r = httpx.patch(
        f"{sb}/rest/v1/scheduled_posts",
        headers={"apikey": key, "Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        params={"id": f"eq.{int(row_id)}", "state": "in.(scheduled,blocked,missed)"},
        json={"state": "cancelled"},
        timeout=30,
    )
    r.raise_for_status()


def reschedule(row_id: int, publish_at_utc_iso: str) -> None:
    sb, key, _ = _creds()
    r = httpx.patch(
        f"{sb}/rest/v1/scheduled_posts",
        headers={"apikey": key, "Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        params={"id": f"eq.{int(row_id)}", "state": "in.(scheduled,blocked,missed)"},
        json={"state": "scheduled", "publish_at": publish_at_utc_iso, "last_error": ""},
        timeout=30,
    )
    r.raise_for_status()


def list_status(limit: int = 50) -> list[dict]:
    sb, key, _ = _creds()
    r = httpx.get(
        f"{sb}/rest/v1/scheduled_posts",
        headers=_headers(key),
        params={"order": "publish_at.desc", "limit": str(limit)},
        timeout=30,
    )
    r.raise_for_status()
    return r.json()


def last_tick() -> str:
    sb, key, _ = _creds()
    r = httpx.get(
        f"{sb}/rest/v1/app_settings",
        headers=_headers(key),
        params={"key": "eq.last_tick", "limit": "1"},
        timeout=15,
    )
    r.raise_for_status()
    rows = r.json()
    return str(rows[0]["value"]) if rows else ""


def cloud_health() -> dict:
    if not is_cloud_enabled():
        return {
            "enabled": False,
            "healthy": False,
            "last_tick": "",
            "age_seconds": None,
            "message": "Local scheduler mode (set CLOUD_SCHEDULING=true for cloud)",
        }
    try:
        ts = last_tick()
    except Exception as exc:
        return {
            "enabled": True,
            "healthy": False,
            "last_tick": "",
            "age_seconds": None,
            "message": f"Cloud publisher not responding ({type(exc).__name__})",
        }
    if not ts:
        return {
            "enabled": True,
            "healthy": False,
            "last_tick": "",
            "age_seconds": None,
            "message": "Cloud publisher not responding (no tick yet)",
        }
    try:
        parsed = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        age = max(0.0, (datetime.now(timezone.utc) - parsed).total_seconds())
        healthy = age < 180.0
        return {
            "enabled": True,
            "healthy": healthy,
            "last_tick": ts,
            "age_seconds": round(age, 1),
            "message": (
                f"Cloud publisher active ({int(age)}s ago)"
                if healthy
                else "Cloud publisher not responding."
            ),
        }
    except ValueError:
        return {
            "enabled": True,
            "healthy": False,
            "last_tick": ts,
            "age_seconds": None,
            "message": "Cloud publisher not responding.",
        }
