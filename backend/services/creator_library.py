"""Local seven-day creator collection and durable scheduled Instagram posts."""
from __future__ import annotations

import hashlib
import json
import re
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

from backend.config.settings import settings
from backend.services import creator_store

MEDIA_ROOT = settings.DATA_DIR / "kiln_media"
COLLECTION_ROOT = MEDIA_ROOT / "collection"
RETENTION_DAYS = 7


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def utc_iso(value: datetime | None = None) -> str:
    return (value or utc_now()).astimezone(timezone.utc).replace(microsecond=0).isoformat()


def _compute_content_hash(kind: str, title: str, caption: str, files: list[str]) -> str:
    norm_title = re.sub(r"\s+", " ", (title or "").strip().lower())
    norm_cap = re.sub(r"\s+", " ", (caption or "").strip().lower())[:400]
    payload = f"{kind}|{norm_title}|{norm_cap}|{len(files)}"
    return hashlib.sha256(payload.encode("utf-8", errors="replace")).hexdigest()[:24]


def find_duplicate_assets(title: str = "", content_hash: str = "", exclude_id: str = "") -> list[dict]:
    norm_title = re.sub(r"\s+", " ", (title or "").strip().lower())
    matches = []
    for row in creator_store.rows(
        "SELECT id,kind,title,created_at,content_hash FROM creator_assets WHERE creator_id=1 ORDER BY created_at DESC LIMIT 200"
    ):
        if exclude_id and row["id"] == exclude_id:
            continue
        row_title = re.sub(r"\s+", " ", (row.get("title") or "").strip().lower())
        if (content_hash and row.get("content_hash") == content_hash) or (norm_title and len(norm_title) >= 6 and row_title == norm_title):
            matches.append({"id": row["id"], "kind": row["kind"], "title": row["title"], "created_at": row["created_at"]})
    return matches[:5]


