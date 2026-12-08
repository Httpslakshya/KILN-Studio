"""Small, local-only persistence for Kiln's single-creator workflow."""
import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from backend.config.settings import settings


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    path = Path(settings.CREATOR_DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def init() -> None:
    with connect() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS creator_profile (
            creator_id INTEGER PRIMARY KEY CHECK (creator_id = 1),
            niche TEXT NOT NULL DEFAULT 'AI and technology',
            voice_profile TEXT NOT NULL DEFAULT '{}',
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        INSERT OR IGNORE INTO creator_profile (creator_id) VALUES (1);
        CREATE TABLE IF NOT EXISTS trending_topics (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            creator_id INTEGER NOT NULL DEFAULT 1,
            title TEXT NOT NULL,
            url TEXT NOT NULL DEFAULT '',
            source TEXT NOT NULL DEFAULT '',
            published_at TEXT NOT NULL DEFAULT '',
            score REAL NOT NULL DEFAULT 0,
            niche TEXT NOT NULL DEFAULT '',
            fetched_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (creator_id, url)
        );
        CREATE TABLE IF NOT EXISTS ideas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            creator_id INTEGER NOT NULL DEFAULT 1,
            url TEXT NOT NULL,
            title TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            transcript TEXT NOT NULL DEFAULT '',
            decoded TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (creator_id, url)
        );
        CREATE TABLE IF NOT EXISTS calendar_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            creator_id INTEGER NOT NULL DEFAULT 1,
            slot_date TEXT NOT NULL,
            slot_time TEXT NOT NULL DEFAULT '10:00',
            platform TEXT NOT NULL DEFAULT 'linkedin_post',
            topic TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'planned',
            content TEXT NOT NULL DEFAULT '',
            media_path TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS short_clips (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            creator_id INTEGER NOT NULL DEFAULT 1,
            path TEXT NOT NULL UNIQUE,
            raw_path TEXT NOT NULL DEFAULT '',
            title TEXT NOT NULL DEFAULT '',
            hook TEXT NOT NULL DEFAULT '',
            caption TEXT NOT NULL DEFAULT '',
            meta_json TEXT NOT NULL DEFAULT '{}',
            platform TEXT NOT NULL,
            duration REAL NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS clip_jobs (
            job_id TEXT PRIMARY KEY,
            creator_id INTEGER NOT NULL DEFAULT 1,
            source_name TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'queued',
            progress INTEGER NOT NULL DEFAULT 0,
            message TEXT NOT NULL DEFAULT 'Queued for local processing',
            error TEXT NOT NULL DEFAULT '',
            clips_json TEXT NOT NULL DEFAULT '[]',
            phase TEXT NOT NULL DEFAULT '',
            eta_seconds REAL NOT NULL DEFAULT 0,
            elapsed_seconds REAL NOT NULL DEFAULT 0,
            phase_durations TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS published_posts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            creator_id INTEGER NOT NULL DEFAULT 1,
            calendar_item_id INTEGER NOT NULL,
            platform TEXT NOT NULL,
            remote_id TEXT NOT NULL,
            permalink TEXT NOT NULL DEFAULT '',
            caption TEXT NOT NULL DEFAULT '',
            insights_json TEXT NOT NULL DEFAULT '{}',
            insights_updated_at TEXT NOT NULL DEFAULT '',
            published_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (calendar_item_id, platform)
        );
        CREATE TABLE IF NOT EXISTS creator_assets (
            id TEXT PRIMARY KEY,
            creator_id INTEGER NOT NULL DEFAULT 1,
            kind TEXT NOT NULL,
            title TEXT NOT NULL DEFAULT '',
            caption TEXT NOT NULL DEFAULT '',
            files_json TEXT NOT NULL DEFAULT '[]',
            metadata_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            published_at TEXT NOT NULL DEFAULT '',
            remote_id TEXT NOT NULL DEFAULT '',
            permalink TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS scheduled_posts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            creator_id INTEGER NOT NULL DEFAULT 1,
            asset_id TEXT NOT NULL,
            platform TEXT NOT NULL DEFAULT 'instagram',
            scheduled_at TEXT NOT NULL,
            caption TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'scheduled',
            attempts INTEGER NOT NULL DEFAULT 0,
            last_error TEXT NOT NULL DEFAULT '',
            remote_id TEXT NOT NULL DEFAULT '',
            permalink TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS competitors (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            creator_id INTEGER NOT NULL DEFAULT 1,
            label TEXT NOT NULL,
            feed_url TEXT NOT NULL,
            last_post_count INTEGER NOT NULL DEFAULT 0,
            last_error TEXT NOT NULL DEFAULT '',
            last_checked_at TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (creator_id, feed_url)
        );
        CREATE TABLE IF NOT EXISTS competitor_posts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            competitor_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            url TEXT NOT NULL,
            published_at TEXT NOT NULL DEFAULT '',
            fetched_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (competitor_id, url),
            FOREIGN KEY (competitor_id) REFERENCES competitors(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS creator_settings (
            key TEXT PRIMARY KEY,
            value_json TEXT NOT NULL DEFAULT '{}',
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS series_templates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            creator_id INTEGER NOT NULL DEFAULT 1,
            name TEXT NOT NULL,
            kind TEXT NOT NULL DEFAULT 'reel',
            structure_json TEXT NOT NULL DEFAULT '{}',
            default_preset_json TEXT NOT NULL DEFAULT '{}',
            hashtags_json TEXT NOT NULL DEFAULT '[]',
            cta_variant TEXT NOT NULL DEFAULT 'comment',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (creator_id, name)
        );
        CREATE TABLE IF NOT EXISTS performance_learnings (
            creator_id INTEGER PRIMARY KEY CHECK (creator_id = 1),
            summary_json TEXT NOT NULL DEFAULT '{}',
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS persistent_jobs (
            job_id TEXT PRIMARY KEY,
            creator_id INTEGER NOT NULL DEFAULT 1,
            job_type TEXT NOT NULL,
            payload_json TEXT NOT NULL DEFAULT '{}',
            status TEXT NOT NULL DEFAULT 'queued',
            step TEXT NOT NULL DEFAULT 'queued',
            progress INTEGER NOT NULL DEFAULT 0,
            attempts INTEGER NOT NULL DEFAULT 0,
            timeout_seconds REAL NOT NULL DEFAULT 600,
            error TEXT NOT NULL DEFAULT '',
            result_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS llm_usage_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            provider TEXT NOT NULL,
            model TEXT NOT NULL DEFAULT '',
            role TEXT NOT NULL DEFAULT '',
            phase TEXT NOT NULL DEFAULT '',
            duration_ms INTEGER NOT NULL DEFAULT 0,
            ok INTEGER NOT NULL DEFAULT 1,
            remaining_requests TEXT NOT NULL DEFAULT '',
            remaining_tokens TEXT NOT NULL DEFAULT '',
            error TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_trends_score ON trending_topics(score DESC);
        CREATE INDEX IF NOT EXISTS idx_calendar_date ON calendar_items(slot_date, slot_time);
        CREATE INDEX IF NOT EXISTS idx_assets_expiry ON creator_assets(creator_id, expires_at);
        CREATE INDEX IF NOT EXISTS idx_schedule_due ON scheduled_posts(status, scheduled_at);
        CREATE INDEX IF NOT EXISTS idx_schedule_asset ON scheduled_posts(asset_id, status);
        CREATE INDEX IF NOT EXISTS idx_persistent_jobs_status ON persistent_jobs(status, updated_at);
        CREATE INDEX IF NOT EXISTS idx_llm_usage_created ON llm_usage_events(created_at DESC);
        CREATE TABLE IF NOT EXISTS tts_cache (
            key TEXT PRIMARY KEY,
            path TEXT NOT NULL,
            duration_s REAL NOT NULL DEFAULT 0,
            voice_id TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            last_used_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_tts_cache_lru ON tts_cache(last_used_at ASC);
        """)
        columns = {row[1] for row in db.execute("PRAGMA table_info(calendar_items)")}
        if "media_path" not in columns:
            db.execute("ALTER TABLE calendar_items ADD COLUMN media_path TEXT NOT NULL DEFAULT ''")
        clip_columns = {row[1] for row in db.execute("PRAGMA table_info(short_clips)")}
        for name, definition in {
            "caption": "TEXT NOT NULL DEFAULT ''",
            "raw_path": "TEXT NOT NULL DEFAULT ''",
            "meta_json": "TEXT NOT NULL DEFAULT '{}'",
        }.items():
            if name not in clip_columns:
                db.execute(f"ALTER TABLE short_clips ADD COLUMN {name} {definition}")
        job_columns = {row[1] for row in db.execute("PRAGMA table_info(clip_jobs)")}
        for name, definition in {
            "phase": "TEXT NOT NULL DEFAULT ''", "eta_seconds": "REAL NOT NULL DEFAULT 0",
            "elapsed_seconds": "REAL NOT NULL DEFAULT 0", "phase_durations": "TEXT NOT NULL DEFAULT '{}'",
        }.items():
            if name not in job_columns:
                db.execute(f"ALTER TABLE clip_jobs ADD COLUMN {name} {definition}")
        competitor_columns = {row[1] for row in db.execute("PRAGMA table_info(competitors)")}
        for name, definition in {
            "last_post_count": "INTEGER NOT NULL DEFAULT 0", "last_error": "TEXT NOT NULL DEFAULT ''",
            "last_checked_at": "TEXT NOT NULL DEFAULT ''",
        }.items():
            if name not in competitor_columns:
                db.execute(f"ALTER TABLE competitors ADD COLUMN {name} {definition}")
        published_columns = {row[1] for row in db.execute("PRAGMA table_info(published_posts)")}
        for name, definition in {
            "caption": "TEXT NOT NULL DEFAULT ''", "insights_json": "TEXT NOT NULL DEFAULT '{}'",
            "insights_updated_at": "TEXT NOT NULL DEFAULT ''",
        }.items():
            if name not in published_columns:
                db.execute(f"ALTER TABLE published_posts ADD COLUMN {name} {definition}")
        sched_columns = {row[1] for row in db.execute("PRAGMA table_info(scheduled_posts)")}
        for name, definition in {
            "executor": "TEXT NOT NULL DEFAULT 'local'",
            "cloud_row_id": "INTEGER DEFAULT NULL",
            "permission_status": "TEXT NOT NULL DEFAULT 'own_content'",
            "dry_run": "INTEGER NOT NULL DEFAULT 0",
            "require_confirm": "INTEGER NOT NULL DEFAULT 0",
            "confirmed_at": "TEXT NOT NULL DEFAULT ''",
            "precheck_status": "TEXT NOT NULL DEFAULT ''",
            "precheck_at": "TEXT NOT NULL DEFAULT ''",
            "precheck_error": "TEXT NOT NULL DEFAULT ''",
        }.items():
            if name not in sched_columns:
                db.execute(f"ALTER TABLE scheduled_posts ADD COLUMN {name} {definition}")
        asset_columns = {row[1] for row in db.execute("PRAGMA table_info(creator_assets)")}
        for name, definition in {
            "pinned": "INTEGER NOT NULL DEFAULT 0",
            "archived": "INTEGER NOT NULL DEFAULT 0",
            "tags_json": "TEXT NOT NULL DEFAULT '[]'",
            "content_hash": "TEXT NOT NULL DEFAULT ''",
        }.items():
            if name not in asset_columns:
                db.execute(f"ALTER TABLE creator_assets ADD COLUMN {name} {definition}")
        trend_columns = {row[1] for row in db.execute("PRAGMA table_info(trending_topics)")}
        if "trend_reason" not in trend_columns:
            db.execute("ALTER TABLE trending_topics ADD COLUMN trend_reason TEXT NOT NULL DEFAULT ''")
        if "posted_at_hour" not in published_columns:
            db.execute("ALTER TABLE published_posts ADD COLUMN posted_at_hour INTEGER DEFAULT NULL")
        if "format_kind" not in published_columns:
            db.execute("ALTER TABLE published_posts ADD COLUMN format_kind TEXT NOT NULL DEFAULT ''")


def rows(sql: str, params: tuple[Any, ...] = ()) -> list[dict]:
    with connect() as db:
        return [dict(row) for row in db.execute(sql, params).fetchall()]


def save_topic(topic: dict, niche: str) -> None:
    with connect() as db:
        db.execute("""INSERT INTO trending_topics
          (title,url,source,published_at,score,niche,trend_reason) VALUES (?,?,?,?,?,?,?)
          ON CONFLICT(creator_id,url) DO UPDATE SET title=excluded.title,
          source=excluded.source,published_at=excluded.published_at,
          score=excluded.score,niche=excluded.niche,trend_reason=excluded.trend_reason,
          fetched_at=CURRENT_TIMESTAMP""",
          (topic["title"], topic.get("url", ""), topic.get("source", ""),
           topic.get("published_at", ""), topic.get("score", 0), niche,
           topic.get("trend_reason", "")))


def save_voice_profile(profile: dict) -> None:
    with connect() as db:
        db.execute("UPDATE creator_profile SET voice_profile=?, updated_at=CURRENT_TIMESTAMP WHERE creator_id=1",
                   (json.dumps(profile, ensure_ascii=False),))


def voice_profile() -> dict:
    result = rows("SELECT niche,voice_profile,updated_at FROM creator_profile WHERE creator_id=1")
    if not result:
        return {}
    record = result[0]
    try:
        record["voice_profile"] = json.loads(record["voice_profile"])
    except (TypeError, json.JSONDecodeError):
        record["voice_profile"] = {}
    return record


def create_clip_job(job_id: str, source_name: str) -> None:
    with connect() as db:
        db.execute("INSERT INTO clip_jobs (job_id,source_name) VALUES (?,?)", (job_id, source_name))


def update_clip_job(job_id: str, *, status: str, progress: int, message: str,
                    error: str = "", clips: list[dict] | None = None,
                    phase: str = "", eta_seconds: float = 0, elapsed_seconds: float = 0,
                    phase_durations: dict | None = None) -> None:
    with connect() as db:
        db.execute("""UPDATE clip_jobs SET status=?,progress=?,message=?,error=?,clips_json=?,
                  phase=?,eta_seconds=?,elapsed_seconds=?,phase_durations=?,updated_at=CURRENT_TIMESTAMP
                  WHERE job_id=? AND creator_id=1""",
                   (status, max(0, min(100, int(progress))), message, error,
                    json.dumps(clips or [], ensure_ascii=False), phase, max(0, eta_seconds),
                    max(0, elapsed_seconds), json.dumps(phase_durations or {}, ensure_ascii=False), job_id))


def clip_job(job_id: str) -> dict | None:
    result = rows("SELECT * FROM clip_jobs WHERE job_id=? AND creator_id=1", (job_id,))
    if not result:
        return None
    job = result[0]
    try:
        job["clips"] = json.loads(job.pop("clips_json", "[]"))
    except (TypeError, json.JSONDecodeError):
        job["clips"] = []
    try:
        job["phase_durations"] = json.loads(job.get("phase_durations") or "{}")
    except (TypeError, json.JSONDecodeError):
        job["phase_durations"] = {}
    return job


def recover_interrupted_clip_jobs() -> int:
    """Mark jobs left active by a backend restart so the UI never polls forever."""
    with connect() as db:
        cursor = db.execute("""UPDATE clip_jobs SET status='failed', progress=100,
            message='Backend restarted before this clip job finished',
            error='The local processing task was interrupted. Upload the video again to retry.',
            updated_at=CURRENT_TIMESTAMP WHERE status IN ('queued','processing') AND creator_id=1""")
        return cursor.rowcount


def get_setting(key: str, default: Any = None) -> Any:
    result = rows("SELECT value_json FROM creator_settings WHERE key=?", (key,))
    if not result:
        return default
    try:
        return json.loads(result[0]["value_json"])
    except (TypeError, json.JSONDecodeError):
        return default


def set_setting(key: str, value: Any) -> Any:
    with connect() as db:
        db.execute(
            """INSERT INTO creator_settings (key, value_json, updated_at)
               VALUES (?, ?, CURRENT_TIMESTAMP)
               ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json, updated_at=CURRENT_TIMESTAMP""",
            (key, json.dumps(value, ensure_ascii=False)),
        )
    return value


def record_llm_usage(
    provider: str,
    model: str = "",
    role: str = "",
    phase: str = "",
    duration_ms: int = 0,
    ok: bool = True,
    remaining_requests: str = "",
    remaining_tokens: str = "",
    error: str = "",
) -> None:
    try:
        with connect() as db:
            db.execute(
                """INSERT INTO llm_usage_events
                   (provider, model, role, phase, duration_ms, ok, remaining_requests, remaining_tokens, error)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (provider, model, role, phase, max(0, int(duration_ms)), 1 if ok else 0,
                 str(remaining_requests or ""), str(remaining_tokens or ""), str(error or "")[:300]),
            )
    except Exception:
        pass


def usage_summary(limit: int = 25) -> dict:
    by_provider = rows("""
        SELECT provider,
               COUNT(*) AS calls,
               SUM(CASE WHEN ok=1 THEN 1 ELSE 0 END) AS succeeded,
               ROUND(AVG(duration_ms), 1) AS avg_ms
        FROM llm_usage_events
        WHERE created_at >= datetime('now', '-24 hours')
        GROUP BY provider
    """)
    latest_quota = {}
    for prov in ("groq", "gemini", "ollama"):
        latest = rows(
            "SELECT model, remaining_requests, remaining_tokens, created_at FROM llm_usage_events "
            "WHERE provider=? AND (remaining_requests!='' OR remaining_tokens!='') "
            "ORDER BY id DESC LIMIT 1",
            (prov,),
        )
        if latest:
            latest_quota[prov] = latest[0]
    by_phase = rows("""
        SELECT COALESCE(NULLIF(phase,''), role, 'general') AS phase,
               COUNT(*) AS calls,
               ROUND(AVG(duration_ms), 1) AS avg_ms,
               MAX(duration_ms) AS max_ms
        FROM llm_usage_events
        WHERE created_at >= datetime('now', '-24 hours')
        GROUP BY COALESCE(NULLIF(phase,''), role, 'general')
        ORDER BY avg_ms DESC
    """)
    recent_jobs = rows(
        "SELECT job_id, job_type, status, step, progress, attempts, error, created_at, updated_at "
        "FROM persistent_jobs WHERE creator_id=1 ORDER BY updated_at DESC LIMIT ?",
        (limit,),
    )
    return {
        "providers_24h": by_provider,
        "quotas": latest_quota,
        "phase_timings_24h": by_phase,
        "recent_jobs": recent_jobs,
    }


def create_persistent_job(
    job_id: str,
    job_type: str,
    payload: dict | None = None,
    *,
    step: str = "queued",
    timeout_seconds: float = 600.0,
) -> dict:
    with connect() as db:
        db.execute(
            """INSERT OR REPLACE INTO persistent_jobs
               (job_id, creator_id, job_type, payload_json, status, step, progress, attempts, timeout_seconds, error, result_json, created_at, updated_at)
               VALUES (?, 1, ?, ?, 'queued', ?, 0, 0, ?, '', '{}', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)""",
            (job_id, job_type, json.dumps(payload or {}, ensure_ascii=False), step, float(timeout_seconds)),
        )
    return get_persistent_job(job_id) or {}


def update_persistent_job(
    job_id: str,
    *,
    status: str | None = None,
    step: str | None = None,
    progress: int | None = None,
    attempts: int | None = None,
    error: str | None = None,
    result: dict | None = None,
) -> None:
    fields: list[str] = ["updated_at=CURRENT_TIMESTAMP"]
    params: list[Any] = []
    for col, val in (("status", status), ("step", step), ("progress", progress), ("attempts", attempts), ("error", error)):
        if val is not None:
            fields.append(f"{col}=?")
            params.append(val)
    if result is not None:
        fields.append("result_json=?")
        params.append(json.dumps(result, ensure_ascii=False))
    params.append(job_id)
    with connect() as db:
        db.execute(f"UPDATE persistent_jobs SET {', '.join(fields)} WHERE job_id=? AND creator_id=1", tuple(params))


def _parse_job(row: dict) -> dict:
    for src, dst in (("payload_json", "payload"), ("result_json", "result")):
        try:
            row[dst] = json.loads(row.pop(src, "{}") or "{}")
        except (TypeError, json.JSONDecodeError):
            row[dst] = {}
    return row


def get_persistent_job(job_id: str) -> dict | None:
    result = rows("SELECT * FROM persistent_jobs WHERE job_id=? AND creator_id=1", (job_id,))
    return _parse_job(result[0]) if result else None


def list_persistent_jobs(status: str | None = None, limit: int = 30) -> list[dict]:
    if status:
        result = rows(
            "SELECT * FROM persistent_jobs WHERE creator_id=1 AND status=? ORDER BY updated_at DESC LIMIT ?",
            (status, limit),
        )
    else:
        result = rows(
            "SELECT * FROM persistent_jobs WHERE creator_id=1 ORDER BY updated_at DESC LIMIT ?",
            (limit,),
        )
    return [_parse_job(item) for item in result]


def mark_timed_out_jobs() -> int:
    with connect() as db:
        cursor = db.execute(
            """UPDATE persistent_jobs
               SET status='timeout', error='Job exceeded configured timeout and can be resumed', updated_at=CURRENT_TIMESTAMP
               WHERE creator_id=1 AND status IN ('queued','running')
                 AND (strftime('%s','now') - strftime('%s', updated_at)) > timeout_seconds"""
        )
        return cursor.rowcount


def list_series_templates() -> list[dict]:
    items = rows("SELECT * FROM series_templates WHERE creator_id=1 ORDER BY updated_at DESC, id DESC")
    for item in items:
        for src, dst, default in (
            ("structure_json", "structure", {}),
            ("default_preset_json", "default_preset", {}),
            ("hashtags_json", "hashtags", []),
        ):
            try:
                item[dst] = json.loads(item.pop(src, "") or json.dumps(default))
            except (TypeError, json.JSONDecodeError):
                item[dst] = default
    return items


def save_series_template(
    name: str,
    *,
    kind: str = "reel",
    structure: dict | None = None,
    default_preset: dict | None = None,
    hashtags: list[str] | None = None,
    cta_variant: str = "comment",
) -> dict:
    clean_name = name.strip()[:120]
    if not clean_name:
        raise ValueError("Series template name is required")
    with connect() as db:
        db.execute(
            """INSERT INTO series_templates
               (creator_id, name, kind, structure_json, default_preset_json, hashtags_json, cta_variant, updated_at)
               VALUES (1, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
               ON CONFLICT(creator_id, name) DO UPDATE SET
                 kind=excluded.kind,
                 structure_json=excluded.structure_json,
                 default_preset_json=excluded.default_preset_json,
                 hashtags_json=excluded.hashtags_json,
                 cta_variant=excluded.cta_variant,
                 updated_at=CURRENT_TIMESTAMP""",
            (
                clean_name,
                kind,
                json.dumps(structure or {}, ensure_ascii=False),
                json.dumps(default_preset or {}, ensure_ascii=False),
                json.dumps((hashtags or [])[:5], ensure_ascii=False),
                cta_variant or "comment",
            ),
        )
    return next(item for item in list_series_templates() if item["name"] == clean_name)


def delete_series_template(template_id: int) -> bool:
    with connect() as db:
        cur = db.execute("DELETE FROM series_templates WHERE id=? AND creator_id=1", (template_id,))
        return cur.rowcount > 0


def save_performance_learnings(summary: dict) -> dict:
    with connect() as db:
        db.execute(
            """INSERT INTO performance_learnings (creator_id, summary_json, updated_at)
               VALUES (1, ?, CURRENT_TIMESTAMP)
               ON CONFLICT(creator_id) DO UPDATE SET summary_json=excluded.summary_json, updated_at=CURRENT_TIMESTAMP""",
            (json.dumps(summary, ensure_ascii=False),),
        )
    return get_performance_learnings()


def get_performance_learnings() -> dict:
    res = rows("SELECT summary_json, updated_at FROM performance_learnings WHERE creator_id=1")
    if not res:
        return {}
    try:
        data = json.loads(res[0]["summary_json"] or "{}")
    except (TypeError, json.JSONDecodeError):
        data = {}
    if data:
        data["updated_at"] = res[0]["updated_at"]
    return data


def backup_sqlite_db(max_backups: int | None = None) -> dict:
    """Create a consistent SQLite backup using sqlite3's online backup API and prune old backups."""
    from datetime import datetime, timezone

    src_path = Path(settings.CREATOR_DB_PATH)
    if not src_path.is_file():
        return {"created": False, "path": "", "backups": []}
    keep = max(1, int(max_backups or settings.SQLITE_BACKUP_RETENTION))
    backup_dir = src_path.parent / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    dst_path = backup_dir / f"kiln_creator-{stamp}.db"
    src_conn = sqlite3.connect(src_path, timeout=15)
    dst_conn = sqlite3.connect(dst_path)
    try:
        src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
        src_conn.close()
    backups = sorted(backup_dir.glob("kiln_creator-*.db"), key=lambda p: p.stat().st_mtime, reverse=True)
    for stale in backups[keep:]:
        stale.unlink(missing_ok=True)
    kept = sorted(backup_dir.glob("kiln_creator-*.db"), key=lambda p: p.stat().st_mtime, reverse=True)
    return {
        "created": True,
        "path": str(dst_path),
        "size_bytes": dst_path.stat().st_size,
        "backups": [{"name": p.name, "size_bytes": p.stat().st_size} for p in kept],
    }


def list_sqlite_backups() -> list[dict]:
    backup_dir = Path(settings.CREATOR_DB_PATH).parent / "backups"
    if not backup_dir.is_dir():
        return []
    kept = sorted(backup_dir.glob("kiln_creator-*.db"), key=lambda p: p.stat().st_mtime, reverse=True)
    return [{"name": p.name, "size_bytes": p.stat().st_size, "path": str(p)} for p in kept]


init()