def create_asset(
    kind: str,
    title: str,
    caption: str,
    files: list[str],
    metadata: dict | None = None,
    *,
    tags: list[str] | None = None,
    pinned: bool = False,
) -> dict:
    if kind not in {"carousel", "clip", "reel", "content"}:
        raise ValueError("Unsupported collection asset type.")
    asset_id = uuid4().hex
    now = utc_now()
    expires = now + timedelta(days=RETENTION_DAYS)
    meta = dict(metadata or {})
    clean_tags = sorted({t.strip().lstrip("#").lower() for t in (tags if tags is not None else meta.get("tags") or []) if str(t).strip()})[:12]
    content_hash = _compute_content_hash(kind, title, caption, files)
    dupes = find_duplicate_assets(title=title, content_hash=content_hash)
    with creator_store.connect() as db:
        db.execute("""INSERT INTO creator_assets
            (id,kind,title,caption,files_json,metadata_json,created_at,expires_at,pinned,archived,tags_json,content_hash)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (asset_id, kind, title.strip()[:300], caption[:2200],
             json.dumps(files), json.dumps(meta, ensure_ascii=False),
             utc_iso(now), utc_iso(expires), int(bool(pinned)), 0,
             json.dumps(clean_tags, ensure_ascii=False), content_hash))
    asset = get_asset(asset_id) or {}
    if dupes:
        asset["duplicate_warning"] = f"Similar item already in Vault: {dupes[0]['title']}"
        asset["duplicates"] = dupes
    return asset


def get_asset(asset_id: str) -> dict | None:
    rows = creator_store.rows("SELECT * FROM creator_assets WHERE id=? AND creator_id=1", (asset_id,))
    if not rows:
        return None
    asset = rows[0]
    try:
        asset["files"] = json.loads(asset.pop("files_json", "[]"))
    except (TypeError, json.JSONDecodeError):
        asset["files"] = []
    try:
        asset["metadata"] = json.loads(asset.pop("metadata_json", "{}"))
    except (TypeError, json.JSONDecodeError):
        asset["metadata"] = {}
    try:
        asset["tags"] = json.loads(asset.pop("tags_json", "[]") or "[]")
    except (TypeError, json.JSONDecodeError):
        asset["tags"] = []
    asset["pinned"] = bool(asset.get("pinned"))
    asset["archived"] = bool(asset.get("archived"))
    asset["preview_urls"] = [f"/media/{path}" for path in asset["files"]]
    asset["preview_url"] = asset["preview_urls"][0] if asset["preview_urls"] else ""
    try:
        expires_dt = datetime.fromisoformat(asset["expires_at"])
        if expires_dt.tzinfo is None:
            expires_dt = expires_dt.replace(tzinfo=timezone.utc)
        remaining_seconds = max(0, int((expires_dt - utc_now()).total_seconds()))
    except (KeyError, ValueError, TypeError):
        remaining_seconds = 0
    asset["expires_in_seconds"] = remaining_seconds
    return asset


def list_assets(
    *,
    query: str = "",
    tag: str = "",
    kind: str = "all",
    include_archived: bool = False,
    sort: str = "pinned_newest",
) -> list[dict]:
    cleanup_expired_assets()
    now = utc_iso()
    sort_key = (sort or "pinned_newest").strip().lower()
    order_map = {
        "pinned_newest": "ORDER BY COALESCE(a.pinned, 0) DESC, a.created_at DESC",
        "newest": "ORDER BY a.created_at DESC",
        "oldest": "ORDER BY a.created_at ASC",
        "expiring": "ORDER BY COALESCE(a.pinned, 0) ASC, a.expires_at ASC",
        "title": "ORDER BY LOWER(a.title) ASC, a.created_at DESC",
        "published": "ORDER BY (a.published_at IS NULL OR a.published_at = '') ASC, a.published_at DESC, a.created_at DESC",
        "not_uploaded": "ORDER BY COALESCE(a.pinned, 0) DESC, a.created_at DESC",
        "scheduled": (
            "ORDER BY COALESCE((SELECT MIN(s.scheduled_at) FROM scheduled_posts s "
            "WHERE s.asset_id=a.id AND s.status IN ('scheduled','creating','publishing','processing')), '9999-12-31') ASC, "
            "a.created_at DESC"
        ),
    }
    extra_filter = ""
    if sort_key == "not_uploaded":
        extra_filter = " AND (a.published_at IS NULL OR a.published_at = '')"
    elif sort_key == "scheduled":
        extra_filter = (
            " AND EXISTS (SELECT 1 FROM scheduled_posts s "
            "WHERE s.asset_id=a.id AND s.status IN ('scheduled','creating','publishing','processing'))"
        )
    order_clause = order_map.get(sort_key, order_map["pinned_newest"])
    ids = creator_store.rows(f"""SELECT a.id FROM creator_assets a
        WHERE a.creator_id=1 AND (
            a.expires_at>?
            OR COALESCE(a.pinned, 0) = 1
            OR COALESCE(a.archived, 0) = 1
            OR EXISTS (SELECT 1 FROM scheduled_posts s WHERE s.asset_id=a.id AND s.status IN ('scheduled','processing'))
        )
        {extra_filter}
        {order_clause}""", (now,))
    items = [asset for row in ids if (asset := get_asset(row["id"]))]
    q = query.strip().lower()
    t = tag.strip().lstrip("#").lower()
    k = (kind or "all").strip().lower()
    filtered = []
    for item in items:
        if not include_archived and item.get("archived"):
            continue
        if k != "all" and item.get("kind") != k:
            continue
        if t and t not in [str(x).lower() for x in item.get("tags", [])]:
            continue
        if q:
            haystack = " ".join([
                str(item.get("title") or ""),
                str(item.get("caption") or ""),
                " ".join(str(x) for x in item.get("tags", [])),
            ]).lower()
            if q not in haystack:
                continue
        filtered.append(item)
    return filtered


def pin_asset(asset_id: str, pinned: bool = True) -> dict | None:
    with creator_store.connect() as db:
        cur = db.execute("UPDATE creator_assets SET pinned=? WHERE id=? AND creator_id=1", (int(bool(pinned)), asset_id))
        if cur.rowcount == 0:
            return None
    return get_asset(asset_id)


def archive_asset(asset_id: str, archived: bool = True) -> dict | None:
    with creator_store.connect() as db:
        cur = db.execute("UPDATE creator_assets SET archived=? WHERE id=? AND creator_id=1", (int(bool(archived)), asset_id))
        if cur.rowcount == 0:
            return None
    return get_asset(asset_id)


def update_asset_tags(asset_id: str, tags: list[str]) -> dict | None:
    clean_tags = sorted({str(t).strip().lstrip("#").lower() for t in tags if str(t).strip()})[:12]
    with creator_store.connect() as db:
        cur = db.execute("UPDATE creator_assets SET tags_json=? WHERE id=? AND creator_id=1", (json.dumps(clean_tags, ensure_ascii=False), asset_id))
        if cur.rowcount == 0:
            return None
    return get_asset(asset_id)


def storage_stats() -> dict:
    total_bytes = 0
    file_count = 0
    if MEDIA_ROOT.exists():
        for p in MEDIA_ROOT.rglob("*"):
            if p.is_file():
                try:
                    total_bytes += p.stat().st_size
                    file_count += 1
                except OSError:
                    pass
    all_rows = creator_store.rows("SELECT id, pinned, archived FROM creator_assets WHERE creator_id=1")
    return {
        "total_bytes": total_bytes,
        "total_mb": round(total_bytes / (1024 * 1024), 2),
        "file_count": file_count,
        "asset_count": len(all_rows),
        "pinned_count": sum(1 for r in all_rows if r.get("pinned")),
        "archived_count": sum(1 for r in all_rows if r.get("archived")),
    }


def update_asset_caption(asset_id: str, caption: str) -> dict | None:
    cleaned = caption.strip()
    if not cleaned or len(cleaned) > 2200:
        raise ValueError("Caption must contain 1–2,200 characters.")
    with creator_store.connect() as db:
        cursor = db.execute("UPDATE creator_assets SET caption=? WHERE id=? AND creator_id=1", (cleaned, asset_id))
        if cursor.rowcount == 0:
            return None
    return get_asset(asset_id)


def _remove_asset_files(asset: dict) -> None:
    for relative in asset.get("files", []):
        path = (MEDIA_ROOT / str(relative)).resolve()
        if path.is_relative_to(COLLECTION_ROOT.resolve()) and path.is_file():
            path.unlink(missing_ok=True)
            parent = path.parent
            while parent != COLLECTION_ROOT and parent.is_relative_to(COLLECTION_ROOT):
                try:
                    parent.rmdir()
                except OSError:
                    break
                parent = parent.parent


def delete_asset(asset_id: str) -> bool:
    asset = get_asset(asset_id)
    if not asset:
        return False
    with creator_store.connect() as db:
        has_pending = db.execute("SELECT 1 FROM scheduled_posts WHERE asset_id=? AND status IN ('scheduled','processing') LIMIT 1",
                                 (asset_id,)).fetchone()
        if has_pending:
            raise ValueError("Cancel the scheduled post before deleting this asset.")
        db.execute("DELETE FROM creator_assets WHERE id=? AND creator_id=1", (asset_id,))
    _remove_asset_files(asset)
    return True


def cleanup_expired_assets() -> int:
    """Delete expired collection records/media, preserving pinned, archived, or pending-scheduled assets."""
    now = utc_iso()
    with creator_store.connect() as db:
        expired = db.execute("""SELECT a.* FROM creator_assets a
            WHERE a.creator_id=1 AND a.expires_at<=?
            AND COALESCE(a.pinned, 0) = 0
            AND COALESCE(a.archived, 0) = 0
            AND NOT EXISTS (SELECT 1 FROM scheduled_posts s WHERE s.asset_id=a.id AND s.status IN ('scheduled','processing'))""",
            (now,)).fetchall()
        for row in expired:
            asset = dict(row)
            try:
                asset["files"] = json.loads(asset.pop("files_json", "[]"))
            except (TypeError, json.JSONDecodeError):
                asset["files"] = []
            db.execute("DELETE FROM creator_assets WHERE id=? AND creator_id=1", (asset["id"],))
            _remove_asset_files(asset)
    return len(expired)


def list_scheduled_posts() -> list[dict]:
    from backend.services import cloud_schedule

    if cloud_schedule.is_cloud_enabled():
        try:
            cloud_rows = cloud_schedule.list_status(limit=50)
            by_id = {int(c["id"]): c for c in cloud_rows if c.get("id") is not None}
            if by_id:
                with creator_store.connect() as db:
                    local_cloud = db.execute(
                        "SELECT id,cloud_row_id,status FROM scheduled_posts WHERE creator_id=1 AND executor='cloud' AND cloud_row_id IS NOT NULL"
                    ).fetchall()
                    now = utc_iso()
                    for lr in local_cloud:
                        crow = by_id.get(int(lr["cloud_row_id"]))
                        if not crow:
                            continue
                        new_state = str(crow.get("state") or lr["status"])
                        db.execute(
                            "UPDATE scheduled_posts SET status=?,scheduled_at=?,remote_id=?,permalink=?,last_error=?,updated_at=? WHERE id=?",
                            (
                                new_state,
                                str(crow.get("publish_at") or ""),
                                str(crow.get("remote_id") or ""),
                                str(crow.get("permalink") or ""),
                                str(crow.get("last_error") or ""),
                                now,
                                lr["id"],
                            ),
                        )
        except Exception:
            pass

    return creator_store.rows("""SELECT s.*,a.title,a.kind,a.expires_at FROM scheduled_posts s
        LEFT JOIN creator_assets a ON a.id=s.asset_id
        WHERE s.creator_id=1 AND s.status IN (
            'scheduled','creating','publishing','processing','published',
            'failed','blocked','missed','cancelled','unknown','dry_run_ok'
        )
        ORDER BY s.scheduled_at DESC LIMIT 100""")


def schedule_asset(
    asset_id: str,
    scheduled_at: datetime,
    caption: str | None = None,
    *,
    permission_status: str = "own_content",
    source_creator: str | None = None,
    source_url: str | None = None,
    proof_note: str | None = None,
    dry_run: bool = False,
    require_confirm: bool = False,
) -> dict:
    from backend.services import cloud_schedule

    asset = get_asset(asset_id)
    if not asset or asset["expires_at"] <= utc_iso():
        raise ValueError("This collection item expired. Save it again before scheduling.")
    if asset["kind"] not in {"carousel", "clip", "reel"}:
        raise ValueError("Only a rendered carousel or video can be scheduled to Instagram.")
    if asset.get("published_at"):
        raise ValueError("This collection item was already published to Instagram.")
    if scheduled_at.tzinfo is None:
        raise ValueError("Choose a date and time with a timezone.")
    scheduled_at = scheduled_at.astimezone(timezone.utc)
    if scheduled_at <= utc_now() + timedelta(seconds=30):
        raise ValueError("Choose a future date and time at least 30 seconds from now.")
    final_caption = (caption if caption is not None else asset["caption"]).strip()
    if not final_caption or len(final_caption) > 2200:
        raise ValueError("Scheduled Instagram captions must contain 1–2,200 characters.")

    use_cloud = asset["kind"] in {"reel", "clip"} and cloud_schedule.is_cloud_enabled()
    if permission_status not in cloud_schedule.ALLOWED_PERMISSIONS:
        raise ValueError("Permission not granted: only 'own_content' or 'granted' posts can be scheduled.")

    now = utc_iso()
    sched_iso = utc_iso(scheduled_at)
    with creator_store.connect() as db:
        existing = db.execute(
            "SELECT id FROM scheduled_posts WHERE asset_id=? AND creator_id=1 AND status IN ('scheduled','creating','publishing','processing') LIMIT 1",
            (asset_id,),
        ).fetchone()
        if existing:
            raise ValueError("This item already has an active scheduled post. Cancel it first to reschedule.")

    cloud_row_id: int | None = None
    executor = "local"
    if use_cloud:
        files = asset.get("files") or []
        if len(files) != 1:
            raise ValueError("A scheduled cloud Reel needs a single rendered video file.")
        candidate = Path(files[0])
        local_path = (MEDIA_ROOT / candidate).resolve()
        if candidate.is_absolute() or ".." in candidate.parts or not local_path.is_relative_to(COLLECTION_ROOT.resolve()) or not local_path.is_file():
            raise ValueError("The saved video file for this Reel is missing from collection storage.")
        cloud_row_id = cloud_schedule.schedule_reel(
            local_path,
            final_caption,
            sched_iso,
            asset.get("title") or "Scheduled Reel",
            permission_status,
            source_creator=source_creator,
            source_url=source_url,
            proof_note=proof_note,
            dry_run=dry_run,
        )
        executor = "cloud"

    with creator_store.connect() as db:
        cursor = db.execute(
            """INSERT INTO scheduled_posts
               (asset_id,platform,scheduled_at,caption,status,executor,cloud_row_id,permission_status,dry_run,require_confirm,created_at,updated_at)
               VALUES (?, 'instagram', ?, ?, 'scheduled', ?, ?, ?, ?, ?, ?, ?)""",
            (asset_id, sched_iso, final_caption, executor, cloud_row_id, permission_status, int(bool(dry_run)), int(bool(require_confirm)), now, now),
        )
        row = db.execute("SELECT * FROM scheduled_posts WHERE id=?", (cursor.lastrowid,)).fetchone()
    return dict(row)


def confirm_scheduled_post(schedule_id: int) -> dict | None:
    now = utc_iso()
    with creator_store.connect() as db:
        cur = db.execute(
            "UPDATE scheduled_posts SET confirmed_at=?, updated_at=? WHERE id=? AND creator_id=1",
            (now, now, schedule_id),
        )
        if cur.rowcount == 0:
            return None
        row = db.execute("SELECT * FROM scheduled_posts WHERE id=?", (schedule_id,)).fetchone()
    return dict(row) if row else None


def run_due_prechecks(window_minutes: int = 15) -> int:
    """Run dry-run preflight checks 1-15 minutes before local scheduled slots."""
    from backend.services.instagram import validate_reel_file

    now_dt = utc_now()
    horizon = utc_iso(now_dt + timedelta(minutes=window_minutes))
    now_iso = utc_iso(now_dt)
    due = creator_store.rows(
        """SELECT s.* FROM scheduled_posts s
           WHERE s.creator_id=1 AND s.executor!='cloud' AND s.status='scheduled'
             AND COALESCE(s.precheck_status, '')=''
             AND s.scheduled_at>? AND s.scheduled_at<=?
           ORDER BY s.scheduled_at ASC LIMIT 5""",
        (now_iso, horizon),
    )
    checked = 0
    for sched in due:
        asset = get_asset(sched["asset_id"])
        status = "ok"
        err = ""
        try:
            if not asset:
                raise RuntimeError("Saved Vault asset is missing")
            if sched.get("permission_status") not in {"own_content", "granted"}:
                raise RuntimeError("Permission gate blocked: permission_status is not granted/own_content")
            files = asset.get("files") or []
            if not files:
                raise RuntimeError("No media files attached")
            for rel in files:
                p = (MEDIA_ROOT / rel).resolve()
                if not p.is_file():
                    raise RuntimeError(f"Media file missing: {rel}")
            if asset["kind"] in {"reel", "clip"} and len(files) == 1:
                validate_reel_file((MEDIA_ROOT / files[0]).resolve())
            elif asset["kind"] == "carousel" and not (2 <= len(files) <= 10):
                raise RuntimeError("Carousel requires 2-10 JPEG slides")
        except Exception as exc:
            status = "failed"
            err = str(exc)[:400]
        with creator_store.connect() as db:
            db.execute(
                "UPDATE scheduled_posts SET precheck_status=?, precheck_at=?, precheck_error=?, updated_at=? WHERE id=?",
                (status, now_iso, err, now_iso, sched["id"]),
            )
        checked += 1
    return checked


def cancel_scheduled_post(schedule_id: int) -> bool:
    from backend.services import cloud_schedule

    with creator_store.connect() as db:
        row = db.execute(
            "SELECT id,executor,cloud_row_id,status FROM scheduled_posts WHERE id=? AND creator_id=1",
            (schedule_id,),
        ).fetchone()
        if not row or row["status"] not in {"scheduled", "blocked", "missed"}:
            return False
        if row["executor"] == "cloud" and row["cloud_row_id"] is not None:
            cloud_schedule.cancel(int(row["cloud_row_id"]))
        cursor = db.execute(
            "UPDATE scheduled_posts SET status='cancelled',updated_at=? WHERE id=? AND creator_id=1 AND status IN ('scheduled','blocked','missed')",
            (utc_iso(), schedule_id),
        )
        return cursor.rowcount > 0


def reschedule_scheduled_post(schedule_id: int, scheduled_at: datetime) -> dict:
    from backend.services import cloud_schedule

    if scheduled_at.tzinfo is None:
        raise ValueError("Choose a date and time with a timezone.")
    scheduled_at = scheduled_at.astimezone(timezone.utc)
    if scheduled_at <= utc_now() + timedelta(seconds=30):
        raise ValueError("Choose a future date and time at least 30 seconds from now.")
    sched_iso = utc_iso(scheduled_at)
    now = utc_iso()
    with creator_store.connect() as db:
        row = db.execute(
            "SELECT * FROM scheduled_posts WHERE id=? AND creator_id=1",
            (schedule_id,),
        ).fetchone()
        if not row or row["status"] not in {"scheduled", "blocked", "missed"}:
            raise ValueError("Only pending, blocked, or missed scheduled posts can be rescheduled.")
        if row["executor"] == "cloud" and row["cloud_row_id"] is not None:
            cloud_schedule.reschedule(int(row["cloud_row_id"]), sched_iso)
        db.execute(
            "UPDATE scheduled_posts SET status='scheduled',scheduled_at=?,last_error='',updated_at=? WHERE id=? AND creator_id=1",
            (sched_iso, now, schedule_id),
        )
        updated = db.execute("SELECT * FROM scheduled_posts WHERE id=?", (schedule_id,)).fetchone()
    return dict(updated)


def _publish_asset(asset_id: str, caption: str, *, allow_expired: bool = False) -> dict:
    asset = get_asset(asset_id)
    if not asset:
        raise RuntimeError("The saved media for this post is missing.")
    if not allow_expired and asset["expires_at"] <= utc_iso():
        raise RuntimeError("This collection item expired. Save it again before posting.")
    if asset.get("published_at"):
        return {"remote_id": asset["remote_id"], "permalink": asset["permalink"], "already_published": True}
    from backend.services.instagram import post_carousel, post_reel, upload_to_public_url, validate_reel_file

    paths = []
    for relative in asset["files"]:
        candidate = Path(relative)
        local_path = (MEDIA_ROOT / candidate).resolve()
        if candidate.is_absolute() or ".." in candidate.parts or not local_path.is_relative_to(COLLECTION_ROOT.resolve()) or not local_path.is_file():
            raise RuntimeError("A saved media file is missing or has an invalid path.")
        paths.append(local_path)
    if asset["kind"] == "carousel":
        if not 2 <= len(paths) <= 10:
            raise RuntimeError("Instagram carousels need 2–10 saved JPEG slides.")
        media_urls = [upload_to_public_url(str(path)) for path in paths]
        remote_id, permalink = post_carousel(media_urls, caption)
        calendar_platform = "instagram_carousel"
    else:
        if len(paths) != 1:
            raise RuntimeError("A saved Reel must have exactly one video file.")
        validate_reel_file(paths[0])
        remote_id, permalink = post_reel(upload_to_public_url(str(paths[0])), caption)
        calendar_platform = "instagram_reel"

    with creator_store.connect() as db:
        cursor = db.execute("""INSERT INTO calendar_items
            (slot_date,slot_time,platform,topic,status,content) VALUES (?,?,?,?,?,?)""",
            (utc_now().date().isoformat(), utc_now().strftime("%H:%M"), calendar_platform,
             asset["title"], "published", caption))
        db.execute("""INSERT INTO published_posts
            (calendar_item_id,platform,remote_id,permalink,caption) VALUES (?, 'instagram', ?, ?, ?)""",
            (cursor.lastrowid, remote_id, permalink, caption))
        db.execute("UPDATE creator_assets SET caption=?,published_at=?,remote_id=?,permalink=? WHERE id=? AND creator_id=1",
                   (caption, utc_iso(), str(remote_id), permalink or "", asset_id))
    return {"remote_id": str(remote_id), "permalink": permalink or "", "already_published": False}


def publish_asset(asset_id: str, caption: str | None = None) -> dict:
    asset = get_asset(asset_id)
    if not asset:
        raise RuntimeError("Collection item not found.")
    return _publish_asset(asset_id, (caption if caption is not None else asset["caption"]).strip())


def process_due_scheduled_post() -> bool:
    """Claim and process at most one due post; enforces permission, confirm gate, and single retry."""
    cleanup_expired_assets()
    run_due_prechecks()
    now = utc_iso()
    with creator_store.connect() as db:
        row = db.execute("""SELECT * FROM scheduled_posts
            WHERE executor != 'cloud' AND status='scheduled' AND scheduled_at<=?
              AND (COALESCE(require_confirm, 0)=0 OR COALESCE(confirmed_at, '')!='')
            ORDER BY scheduled_at,id LIMIT 1""", (now,)).fetchone()
        if not row:
            return False
        schedule = dict(row)
        if schedule.get("permission_status") not in {"own_content", "granted"}:
            db.execute(
                "UPDATE scheduled_posts SET status='blocked',last_error='Permission gate: pending or denied',updated_at=? WHERE id=?",
                (now, schedule["id"]),
            )
            return True
        cursor = db.execute("UPDATE scheduled_posts SET status='processing',attempts=attempts+1,updated_at=? WHERE id=? AND executor != 'cloud' AND status='scheduled'",
                            (now, schedule["id"]))
        if cursor.rowcount != 1:
            return False
    try:
        result = _publish_asset(schedule["asset_id"], schedule["caption"], allow_expired=True)
    except Exception as exc:
        message = str(exc)
        for secret in (settings.IG_TOKEN, settings.SUPABASE_URL, settings.SUPABASE_KEY):
            if secret:
                message = message.replace(secret, "[redacted]")
        with creator_store.connect() as db:
            db.execute("UPDATE scheduled_posts SET status='failed',last_error=?,updated_at=? WHERE id=?",
                       (message[:800], utc_iso(), schedule["id"]))
    else:
        with creator_store.connect() as db:
            db.execute("UPDATE scheduled_posts SET status='published',last_error='',remote_id=?,permalink=?,updated_at=? WHERE id=?",
                       (result["remote_id"], result["permalink"], utc_iso(), schedule["id"]))
    cleanup_expired_assets()
    return True


def recover_processing_posts() -> int:
    """Do not blindly retry after restart: the remote publish may have succeeded."""
    with creator_store.connect() as db:
        cursor = db.execute("UPDATE scheduled_posts SET status='failed',last_error=?,updated_at=? WHERE status='processing'",
                            ("Backend restarted during publishing. Check Instagram before scheduling a retry.", utc_iso()))
        return cursor.rowcount
