"""Local, single-creator endpoints for Kiln Studio."""
import json
import re
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, Request, UploadFile
from pydantic import BaseModel, Field

from backend.config.settings import settings
from backend.models.schemas import error_response, success_response
from backend.services import creator_store
from backend.api.auth import active_sessions
from backend.services.user_service import user_service
from backend.utils.logging_config import logger


def require_creator_session(request: Request) -> None:
    session_id = request.cookies.get("session_id") or request.headers.get("x-session-id", "")
    if not session_id:
        raise HTTPException(status_code=401, detail="Sign in to use Creator Studio")
    email = session_id.strip().lower()
    known_user = user_service.get_user_by_email(email)
    allowed_guest = email in {"guest@docmind.local", "guest@kiln.local", "demo@kiln.local", "new-user@docmind.local"}
    if session_id not in active_sessions and not known_user and not allowed_guest:
        raise HTTPException(status_code=401, detail="Invalid or expired session")
    active_sessions.add(session_id)


router = APIRouter(prefix="/api/creator", tags=["Kiln Creator Studio"], dependencies=[Depends(require_creator_session)])
_TREND_VIEW_CACHE: dict[tuple[str, str, int], tuple[float, dict]] = {}


class VoiceProfileRequest(BaseModel):
    sample_texts: list[str] = Field(..., min_length=3, max_length=4)
    niche: str = Field(default="AI and technology", min_length=2, max_length=120)


class IdeaRequest(BaseModel):
    url: str = Field(..., min_length=8, max_length=2000)
    title: str = Field(default="", max_length=300)
    note: str = Field(default="", max_length=3000)


class DecodeRequest(BaseModel):
    transcript: str = Field(default="", max_length=30000)


class CalendarPlanRequest(BaseModel):
    topics: list[str] = Field(default_factory=list, max_length=14)
    platform: str = Field(default="linkedin_post", max_length=50)
    slots: int = Field(default=3, ge=1, le=7)


class CalendarStatusRequest(BaseModel):
    status: str | None = Field(default=None, pattern="^(planned|draft|approved)$")
    slot_date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    slot_time: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")


class InstagramDraftRequest(BaseModel):
    topic: str = Field(..., min_length=2, max_length=300)
    caption: str = Field(..., min_length=1, max_length=2200)


class AttachClipRequest(BaseModel):
    clip_id: int = Field(..., ge=1)


class InstagramClipPostRequest(BaseModel):
    clip_id: int = Field(..., ge=1)
    caption: str = Field(default="", max_length=2200)


class InstagramCaptionRequest(BaseModel):
    subject: str = Field(..., min_length=2, max_length=300)
    source_text: str = Field(default="", max_length=3000)
    cta_variant: str = Field(default="comment", pattern="^(comment|save|follow|dm|share|none)$")


class CollectionPublishRequest(BaseModel):
    caption: str | None = Field(default=None, max_length=2200)


class CollectionCaptionRequest(BaseModel):
    caption: str = Field(..., min_length=1, max_length=2200)


class CollectionContentRequest(BaseModel):
    topic: str = Field(..., min_length=1, max_length=300)
    caption: str = Field(..., min_length=1, max_length=50000)
    format_type: str = Field(default="article", max_length=60)
    metadata: dict = Field(default_factory=dict)
    tags: list[str] = Field(default_factory=list, max_length=12)


class CollectionScheduleRequest(BaseModel):
    scheduled_at: datetime
    caption: str | None = Field(default=None, max_length=2200)
    permission_status: str = Field(default="own_content", pattern="^(own_content|granted|pending|none)$")
    source_creator: str = Field(default="", max_length=120)
    source_url: str = Field(default="", max_length=1000)
    proof_note: str = Field(default="", max_length=500)
    dry_run: bool = False
    require_confirm: bool = False


class PinArchiveRequest(BaseModel):
    value: bool = True


class TagsRequest(BaseModel):
    tags: list[str] = Field(default_factory=list, max_length=12)


class SeriesTemplateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    kind: str = Field(default="reel", pattern="^(reel|carousel|linkedin_post|thread)$")
    structure: dict = Field(default_factory=dict)
    default_preset: dict = Field(default_factory=dict)
    hashtags: list[str] = Field(default_factory=list, max_length=5)
    cta_variant: str = Field(default="comment", pattern="^(comment|save|follow|dm|share|none)$")


class BatchGenerateRequest(BaseModel):
    days: int = Field(default=5, ge=1, le=7)
    push_telegram: bool = False


class BatchActionRequest(BaseModel):
    idx: int = Field(..., ge=0)
    action: str = Field(..., pattern="^(approve|skip|regen)$")


class CollectionRescheduleRequest(BaseModel):
    scheduled_at: datetime


class CompetitorRequest(BaseModel):
    label: str = Field(..., min_length=2, max_length=120)
    feed_url: str = Field(..., min_length=2, max_length=2000)


def _configured_providers() -> dict:
    has_public_media = bool(
        settings.PUBLIC_BASE_URL.startswith("https://")
        or (settings.SUPABASE_URL and settings.SUPABASE_KEY)
    )
    configured = {
        "ollama": {"configured": True, "model": settings.OLLAMA_MODEL, "local": True},
        "groq": {"configured": bool(settings.groq_keys), "model": settings.GROQ_MODEL, "local": False},
        "gemini": {"configured": bool(settings.GEMINI_API_KEY), "model": settings.GEMINI_MODEL, "local": False},
        "instagram": {"configured": bool(settings.IG_USER_ID and settings.IG_TOKEN and has_public_media), "model": settings.GRAPH_VERSION, "local": False},
        "voicefinder": {"configured": bool(settings.VOICEFINDER_API_KEY), "model": "voyager-1 (Bernard)", "local": False},
    }
    if settings.KILN_ALLOW_PAID_PROVIDERS:
        configured["openrouter"] = {"configured": bool(settings.OPENROUTER_API_KEY), "model": "configured", "local": False}
    orders = {
        "researcher": settings.KILN_LLM_ORDER_RESEARCHER,
        "verifier": settings.KILN_LLM_ORDER_VERIFIER,
        "writer": settings.KILN_LLM_ORDER_WRITER,
        "editor": settings.KILN_LLM_ORDER_EDITOR,
        "repurposer": settings.KILN_LLM_ORDER_REPURPOSER,
        "general": settings.KILN_LLM_ORDER_GENERAL,
    }
    return {
        "providers": [{"provider": name, **configured[name]} for name in configured],
        "orders": {task: [name.strip().lower() for name in order.split(",") if name.strip() and name.strip().lower() in configured]
                   for task, order in orders.items()},
    }


@router.get("/providers")
def providers_status():
    """Report provider names and configuration state, never credentials."""
    return success_response({
        **_configured_providers(),
        "paid_providers_enabled": settings.KILN_ALLOW_PAID_PROVIDERS,
        "cost_mode": "local_and_configured_free_tier_providers",
    })


@router.get("/trending")
def trending(niche: str = Query(default="AI and technology", min_length=2, max_length=120), limit: int = Query(default=20, ge=1, le=50), region: str = Query(default="IN", min_length=2, max_length=2, pattern="^[A-Za-z]{2}$")):
    """Fetch trends/news independently from public feeds and configured free-tier APIs."""
    import time
    cache_key = (niche.strip().casefold(), region.upper(), limit)
    cached = _TREND_VIEW_CACHE.get(cache_key)
    if cached and time.monotonic() - cached[0] < 600:
        return success_response(cached[1])
    try:
        from backend.services.live_rag.ingestion.rss_fetcher import LiveRSSFetcher
        items, sources = LiveRSSFetcher().fetch_all(niche, max_items=limit, region=region.upper())
    except Exception as exc:
        return error_response(f"Could not fetch trend sources: {exc}", status_code=502)
    now = datetime.now(timezone.utc)
    # Ask the configured local/free-tier model to discard unrelated headlines.
    niche_filter_status = {"source": "Niche filter", "status": "ok", "count": 0, "items": 0}
    if items:
        try:
            import json
            from backend.services.rag import call_llm
            candidates = [{"id": index, "title": item.get("title", ""), "source": item.get("source_name", "")}
                          for index, item in enumerate(items)]
            prompt = ("Select only items genuinely relevant to the creator niche. Exclude entertainment, sports, or unrelated viral topics "
                      "unless the niche explicitly includes them. Return JSON only: {\"keep\":[integer ids]}. Do not invent ids.")
            raw = call_llm(prompt, f"Niche: {niche}\nItems: {json.dumps(candidates, ensure_ascii=False)}", role="researcher")
            raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip(), flags=re.IGNORECASE)
            keep = set(json.loads(raw).get("keep", []))
            items = [item for index, item in enumerate(items) if index in keep]
            niche_filter_status["count"] = niche_filter_status["items"] = len(items)
        except Exception as exc:
            logger.warning("Trend niche filter unavailable (%s); applying local entertainment filter", type(exc).__name__)
            entertainment = {"movie", "movies", "film", "films", "trailer", "celebrity", "song", "album", "series", "episode", "cricket", "match", "gaming"}
            niche_terms = set(re.findall(r"[a-z0-9]{3,}", niche.casefold()))
            filtered = [item for item in items if not (set(re.findall(r"[a-z0-9]{3,}", item.get("title", "").casefold())) & entertainment
                                                       - niche_terms)]
            items = filtered
            niche_filter_status.update(status="fallback", count=len(items), items=len(items), message="Model filter unavailable; using local topic exclusions.")
    seen = set()
    ranked = []
    for item in items:
        title = (item.get("title") or "").strip()
        url = (item.get("url") or "").strip()
        if not title or title.casefold() in seen:
            continue
        seen.add(title.casefold())
        published = item.get("published_at", "")
        try:
            published_dt = datetime.fromisoformat(published.replace("Z", "+00:00"))
            if published_dt.tzinfo is None:
                published_dt = published_dt.replace(tzinfo=timezone.utc)
            age_hours = max(0.0, (now - published_dt.astimezone(timezone.utc)).total_seconds() / 3600)
        except (ValueError, AttributeError):
            age_hours = 72.0
        score = round(100 * (0.5 ** (age_hours / 36)), 2)
        if age_hours < 1:
            freshness = f"{max(1, int(age_hours * 60))}m ago"
        elif age_hours < 24:
            freshness = f"{int(round(age_hours))}h ago"
        else:
            freshness = f"{int(round(age_hours / 24))}d ago"
        src_name = item.get("source_name", "") or "Live feed"
        trend_reason = f"{'Breaking velocity' if age_hours <= 6 else 'Active discussion'} on {src_name} · {freshness} (score {score})"
        topic = {"title": title, "url": url, "source": src_name,
                 "published_at": published, "score": score, "niche": niche,
                 "freshness_label": freshness, "trend_reason": trend_reason,
                 "angle": f"What {title} could mean for {niche}"}
        if url:
            creator_store.save_topic(topic, niche)
        ranked.append(topic)
    ranked.sort(key=lambda row: row["score"], reverse=True)
    sources.append(niche_filter_status)
    payload = {"niche": niche, "region": region.upper(), "topics": ranked[:limit], "sources": sources}
    _TREND_VIEW_CACHE[cache_key] = (time.monotonic(), payload)
    return success_response(payload)


@router.get("/trending/saved")
def saved_trends(limit: int = Query(default=50, ge=1, le=100)):
    return success_response({"topics": creator_store.rows(
        "SELECT * FROM trending_topics WHERE creator_id=1 ORDER BY score DESC, fetched_at DESC LIMIT ?", (limit,))})


def _voice_metrics(samples: list[str]) -> dict:
    text = "\n".join(samples)
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
    words = re.findall(r"[\w']+", text, flags=re.UNICODE)
    lower = text.casefold()
    first_person = len(re.findall(r"\b(i|me|my|we|our)\b", lower))
    contractions = len(re.findall(r"\b\w+['’](?:t|re|ve|ll|d|m)\b", lower))
    emoji_count = len(re.findall(r"[^\w\s,.!?;:'\"()\-]", text, flags=re.UNICODE))
    openings = []
    phrase_counts = Counter()
    for sample in samples:
        first_sentence = next((part.strip() for part in re.split(r"(?<=[.!?])\s+", sample) if part.strip()), "")
        if first_sentence:
            openings.append(" ".join(first_sentence.split()[:8]))
        tokens = re.findall(r"[\w']+", sample.casefold())
        phrase_counts.update(" ".join(tokens[i:i + 2]) for i in range(max(0, len(tokens) - 1)))
    return {
        "sample_count": len(samples),
        "average_words_per_sentence": round(len(words) / max(len(sentences), 1), 1),
        "average_sentence_characters": round(sum(map(len, sentences)) / max(len(sentences), 1), 1),
        "first_person_words_per_100": round(first_person * 100 / max(len(words), 1), 1),
        "contractions_per_100": round(contractions * 100 / max(len(words), 1), 1),
        "expressive_symbols_per_1000_chars": round(emoji_count * 1000 / max(len(text), 1), 1),
        "opening_examples": openings[:4],
        "repeated_phrases": [phrase for phrase, count in phrase_counts.most_common(8) if count > 1],
        "samples_saved": False,
        "guidance": "Use these patterns as a writing guide; the source transcripts were not stored.",
    }


@router.post("/voice-profile")
def build_voice_profile(req: VoiceProfileRequest):
    from backend.services.transcription import TranscriptQualityError, validate_transcript
    if any(len(sample.strip()) < 80 for sample in req.sample_texts):
        return error_response("Each of the 3-4 sample transcripts must contain at least 80 characters.", status_code=422)
    try:
        for sample in req.sample_texts:
            validate_transcript(sample)
    except TranscriptQualityError as exc:
        return error_response(str(exc), status_code=422)
    profile = _voice_metrics(req.sample_texts)
    profile["niche"] = req.niche
    creator_store.save_voice_profile(profile)
    with creator_store.connect() as db:
        db.execute("UPDATE creator_profile SET niche=? WHERE creator_id=1", (req.niche,))
    return success_response({"voice_profile": profile}, "Local voice profile saved")


@router.post("/voice-profile/videos")
async def build_voice_profile_from_videos(files: list[UploadFile] = File(...), niche: str = Form(default="AI and technology", min_length=2, max_length=120)):
    """Transcribe 3-4 uploaded samples in memory/temp storage; only metrics persist."""
    import asyncio
    import tempfile
    from backend.services.transcription import transcribe_file
    if not 3 <= len(files) <= 4:
        raise HTTPException(status_code=422, detail="Upload 3 or 4 video samples.")
    samples = []
    try:
        for upload in files:
            suffix = Path(upload.filename or "sample.mp4").suffix[:10] or ".mp4"
            target = tempfile.NamedTemporaryFile(prefix="kiln_voice_", suffix=suffix, delete=False)
            temp_path = Path(target.name)
            try:
                total = 0
                while chunk := await upload.read(1024 * 1024):
                    total += len(chunk)
                    if total > 250 * 1024 * 1024:
                        raise HTTPException(status_code=413, detail="Each voice sample must be 250 MB or smaller.")
                    target.write(chunk)
                target.close()
                try:
                    transcript = await asyncio.to_thread(transcribe_file, temp_path)
                except Exception as exc:
                    from backend.services.transcription import TranscriptQualityError
                    if isinstance(exc, TranscriptQualityError):
                        raise HTTPException(status_code=422, detail=str(exc)) from exc
                    raise HTTPException(status_code=422, detail=f"Could not transcribe a voice sample ({type(exc).__name__}).") from exc
                if len(transcript.text) < 80:
                    raise HTTPException(status_code=422, detail="A sample transcript was too short to build a voice profile.")
                samples.append(transcript.text)
            finally:
                if not target.closed:
                    target.close()
                temp_path.unlink(missing_ok=True)
    finally:
        for upload in files:
            await upload.close()
    profile = _voice_metrics(samples)
    profile["niche"] = niche
    creator_store.save_voice_profile(profile)
    with creator_store.connect() as db:
        db.execute("UPDATE creator_profile SET niche=? WHERE creator_id=1", (niche,))
    return success_response({"voice_profile": profile}, "Local voice profile saved from video samples")


@router.get("/voice-profile")
def get_voice_profile():
    return success_response({"profile": creator_store.voice_profile()})


@router.get("/ideas")
def list_ideas(limit: int = Query(default=50, ge=1, le=100)):
    return success_response({"ideas": creator_store.rows(
        "SELECT id,url,title,note,decoded,created_at FROM ideas WHERE creator_id=1 ORDER BY id DESC LIMIT ?", (limit,))})


@router.post("/ideas")
def save_idea(req: IdeaRequest):
    parsed = urlparse(req.url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return error_response("Idea links must be valid http or https URLs.", status_code=422)
    with creator_store.connect() as db:
        db.execute("INSERT INTO ideas (url,title,note) VALUES (?,?,?) ON CONFLICT(creator_id,url) DO UPDATE SET title=excluded.title,note=excluded.note",
                   (req.url.strip(), req.title.strip(), req.note.strip()))
        row = db.execute("SELECT id,url,title,note,created_at FROM ideas WHERE creator_id=1 AND url=?", (req.url.strip(),)).fetchone()
    return success_response({"idea": dict(row)}, "Idea saved locally")


@router.delete("/ideas/{idea_id}")
def delete_idea(idea_id: int):
    with creator_store.connect() as db:
        cursor = db.execute("DELETE FROM ideas WHERE id=? AND creator_id=1", (idea_id,))
    if not cursor.rowcount:
        raise HTTPException(status_code=404, detail="Idea not found")
    return success_response({"deleted": idea_id})


@router.post("/ideas/{idea_id}/decode")
def decode_idea(idea_id: int, req: DecodeRequest):
    with creator_store.connect() as db:
        row = db.execute("SELECT * FROM ideas WHERE id=? AND creator_id=1", (idea_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Idea not found")
    transcript = req.transcript.strip() or row["note"].strip()
    if not transcript:
        host = (urlparse(row["url"]).hostname or "").lower()
        if host == "instagram.com" or host.endswith(".instagram.com") or host in {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}:
            try:
                from backend.services.reel_transcript import fetch_video_transcript
                transcript = fetch_video_transcript(row["url"])
            except Exception as exc:
                from backend.services.transcription import TranscriptQualityError
                if isinstance(exc, TranscriptQualityError):
                    return error_response(str(exc), status_code=422)
                if host in {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}:
                    try:
                        from backend.services.youtube_transcript import fetch_youtube_transcript
                        transcript = fetch_youtube_transcript(row["url"])
                    except Exception:
                        return error_response(str(exc), status_code=422)
                else:
                    return error_response(str(exc), status_code=422)
        else:
            try:
                from backend.services.youtube_transcript import fetch_youtube_transcript
                transcript = fetch_youtube_transcript(row["url"])
            except Exception as exc:
                return error_response(str(exc), status_code=422)
    from backend.services.ideas import decode_reference
    try:
        decoded = decode_reference(row["title"], row["url"], transcript)
    except Exception as exc:
        from backend.services.transcription import TranscriptQualityError
        if isinstance(exc, TranscriptQualityError):
            return error_response(str(exc), status_code=422)
        raise
    with creator_store.connect() as db:
        db.execute("UPDATE ideas SET transcript=?, decoded=? WHERE id=? AND creator_id=1", (transcript, decoded, idea_id))
    return success_response({"id": idea_id, "analysis": decoded,
                             "claim_check_note": "Claims are extracted for review; this analysis is not independent fact verification."})


@router.post("/calendar/plan")
def plan_calendar(req: CalendarPlanRequest):
    today = date.today()
    topics = [topic.strip() for topic in req.topics if topic.strip()]
    if len(topics) < req.slots:
        saved = creator_store.rows("SELECT title FROM trending_topics WHERE creator_id=1 ORDER BY score DESC LIMIT 50")
        topics.extend(item["title"] for item in saved if item["title"] not in topics)
    recent = {row["topic"].casefold() for row in creator_store.rows(
        "SELECT topic FROM calendar_items WHERE creator_id=1 AND slot_date>=?", ((today - timedelta(days=14)).isoformat(),))}
    topics = [topic for topic in dict.fromkeys(topics) if topic.casefold() not in recent]
    if not topics:
        return error_response("No unused topics available. Refresh trends or provide topics.", status_code=422)
    weekdays = [1, 3, 5, 0, 2, 4, 6]
    created = []
    for index, topic in enumerate(topics[:req.slots]):
        slot_date = today + timedelta(days=(weekdays[index] - today.weekday()) % 7)
        if slot_date == today:
            slot_date += timedelta(days=7)
        with creator_store.connect() as db:
            cursor = db.execute("INSERT INTO calendar_items (slot_date,slot_time,platform,topic) VALUES (?,?,?,?)",
                                (slot_date.isoformat(), "10:00", req.platform, topic))
            created.append(dict(db.execute("SELECT * FROM calendar_items WHERE id=?", (cursor.lastrowid,)).fetchone()))
    return success_response({"items": created}, f"Planned {len(created)} calendar slots")


@router.post("/calendar/from-create")
def prepare_instagram_calendar_draft(req: InstagramDraftRequest):
    """Move a Create caption into calendar review; publishing remains approval-gated."""
    slot = date.today() + timedelta(days=1)
    with creator_store.connect() as db:
        cursor = db.execute("INSERT INTO calendar_items (slot_date,slot_time,platform,topic,status,content) VALUES (?,?,?,?,?,?)",
                            (slot.isoformat(), "10:00", "instagram_reel", req.topic.strip(), "draft", req.caption.strip()))
        item = dict(db.execute("SELECT * FROM calendar_items WHERE id=?", (cursor.lastrowid,)).fetchone())
    return success_response({"item": item}, "Instagram caption saved as a calendar draft. Approve it and attach a Reel before publishing.")


@router.get("/calendar")
def get_calendar(days: int = Query(default=14, ge=1, le=90)):
    end = (date.today() + timedelta(days=days)).isoformat()
    return success_response({"items": creator_store.rows(
        "SELECT c.*,p.permalink FROM calendar_items c LEFT JOIN published_posts p ON p.calendar_item_id=c.id AND p.platform='instagram' WHERE c.creator_id=1 AND c.slot_date BETWEEN ? AND ? ORDER BY c.slot_date,c.slot_time",
        (date.today().isoformat(), end))})


@router.post("/calendar/{item_id}/draft")
def draft_calendar_item(item_id: int):
    """Generate a draft on demand; approval remains a separate manual action."""
    with creator_store.connect() as db:
        item = db.execute("SELECT * FROM calendar_items WHERE id=? AND creator_id=1", (item_id,)).fetchone()
    if not item:
        raise HTTPException(status_code=404, detail="Calendar item not found")
    from backend.services.content_pipeline.orchestrator import MultiAgentContentOrchestrator
    state = MultiAgentContentOrchestrator(max_revisions=0).execute_pipeline(
        item["topic"], target_audience="Creator audience", editorial_tone="Clear, engaging, factual",
        language="English", depth="standard")
    if state.status != "COMPLETED" or not state.final_output:
        return error_response("Draft generation failed. Check the local model and provider configuration.", status_code=502)
    with creator_store.connect() as db:
        db.execute("UPDATE calendar_items SET content=?,status='draft' WHERE id=? AND creator_id=1",
                   (state.final_output, item_id))
    return success_response({"item_id": item_id, "content": state.final_output,
                             "citations": [source.model_dump() for source in state.citations]},
                            "Draft generated; review it before approval")


@router.patch("/calendar/{item_id}")
def set_calendar_status(item_id: int, req: CalendarStatusRequest):
    with creator_store.connect() as db:
        row = db.execute("SELECT * FROM calendar_items WHERE id=? AND creator_id=1", (item_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Calendar item not found")
        if req.status == "approved" and not row["content"].strip():
            return error_response("Generate and review a draft before approving this calendar item.", status_code=409)
        updates: list[str] = []
        params: list = []
        if req.status is not None:
            updates.append("status=?")
            params.append(req.status)
        if req.slot_date is not None:
            updates.append("slot_date=?")
            params.append(req.slot_date)
        if req.slot_time is not None:
            updates.append("slot_time=?")
            params.append(req.slot_time)
        if updates:
            params.append(item_id)
            db.execute(f"UPDATE calendar_items SET {', '.join(updates)} WHERE id=? AND creator_id=1", tuple(params))
        row = db.execute("SELECT * FROM calendar_items WHERE id=? AND creator_id=1", (item_id,)).fetchone()
    return success_response({"item": dict(row)}, "Calendar updated")


@router.post("/calendar/fill-week")
def fill_calendar_week():
    """Fill empty slots over the next 7 days using trends, series templates, and vault drafts."""
    today = date.today()
    week_dates = [(today + timedelta(days=i)).isoformat() for i in range(1, 8)]
    occupied = {
        row["slot_date"]
        for row in creator_store.rows(
            "SELECT slot_date FROM calendar_items WHERE creator_id=1 AND slot_date BETWEEN ? AND ?",
            (week_dates[0], week_dates[-1]),
        )
    }
    empty_dates = [d for d in week_dates if d not in occupied]
    if not empty_dates:
        return success_response({"items": [], "added": 0}, "Every day in the upcoming week already has a planned slot.")
    trends = creator_store.rows("SELECT title FROM trending_topics WHERE creator_id=1 ORDER BY score DESC LIMIT 20")
    series = creator_store.list_series_templates()
    used_topics = {
        str(r["topic"]).casefold()
        for r in creator_store.rows("SELECT topic FROM calendar_items WHERE creator_id=1 AND slot_date>=?", ((today - timedelta(days=14)).isoformat(),))
    }
    candidates = [t["title"] for t in trends if str(t["title"]).casefold() not in used_topics]
    if not candidates:
        niche = creator_store.voice_profile().get("niche") or "AI and technology"
        candidates = [f"{niche}: practical breakdown #{i}" for i in range(1, 8)]
    created = []
    for idx, dt_str in enumerate(empty_dates):
        topic = candidates[idx % len(candidates)]
        ser = series[idx % len(series)] if series else None
        if ser:
            topic = f"[{ser['name']}] {topic}"[:240]
            plat = f"instagram_{ser['kind']}" if ser["kind"] in {"reel", "carousel"} else ser["kind"]
        else:
            plat = "instagram_reel" if idx % 2 == 0 else "instagram_carousel"
        with creator_store.connect() as db:
            cur = db.execute(
                "INSERT INTO calendar_items (slot_date,slot_time,platform,topic,status) VALUES (?,?,?,?,?)",
                (dt_str, "10:00", plat, topic, "planned"),
            )
            created.append(dict(db.execute("SELECT * FROM calendar_items WHERE id=?", (cur.lastrowid,)).fetchone()))
    return success_response({"items": created, "added": len(created)}, f"Filled {len(created)} empty day(s) in your week")


class ClipEditRequest(BaseModel):
    title: str | None = Field(default=None, max_length=140)
    trim_start: float = Field(default=0.0, ge=0.0)
    trim_end: float | None = Field(default=None, gt=0.0)
    template: str | None = Field(default=None, max_length=40)
    layout: str | None = Field(default=None, pattern="^(blur|crop|face_crop)$")
    caption_style: str | None = Field(default=None, pattern="^(classic|highlight|smash|box|push|outline|karaoke|glow|paper|background|bold_pop|yellow_box|clean_bar|none)$")
    caption_position: str | None = Field(default=None, pattern="^(bottom|center|top)$")
    caption_y_pct: int | None = Field(default=None, ge=12, le=88)
    caption_color: str | None = Field(default=None, pattern="^#[0-9a-fA-F]{6}$")
    caption_size: int | None = Field(default=None, ge=42, le=92)
    title_position: str | None = Field(default=None, pattern="^(top|bottom|none)$")
    title_font: str | None = Field(default=None, max_length=40)
    title_size: int | None = Field(default=None, ge=26, le=68)
    page_handle: str | None = Field(default=None, max_length=48)
    speed: float | None = Field(default=None, ge=0.85, le=1.35)
    color_boost: bool | None = None
    filter_preset: str | None = Field(default=None, pattern="^(none|vibrant|warm_cinema|cool_tech|high_contrast|crisp_bw)$")
    progress_bar: bool | None = None
    normalize_audio: bool | None = None
    fade_transitions: bool | None = None
    title_overlay: bool | None = None
    center_foreground: bool | None = None
    subtitles: list[dict] | None = None
    social_caption: str | None = Field(default=None, max_length=2200)


class RenderSelectedClipsRequest(BaseModel):
    job_id: str = Field(..., min_length=8, max_length=64)
    selected_indices: list[int] = Field(..., min_length=1, max_length=10)
    custom_titles: dict[int, str] = Field(default_factory=dict)
    platform: str = Field(default="instagram_reel")
    template: str = Field(default="viral_pop", max_length=40)
    layout: str = Field(default="blur", pattern="^(blur|crop|face_crop)$")
    caption_style: str = Field(default="", max_length=32)
    caption_position: str = Field(default="bottom", pattern="^(bottom|center|top)$")
    caption_y_pct: int | None = Field(default=None, ge=12, le=88)
    caption_color: str = Field(default="#FFE820", pattern="^#[0-9a-fA-F]{6}$")
    caption_size: int = Field(default=64, ge=42, le=92)
    title_position: str = Field(default="top", pattern="^(top|bottom|none)$")
    title_font: str = Field(default="impact", max_length=40)
    title_size: int = Field(default=44, ge=26, le=68)
    page_handle: str = Field(default="", max_length=48)
    speed: float = Field(default=1.0, ge=0.85, le=1.35)
    color_boost: bool = True
    filter_preset: str = Field(default="none", pattern="^(none|vibrant|warm_cinema|cool_tech|high_contrast|crisp_bw)$")
    progress_bar: bool = False
    normalize_audio: bool = False
    fade_transitions: bool = True
    center_foreground: bool = True
    title_overlay: bool = True


@router.post("/shorts/default-preset")
def save_default_short_preset(preset: dict):
    allowed = {"template", "layout", "caption_style", "caption_position", "caption_y_pct",
               "caption_color", "caption_size", "title_position", "title_font", "title_size",
               "page_handle", "speed", "color_boost", "filter_preset", "progress_bar", "normalize_audio"}
    clean = {k: v for k, v in preset.items() if k in allowed}
    saved = creator_store.set_setting("default_clip_preset", clean)
    return success_response({"preset": saved}, "Saved favorite clip preset as default")


@router.get("/shorts/default-preset")
def get_default_short_preset():
    return success_response({"preset": creator_store.get_setting("default_clip_preset", {}) or {}})


@router.get("/shorts/templates")
def list_short_templates():
    from backend.services.shorts import CAPTION_STYLE_CATALOG, FILTER_PRESETS, REEL_TEMPLATES, TITLE_FONTS
    fonts = {key: label for key, (label, _files) in TITLE_FONTS.items()}
    return success_response({
        "templates": REEL_TEMPLATES,
        "fonts": fonts,
        "caption_styles": CAPTION_STYLE_CATALOG,
        "filter_presets": FILTER_PRESETS,
    })


@router.get("/shorts")
def list_shorts(limit: int = Query(default=12, ge=1, le=20)):
    from backend.services.shorts import CAPTION_STYLE_CATALOG, FILTER_PRESETS, REEL_TEMPLATES, TITLE_FONTS, prune_unused_clip_history
    prune_unused_clip_history(keep_latest=20)
    clips = creator_store.rows("SELECT * FROM short_clips WHERE creator_id=1 ORDER BY id DESC LIMIT ?", (limit,))
    for clip in clips:
        clip["url"] = f"/media/{clip['path']}"
        try:
            clip["meta"] = json.loads(clip.pop("meta_json", "{}") or "{}")
        except (TypeError, json.JSONDecodeError):
            clip["meta"] = {}
    fonts = {key: label for key, (label, _files) in TITLE_FONTS.items()}
    return success_response({
        "clips": clips,
        "templates": REEL_TEMPLATES,
        "fonts": fonts,
        "caption_styles": CAPTION_STYLE_CATALOG,
        "filter_presets": FILTER_PRESETS,
    })


@router.post("/shorts/{clip_id}/edit")
def edit_short_clip_endpoint(clip_id: int, req: ClipEditRequest):
    from backend.services.shorts import edit_short_clip
    rows = creator_store.rows("SELECT * FROM short_clips WHERE id=? AND creator_id=1", (clip_id,))
    if not rows:
        raise HTTPException(status_code=404, detail="Short clip not found")
    try:
        updated = edit_short_clip(rows[0], req.model_dump(exclude_none=True))
    except FileNotFoundError as exc:
        return error_response(str(exc), status_code=404)
    except Exception as exc:
        return error_response(f"Could not re-render clip: {str(exc)[:400]}", status_code=500)
    with creator_store.connect() as db:
        db.execute(
            "UPDATE short_clips SET path=?,title=?,caption=?,duration=?,meta_json=? WHERE id=? AND creator_id=1",
            (
                updated["path"],
                updated["title"],
                updated["caption"],
                updated["duration"],
                json.dumps(updated["meta"], ensure_ascii=False),
                clip_id,
            ),
        )
        row = dict(db.execute("SELECT * FROM short_clips WHERE id=? AND creator_id=1", (clip_id,)).fetchone())
    row["url"] = updated["url"]
    row["meta"] = updated["meta"]
    row["encoder"] = updated["encoder"]
    return success_response({"clip": row}, "Clip edited and re-rendered locally")


@router.post("/calendar/{item_id}/attach-short")
def attach_short(item_id: int, req: AttachClipRequest):
    with creator_store.connect() as db:
        item = db.execute("SELECT id FROM calendar_items WHERE id=? AND creator_id=1", (item_id,)).fetchone()
        clip = db.execute("SELECT path,caption FROM short_clips WHERE id=? AND creator_id=1", (req.clip_id,)).fetchone()
        if not item:
            raise HTTPException(status_code=404, detail="Calendar item not found")
        if not clip:
            raise HTTPException(status_code=404, detail="Short clip not found")
        item = db.execute("SELECT status FROM calendar_items WHERE id=? AND creator_id=1", (item_id,)).fetchone()
        if item["status"] == "approved":
            return error_response("Move this item back to draft before changing its attached media or caption.", status_code=409)
        db.execute("UPDATE calendar_items SET media_path=?,content=CASE WHEN ?='' THEN content ELSE ? END,status='draft' WHERE id=? AND creator_id=1",
                   (clip["path"], clip["caption"], clip["caption"], item_id))
    return success_response({"item_id": item_id, "media_path": clip["path"], "caption": clip["caption"]}, "Short and caption attached; review before approval")


@router.post("/calendar/{item_id}/publish")
def publish_calendar_item(item_id: int):
    """Publish one approved short only after a user explicitly clicks Publish."""
    with creator_store.connect() as db:
        item = db.execute("SELECT * FROM calendar_items WHERE id=? AND creator_id=1", (item_id,)).fetchone()
        already = db.execute("SELECT remote_id,permalink FROM published_posts WHERE calendar_item_id=? AND platform='instagram'", (item_id,)).fetchone()
    if not item:
        raise HTTPException(status_code=404, detail="Calendar item not found")
    if already:
        return success_response({"permalink": already["permalink"], "remote_id": already["remote_id"]}, "Already published")
    if item["status"] != "approved":
        return error_response("Approve the reviewed calendar draft before publishing.", status_code=409)
    if not item["media_path"]:
        return error_response("Attach a generated vertical clip before publishing.", status_code=422)
    if not item["content"].strip():
        return error_response("The calendar item has no caption draft.", status_code=422)
    path = item["media_path"].replace("\\", "/")
    if not path.startswith("shorts/") or "/../" in f"/{path}/":
        return error_response("Invalid media path.", status_code=422)
    from backend.services.instagram import upload_to_public_url, validate_reel_file, post_reel
    try:
        local_path = Path(settings.DATA_DIR / "kiln_media" / path).resolve()
        validate_reel_file(local_path)
        media_url = upload_to_public_url(str(local_path))
        remote_id, permalink = post_reel(media_url, item["content"])
    except Exception as exc:
        return error_response(f"Instagram publish failed: {str(exc)[:800]}", status_code=502)
    with creator_store.connect() as db:
        db.execute("INSERT INTO published_posts (calendar_item_id,platform,remote_id,permalink,caption) VALUES (?, 'instagram', ?, ?, ?)",
                   (item_id, remote_id, permalink, item["content"][:2200]))
        db.execute("UPDATE calendar_items SET status='published' WHERE id=? AND creator_id=1", (item_id,))
    return success_response({"remote_id": remote_id, "permalink": permalink}, "Instagram reel published")


@router.post("/calendar/{item_id}/validate-instagram")
def validate_instagram_calendar_item(item_id: int):
    """Dry-run the approved Reel container; this route never publishes it."""
    with creator_store.connect() as db:
        item = db.execute("SELECT * FROM calendar_items WHERE id=? AND creator_id=1", (item_id,)).fetchone()
    if not item:
        raise HTTPException(status_code=404, detail="Calendar item not found")
    if item["status"] != "approved":
        return error_response("Approve the reviewed calendar draft before validating Instagram.", status_code=409)
    if not item["media_path"] or not item["content"].strip():
        return error_response("Attach a generated clip and caption before validating Instagram.", status_code=422)
    if len(item["content"]) > 2200:
        return error_response("Instagram captions are limited to 2,200 characters.", status_code=422)
    path = item["media_path"].replace("\\", "/")
    if not path.startswith("shorts/") or "/../" in f"/{path}/":
        return error_response("Invalid media path.", status_code=422)
    from backend.services.instagram import upload_to_public_url, validate_reel_file, validate_reel
    try:
        local_path = Path(settings.DATA_DIR / "kiln_media" / path).resolve()
        media_specs = validate_reel_file(local_path)
        video_url = upload_to_public_url(str(local_path))
        result = validate_reel(video_url, item["content"])
    except Exception as exc:
        return error_response(f"Instagram validation failed: {str(exc)[:800]}", status_code=502)
    return success_response({**result, "media_specs": media_specs},
                            "Instagram accepted the Reel container. Nothing was published.")


@router.get("/collection")
def get_creator_collection(
    q: str = Query(default="", max_length=120),
    tag: str = Query(default="", max_length=60),
    kind: str = Query(default="all", max_length=32),
    sort: str = Query(default="pinned_newest", max_length=32),
    include_archived: bool = Query(default=False),
):
    from backend.services.creator_library import RETENTION_DAYS, list_assets, list_scheduled_posts, storage_stats
    profile = creator_store.voice_profile()
    return success_response({
        "assets": list_assets(query=q, tag=tag, kind=kind, include_archived=include_archived, sort=sort),
        "scheduled_posts": list_scheduled_posts(),
        "storage": storage_stats(),
        "retention_days": RETENTION_DAYS,
        "profile": {
            "niche": profile.get("niche", "AI and technology"),
            "has_voice_profile": bool(profile.get("voice_profile")),
            "voice_updated_at": profile.get("updated_at", ""),
            "instagram_configured": bool(
                settings.IG_USER_ID
                and settings.IG_TOKEN
                and (settings.PUBLIC_BASE_URL.startswith("https://") or (settings.SUPABASE_URL and settings.SUPABASE_KEY))
            ),
        },
    }, "Local collection loaded")


@router.post("/collection/carousel")
def save_carousel_to_collection(
    topic: str = Form(...),
    caption: str = Form(...),
    slides: list[UploadFile] = File(...),
    metadata_json: str = Form(default="{}"),
):
    import shutil
    from uuid import uuid4
    from backend.services.creator_library import COLLECTION_ROOT, MEDIA_ROOT, create_asset

    if not 2 <= len(slides) <= 10:
        raise HTTPException(status_code=422, detail="Instagram carousels need 2–10 slides.")
    topic = " ".join(topic.split())[:300]
    caption = caption.strip()
    if not topic or not caption or len(caption) > 2200:
        raise HTTPException(status_code=422, detail="Add a topic and a caption under 2,200 characters.")
    if len(metadata_json) > 262144:
        raise HTTPException(status_code=413, detail="Carousel metadata is too large.")
    try:
        metadata = json.loads(metadata_json or "{}")
        if not isinstance(metadata, dict):
            metadata = {}
    except (TypeError, json.JSONDecodeError):
        raise HTTPException(status_code=422, detail="Invalid carousel metadata JSON.") from None
    asset_id = uuid4().hex
    folder = COLLECTION_ROOT / asset_id
    folder.mkdir(parents=True, exist_ok=False)
    files = []
    total_bytes = 0
    try:
        for index, upload in enumerate(slides, start=1):
            if upload.content_type not in {"image/jpeg", "image/jpg"}:
                raise HTTPException(status_code=415, detail="Carousel slides must be JPEG images.")
            data = upload.file.read(8 * 1024 * 1024 + 1)
            total_bytes += len(data)
            if len(data) > 8 * 1024 * 1024 or total_bytes > 64 * 1024 * 1024:
                raise HTTPException(status_code=413, detail="Carousel exceeds 8 MB per slide or 64 MB total.")
            if not data.startswith(b"\xff\xd8\xff"):
                raise HTTPException(status_code=415, detail="A slide is not a valid JPEG image.")
            destination = folder / f"slide-{index:02d}.jpg"
            destination.write_bytes(data)
            files.append(destination.relative_to(MEDIA_ROOT).as_posix())
        asset = create_asset("carousel", topic, caption, files, metadata=metadata)
    except HTTPException:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    except Exception as exc:
        shutil.rmtree(folder, ignore_errors=True)
        logger.error("Carousel collection save failed (%s)", type(exc).__name__)
        return error_response("Could not save this carousel to the local collection.", status_code=500)
    return success_response({"asset": asset}, "Carousel saved locally for 7 days")


@router.post("/collection/clips/{clip_id}")
def save_clip_to_collection(clip_id: int):
    import shutil
    from uuid import uuid4
    from backend.services.creator_library import COLLECTION_ROOT, create_asset
    from backend.services.shorts import MEDIA_ROOT, resolve_clip_media_file

    rows = creator_store.rows("SELECT * FROM short_clips WHERE id=? AND creator_id=1", (clip_id,))
    if not rows:
        raise HTTPException(status_code=404, detail="Short clip not found")
    clip = rows[0]
    source = resolve_clip_media_file(clip)
    if source is None:
        raise HTTPException(status_code=404, detail="Rendered clip file is missing or invalid.")
    COLLECTION_ROOT.mkdir(parents=True, exist_ok=True)
    destination = COLLECTION_ROOT / f"{uuid4().hex}{source.suffix.lower()}"
    try:
        shutil.copy2(source, destination)
        asset = create_asset("reel", clip.get("title") or "Saved short", clip.get("caption") or clip.get("hook") or "",
                             [destination.relative_to(MEDIA_ROOT).as_posix()],
                             {"source_clip_id": clip_id, "duration": clip.get("duration"), "platform": clip.get("platform", "")})
    except Exception as exc:
        destination.unlink(missing_ok=True)
        logger.error("Clip collection save failed (%s)", type(exc).__name__)
        return error_response("Could not save this video to the local collection.", status_code=500)
    return success_response({"asset": asset}, "Reel saved locally for 7 days")


@router.post("/collection/content")
def save_content_to_collection(req: CollectionContentRequest):
    from backend.services.creator_library import create_asset
    full_text = req.caption.strip()
    metadata = dict(req.metadata or {})
    metadata["format_type"] = req.format_type
    metadata["full_content"] = full_text
    asset = create_asset("content", req.topic, full_text[:2200], [], metadata=metadata, tags=req.tags)
    return success_response({"asset": asset}, asset.get("duplicate_warning") or "Content saved locally for 7 days")


@router.patch("/collection/{asset_id}/caption")
def update_collection_caption(asset_id: str, req: CollectionCaptionRequest):
    from backend.services.creator_library import update_asset_caption
    try:
        asset = update_asset_caption(asset_id, req.caption)
    except ValueError as exc:
        return error_response(str(exc), status_code=422)
    if not asset:
        raise HTTPException(status_code=404, detail="Collection item not found")
    return success_response({"asset": asset}, "Saved caption updated")


@router.delete("/collection/{asset_id}")
def delete_collection_asset(asset_id: str):
    from backend.services.creator_library import delete_asset
    try:
        removed = delete_asset(asset_id)
    except ValueError as exc:
        return error_response(str(exc), status_code=409)
    if not removed:
        raise HTTPException(status_code=404, detail="Collection item not found")
    return success_response({"deleted": True}, "Collection item deleted")


@router.post("/collection/{asset_id}/publish")
def publish_collection_asset(asset_id: str, req: CollectionPublishRequest):
    from backend.services.creator_library import publish_asset
    try:
        result = publish_asset(asset_id, req.caption)
    except Exception as exc:
        return error_response(f"Instagram publish failed: {str(exc)[:800]}", status_code=502)
    return success_response(result, "Published to the connected Instagram account")


@router.post("/collection/{asset_id}/pin")
def pin_collection_asset(asset_id: str, req: PinArchiveRequest):
    from backend.services.creator_library import pin_asset
    asset = pin_asset(asset_id, req.value)
    if not asset:
        raise HTTPException(status_code=404, detail="Collection item not found")
    return success_response({"asset": asset}, "Pinned in Vault (protected from auto-expiry)" if req.value else "Unpinned")


@router.post("/collection/{asset_id}/archive")
def archive_collection_asset(asset_id: str, req: PinArchiveRequest):
    from backend.services.creator_library import archive_asset
    asset = archive_asset(asset_id, req.value)
    if not asset:
        raise HTTPException(status_code=404, detail="Collection item not found")
    return success_response({"asset": asset}, "Archived (kept safely without expiry)" if req.value else "Restored from archive")


@router.post("/collection/{asset_id}/tags")
def tag_collection_asset(asset_id: str, req: TagsRequest):
    from backend.services.creator_library import update_asset_tags
    asset = update_asset_tags(asset_id, req.tags)
    if not asset:
        raise HTTPException(status_code=404, detail="Collection item not found")
    return success_response({"asset": asset}, "Tags updated")


@router.post("/collection/{asset_id}/schedule")
def schedule_collection_asset(asset_id: str, req: CollectionScheduleRequest):
    from backend.services.creator_library import schedule_asset
    try:
        row = schedule_asset(
            asset_id,
            req.scheduled_at,
            req.caption,
            permission_status=req.permission_status,
            source_creator=req.source_creator,
            source_url=req.source_url,
            proof_note=req.proof_note,
            dry_run=req.dry_run,
            require_confirm=req.require_confirm,
        )
    except ValueError as exc:
        return error_response(str(exc), status_code=422)
    except Exception as exc:
        return error_response(f"Cloud scheduling failed: {str(exc)[:400]}", status_code=502)
    msg = (
        "Stored in cloud. Will publish even if your laptop is off."
        if row.get("executor") == "cloud"
        else "Scheduled. Kiln will publish at the selected time while the backend and media URL are available."
    )
    return success_response({"scheduled_post": row}, msg)


@router.post("/collection/schedules/{schedule_id}/confirm")
def confirm_collection_schedule(schedule_id: int):
    from backend.services.creator_library import confirm_scheduled_post
    row = confirm_scheduled_post(schedule_id)
    if not row:
        raise HTTPException(status_code=404, detail="Scheduled post not found")
    return success_response({"scheduled_post": row}, "Scheduled post confirmed")


@router.get("/collection/schedules")
def get_collection_schedules():
    from backend.services.creator_library import list_scheduled_posts
    return success_response({"scheduled_posts": list_scheduled_posts()})


@router.post("/collection/schedules/{schedule_id}/cancel")
def cancel_collection_schedule(schedule_id: int):
    from backend.services.creator_library import cancel_scheduled_post
    try:
        cancelled = cancel_scheduled_post(schedule_id)
    except Exception as exc:
        return error_response(f"Cancel failed: {str(exc)[:300]}", status_code=502)
    if not cancelled:
        return error_response("This scheduled post has already started or is no longer pending.", status_code=409)
    return success_response({"cancelled": True}, "Scheduled post cancelled")


@router.post("/collection/schedules/{schedule_id}/reschedule")
def reschedule_collection_schedule(schedule_id: int, req: CollectionRescheduleRequest):
    from backend.services.creator_library import reschedule_scheduled_post
    try:
        row = reschedule_scheduled_post(schedule_id, req.scheduled_at)
    except ValueError as exc:
        return error_response(str(exc), status_code=422)
    except Exception as exc:
        return error_response(f"Reschedule failed: {str(exc)[:300]}", status_code=502)
    return success_response({"scheduled_post": row}, "Scheduled post updated")


@router.get("/cloud-health")
def get_cloud_publisher_health():
    from backend.services.cloud_schedule import cloud_health
    return success_response(cloud_health())


@router.post("/instagram/caption-preview")
def instagram_caption_preview(req: InstagramCaptionRequest):
    from backend.services.instagram import generate_caption_with_hashtags
    try:
        caption = generate_caption_with_hashtags(req.subject, req.source_text, cta_variant=req.cta_variant)
    except ValueError as exc:
        return error_response(str(exc), status_code=422)
    return success_response({"caption": caption}, "Generated a caption with 3-5 relevant hashtags and CTA. Review it before posting.")


@router.post("/instagram/post-clip")
def post_short_to_instagram(req: InstagramClipPostRequest):
    """Publish one rendered short only after the user confirms the caption in the UI."""
    from backend.services.shorts import MEDIA_ROOT
    from backend.services.instagram import generate_caption_with_hashtags, upload_to_public_url, validate_reel_file, post_reel

    clip = creator_store.rows("SELECT * FROM short_clips WHERE id=? AND creator_id=1", (req.clip_id,))
    if not clip:
        raise HTTPException(status_code=404, detail="Short clip not found")
    clip = clip[0]
    caption = req.caption.strip() or generate_caption_with_hashtags(
        clip.get("title") or clip.get("hook") or "Video highlight",
        " ".join(filter(None, [clip.get("hook", ""), clip.get("caption", "")]))
    )
    if len(caption) > 2200:
        return error_response("Instagram captions are limited to 2,200 characters.", status_code=422)
    relative = Path(clip["path"])
    local_path = (MEDIA_ROOT / relative).resolve()
    if relative.is_absolute() or ".." in relative.parts or not local_path.is_relative_to(MEDIA_ROOT.resolve()):
        return error_response("Invalid clip media path.", status_code=422)
    if not local_path.is_file():
        return error_response("The rendered clip file is missing. Generate the clip again.", status_code=404)

    with creator_store.connect() as db:
        prior = db.execute("""SELECT p.remote_id,p.permalink FROM calendar_items c
            JOIN published_posts p ON p.calendar_item_id=c.id AND p.platform='instagram'
            WHERE c.creator_id=1 AND c.media_path=? LIMIT 1""", (clip["path"],)).fetchone()
        if prior:
            return success_response({"remote_id": prior["remote_id"], "permalink": prior["permalink"]}, "This clip was already published to Instagram.")
        item = db.execute("SELECT id FROM calendar_items WHERE creator_id=1 AND platform='instagram_reel' AND media_path=? AND status='approved' LIMIT 1",
                          (clip["path"],)).fetchone()
        if item:
            item_id = int(item["id"])
            db.execute("UPDATE calendar_items SET topic=?,content=? WHERE id=?", (clip.get("title") or "Video highlight", caption, item_id))
        else:
            cursor = db.execute("INSERT INTO calendar_items (slot_date,slot_time,platform,topic,status,content,media_path) VALUES (?,?,?,?,?,?,?)",
                                (date.today().isoformat(), datetime.now().strftime("%H:%M"), "instagram_reel",
                                 clip.get("title") or "Video highlight", "approved", caption, clip["path"]))
            item_id = int(cursor.lastrowid)
    try:
        validate_reel_file(local_path)
        video_url = upload_to_public_url(str(local_path))
        remote_id, permalink = post_reel(video_url, caption)
    except Exception as exc:
        return error_response(f"Instagram publish failed: {str(exc)[:800]}", status_code=502)
    with creator_store.connect() as db:
        db.execute("INSERT INTO published_posts (calendar_item_id,platform,remote_id,permalink,caption) VALUES (?, 'instagram', ?, ?, ?)",
                   (item_id, remote_id, permalink, caption))
        db.execute("UPDATE calendar_items SET status='published' WHERE id=? AND creator_id=1", (item_id,))
    return success_response({"remote_id": remote_id, "permalink": permalink}, "Short published to the connected Instagram account.")


@router.post("/instagram/post-carousel")
def post_carousel_to_instagram(topic: str = Form(...), caption: str = Form(...), slides: list[UploadFile] = File(...)):
    """Save rendered JPEG slides locally, then publish a user-confirmed Instagram carousel."""
    import shutil
    from uuid import uuid4
    from backend.services.shorts import MEDIA_ROOT
    from backend.services.instagram import post_carousel, upload_to_public_url

    if not 2 <= len(slides) <= 10:
        raise HTTPException(status_code=422, detail="Instagram carousels need between 2 and 10 slides.")
    topic = " ".join(topic.split())[:300]
    caption = caption.strip()
    if not topic or not caption:
        raise HTTPException(status_code=422, detail="A carousel topic and caption are required.")
    if len(caption) > 2200:
        raise HTTPException(status_code=422, detail="Instagram captions are limited to 2,200 characters.")

    folder = MEDIA_ROOT / "carousels" / uuid4().hex
    folder.mkdir(parents=True, exist_ok=False)
    image_urls = []
    total_bytes = 0
    try:
        for index, upload in enumerate(slides, start=1):
            if upload.content_type not in {"image/jpeg", "image/jpg"}:
                raise HTTPException(status_code=415, detail="Carousel uploads must be rendered as JPEG slides.")
            data = upload.file.read(8 * 1024 * 1024 + 1)
            total_bytes += len(data)
            if len(data) > 8 * 1024 * 1024 or total_bytes > 64 * 1024 * 1024:
                raise HTTPException(status_code=413, detail="Carousel exceeds the local 8 MB per-slide or 64 MB total limit.")
            if not data.startswith(b"\xff\xd8\xff"):
                raise HTTPException(status_code=415, detail="A carousel slide is not a valid JPEG image.")
            destination = folder / f"slide-{index:02d}.jpg"
            destination.write_bytes(data)
            image_urls.append(upload_to_public_url(str(destination)))
        remote_id, permalink = post_carousel(image_urls, caption)
    except HTTPException:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Instagram carousel publish failed: {str(exc)[:800]}") from None

    with creator_store.connect() as db:
        cursor = db.execute("INSERT INTO calendar_items (slot_date,slot_time,platform,topic,status,content) VALUES (?,?,?,?,?,?)",
                            (date.today().isoformat(), datetime.now().strftime("%H:%M"), "instagram_carousel", topic, "published", caption))
        item_id = int(cursor.lastrowid)
        db.execute("INSERT INTO published_posts (calendar_item_id,platform,remote_id,permalink,caption) VALUES (?, 'instagram', ?, ?, ?)",
                   (item_id, remote_id, permalink, caption))
    return success_response({"remote_id": remote_id, "permalink": permalink}, "Carousel published to the connected Instagram account.")


@router.get("/instagram/status")
def instagram_connection_status():
    from backend.services.instagram import account_info, public_url_health
    if not settings.IG_USER_ID or not settings.IG_TOKEN:
        return success_response({"connected": False, "token_status": "not configured",
                                "message": "Set IG_USER_ID and IG_TOKEN in .env.",
                                "public_url": public_url_health()})
    try:
        info = account_info()
        return success_response({"connected": True, "account": info,
                                 "public_url": public_url_health()})
    except Exception as exc:
        return success_response({"connected": False, "token_status": "rejected",
                                 "error": str(exc)[:800], "public_url": public_url_health()})


@router.get("/instagram/my-posts")
def instagram_my_posts():
    posts = creator_store.rows("""SELECT p.remote_id,p.permalink,p.caption,p.insights_json,p.insights_updated_at,p.published_at,
        c.topic FROM published_posts p JOIN calendar_items c ON c.id=p.calendar_item_id
        WHERE p.creator_id=1 AND p.platform='instagram' ORDER BY p.published_at DESC LIMIT 100""")
    for post in posts:
        try:
            post["insights"] = json.loads(post.pop("insights_json", "{}"))
        except (TypeError, json.JSONDecodeError):
            post["insights"] = {}
    return success_response({"posts": posts})


@router.post("/instagram/refresh-insights")
def refresh_instagram_insights():
    from backend.services.instagram import analyze_performance_learnings, media_insights
    posts = creator_store.rows("SELECT id,remote_id FROM published_posts WHERE creator_id=1 AND platform='instagram' ORDER BY published_at DESC LIMIT 100")
    updated, errors = 0, []
    for post in posts:
        try:
            insights = media_insights(post["remote_id"])
            with creator_store.connect() as db:
                db.execute("UPDATE published_posts SET insights_json=?,insights_updated_at=CURRENT_TIMESTAMP WHERE id=? AND creator_id=1",
                           (json.dumps(insights, ensure_ascii=False), post["id"]))
            updated += 1
        except Exception as exc:
            errors.append(f"Post {post['remote_id']}: {str(exc)[:200]}")
    learnings = analyze_performance_learnings()
    return success_response({"updated": updated, "errors": errors, "learnings": learnings}, "Instagram insights & learnings refreshed")


@router.get("/instagram/learnings")
def get_instagram_learnings():
    from backend.services.instagram import analyze_performance_learnings
    learnings = creator_store.get_performance_learnings() or analyze_performance_learnings()
    return success_response({"learnings": learnings})


@router.post("/competitors")
def add_competitor(req: CompetitorRequest):
    supplied = req.feed_url.strip()
    parsed = urlparse(supplied if "://" in supplied else "")
    host = (parsed.hostname or "").lower()
    if parsed.scheme:
        if parsed.scheme != "https" or host not in {"youtube.com", "www.youtube.com", "m.youtube.com"}:
            return error_response("Use a YouTube channel URL, @handle, or channel name. Reddit public RSS is unavailable.", status_code=422)
        if "/feeds/videos.xml" in parsed.path and parsed.query:
            feed_url = supplied
        else:
            match = re.search(r"/channel/(UC[\w-]+)", parsed.path)
            handle_match = re.search(r"/@([\w.-]+)", parsed.path)
            channel_id = match.group(1) if match else ""
            if handle_match:
                supplied = "@" + handle_match.group(1)
            elif not channel_id:
                return error_response("That YouTube URL needs a channel ID or @handle.", status_code=422)
            if channel_id:
                feed_url = f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"
            else:
                feed_url, resolve_error = _resolve_youtube_channel(supplied)
                if not feed_url:
                    return error_response(f"Could not resolve that YouTube channel: {resolve_error}", status_code=422)
    else:
        feed_url, resolve_error = _resolve_youtube_channel(supplied)
        if not feed_url:
            return error_response(f"Could not resolve that YouTube channel: {resolve_error}", status_code=422)
    with creator_store.connect() as db:
        db.execute("INSERT INTO competitors (label,feed_url) VALUES (?,?) ON CONFLICT(creator_id,feed_url) DO UPDATE SET label=excluded.label",
                   (req.label.strip(), feed_url))
        row = db.execute("SELECT * FROM competitors WHERE creator_id=1 AND feed_url=?", (feed_url,)).fetchone()
    return success_response({"competitor": dict(row)}, "YouTube channel feed saved locally")


def _resolve_youtube_channel(value: str) -> tuple[str, str]:
    if not settings.YOUTUBE_API_KEY:
        return "", "YOUTUBE_API_KEY is not configured in the backend environment."
    import json
    import urllib.parse
    import urllib.request
    query = value.strip().lstrip("@").strip()
    if not query:
        return "", "Enter a YouTube channel name or @handle."
    url = "https://youtube.googleapis.com/youtube/v3/search?" + urllib.parse.urlencode({
        "part": "snippet", "type": "channel", "q": query, "maxResults": 1, "key": settings.YOUTUBE_API_KEY
    })
    try:
        with urllib.request.urlopen(url, timeout=12) as response:
            payload = json.loads(response.read())
        channel_id = (payload.get("items") or [{}])[0].get("snippet", {}).get("channelId", "")
        if not channel_id:
            return "", "YouTube returned no matching channel. Try its exact @handle or channel URL."
        return f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}", ""
    except Exception as exc:
        detail = str(exc).replace(settings.YOUTUBE_API_KEY, "[redacted]")
        return "", f"YouTube API request failed ({type(exc).__name__}): {detail[:180]}"


@router.get("/competitors")
def list_competitors():
    return success_response({"competitors": creator_store.rows(
        "SELECT id,label,feed_url,created_at FROM competitors WHERE creator_id=1 ORDER BY label")})


@router.post("/competitors/collect")
def collect_competitors():
    from backend.services.live_rag.ingestion.rss_fetcher import LiveRSSFetcher
    feeds = creator_store.rows("SELECT * FROM competitors WHERE creator_id=1 ORDER BY id")
    if not feeds:
        return error_response("No competitor feeds saved. Add a YouTube channel name, @handle, or URL first.", status_code=422)
    fetcher = LiveRSSFetcher()
    collected = 0
    errors = []
    errors_detailed = []
    feed_results = []
    for feed in feeds:
        try:
            items = fetcher._rss(feed["feed_url"], limit=30)
            feed_error = "" if items else "No recent public videos found in this feed."
        except Exception as exc:
            items = []
            feed_error = f"Feed request failed ({type(exc).__name__})."
            errors_detailed.append({"label": feed["label"], "message": feed_error})
        with creator_store.connect() as db:
            db.execute("UPDATE competitors SET last_post_count=?,last_error=?,last_checked_at=CURRENT_TIMESTAMP WHERE id=? AND creator_id=1",
                       (len(items), feed_error, feed["id"]))
        feed_results.append({"id": feed["id"], "label": feed["label"], "post_count": len(items), "error": feed_error})
        if not items:
            errors.append(feed["label"])
            continue
        with creator_store.connect() as db:
            for item in items:
                if not item.get("url") or not item.get("title"):
                    continue
                db.execute("INSERT INTO competitor_posts (competitor_id,title,url,published_at) VALUES (?,?,?,?) ON CONFLICT(competitor_id,url) DO UPDATE SET title=excluded.title,published_at=excluded.published_at,fetched_at=CURRENT_TIMESTAMP",
                           (feed["id"], item["title"], item["url"], item.get("published_at", "")))
                collected += 1
    return success_response({"collected": collected, "feeds_without_items": errors,
                             "errors": errors_detailed, "feeds": feed_results})


@router.get("/gaps")
def content_gaps(limit: int = Query(default=20, ge=1, le=50)):
    trends = creator_store.rows("SELECT * FROM trending_topics WHERE creator_id=1 ORDER BY score DESC LIMIT 100")
    posts = creator_store.rows("SELECT title,url FROM competitor_posts WHERE competitor_id IN (SELECT id FROM competitors WHERE creator_id=1) ORDER BY fetched_at DESC LIMIT 1000")
    stop = {"this", "that", "with", "from", "what", "when", "your", "into", "about", "after", "over", "under", "new", "how"}
    post_tokens = [set(re.findall(r"[a-z0-9]{4,}", post["title"].lower())) - stop for post in posts]
    gaps = []
    for topic in trends:
        terms = set(re.findall(r"[a-z0-9]{4,}", topic["title"].lower())) - stop
        if not terms:
            continue
        best = max((len(terms & other) / len(terms) for other in post_tokens), default=0.0)
        gaps.append({"title": topic["title"], "url": topic["url"], "trend_score": topic["score"],
                     "competitor_coverage": round(best, 2),
                     "gap_score": round(topic["score"] * (1 - best), 2)})
    gaps.sort(key=lambda gap: gap["gap_score"], reverse=True)
    return success_response({"gaps": gaps[:limit], "competitor_posts_compared": len(post_tokens),
                             "method": "title token overlap; use as a triage signal, not a semantic proof"})


def _cleanup_stale_inbox(inbox: Path, max_age_hours: int = 24) -> None:
    import time
    cutoff = time.time() - max_age_hours * 3600
    for item in inbox.glob("*"):
        try:
            if item.is_file() and item.stat().st_mtime < cutoff:
                item.unlink(missing_ok=True)
        except OSError:
            pass


def _redact_clip_error(exc: Exception) -> str:
    detail = str(exc)
    for secret in [settings.GROQ_API_KEY, settings.GROQ_API_KEY_2, settings.GEMINI_API_KEY,
                   settings.TELEGRAM_BOT_TOKEN, settings.IG_TOKEN, settings.SUPABASE_KEY]:
        if secret:
            detail = detail.replace(secret, "[redacted]")
    return detail[:600]


async def _prepare_clip_intake(
    file: UploadFile | None,
    video_url: str,
    inbox: Path,
    job_id: str,
) -> tuple[str | None, str, str]:
    """Accept either an uploaded video file or a public video URL for clip jobs."""
    from backend.services.shorts import validate_public_video_url

    clean_url = (video_url or "").strip()
    has_file = file is not None and bool(file.filename)
    if not has_file and not clean_url:
        raise HTTPException(status_code=422, detail="Upload a video file or paste a video link.")

    if has_file and file is not None:
        extension = Path(file.filename or "").suffix.lower()
        if extension not in {".mp4", ".mov", ".mkv", ".webm", ".mpeg", ".mpg"}:
            raise HTTPException(status_code=415, detail="Upload an MP4, MOV, MKV, WebM, or MPEG video")
        path = inbox / f"{job_id}{extension}"
        total = 0
        try:
            with path.open("wb") as output:
                while chunk := await file.read(1024 * 1024):
                    total += len(chunk)
                    if total > 1024 * 1024 * 1024:
                        raise HTTPException(status_code=413, detail="Video exceeds the 1 GB local intake limit")
                    output.write(chunk)
        except Exception:
            path.unlink(missing_ok=True)
            raise
        return str(path), "", Path(file.filename or path.name).name

    try:
        validated = validate_public_video_url(clean_url)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    parsed = urlparse(validated)
    source_name = f"{parsed.hostname or 'video'}{parsed.path or ''}"[:80] or "Video link"
    return None, validated, source_name


@router.post("/shorts/analyze")
async def analyze_shorts_video(
    background_tasks: BackgroundTasks,
    file: UploadFile | None = File(default=None),
    video_url: str = Form(default=""),
    video_url_q: str = Query(default="", alias="video_url"),
    platform: str = Query(default="instagram_reel"),
    count: int = Query(default=10, ge=3, le=12),
):
    """Step 1: Transcribe uploaded video or pasted video link and propose up to 10 clip topics before FFmpeg rendering."""
    from backend.services.shorts import MEDIA_ROOT
    inbox = MEDIA_ROOT / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    _cleanup_stale_inbox(inbox)
    job_id = uuid4().hex
    chosen_url = (video_url or video_url_q or "").strip()
    source_path: str | None = None
    try:
        source_path, clean_url, source_name = await _prepare_clip_intake(file, chosen_url, inbox, job_id)
        creator_store.create_clip_job(job_id, source_name)
        background_tasks.add_task(_analyze_clip_job, job_id, source_path or "", platform, count, clean_url)
        return success_response({"job_id": job_id, "status": "queued", "source_name": source_name},
                                "Analyzing video to find clip topics")
    except HTTPException:
        if source_path:
            Path(source_path).unlink(missing_ok=True)
        raise
    except Exception as exc:
        if source_path:
            Path(source_path).unlink(missing_ok=True)
        return error_response(f"Video analysis failed: {exc}", status_code=502)
    finally:
        if file is not None:
            await file.close()


def _analyze_clip_job(job_id: str, source_path: str, platform: str, count: int, video_url: str = "") -> None:
    from backend.services.shorts import MEDIA_ROOT, analyze_video_for_clips, download_video_url_to_inbox
    import time
    source: Path | None = Path(source_path) if source_path else None
    started = time.monotonic()
    phase_started = started
    current_phase = "queued"
    phase_durations = {}

    def report(stage: str, progress: int, message: str) -> None:
        nonlocal current_phase, phase_started
        now = time.monotonic()
        if stage != current_phase:
            if current_phase != "queued":
                phase_durations[current_phase] = round(now - phase_started, 1)
            current_phase, phase_started = stage, now
        elapsed = now - started
        creator_store.update_clip_job(
            job_id, status="processing", progress=progress, phase=stage,
            message=message, eta_seconds=0, elapsed_seconds=elapsed, phase_durations=phase_durations,
        )

    try:
        if source is None and video_url:
            report("downloading", 5, "Downloading video from link into local inbox")
            source = download_video_url_to_inbox(video_url, MEDIA_ROOT / "inbox" / job_id)
        if source is None:
            raise ValueError("Video source missing")
        report("transcribing", 12, "Transcribing video to extract topics")
        analysis = analyze_video_for_clips(str(source), platform=platform, count=count, progress_callback=report)
        analysis_file = MEDIA_ROOT / "inbox" / f"{job_id}.analysis.json"
        analysis_file.write_text(json.dumps(analysis, ensure_ascii=False), encoding="utf-8")
        now = time.monotonic()
        if current_phase != "queued":
            phase_durations[current_phase] = round(now - phase_started, 1)
        creator_store.update_clip_job(
            job_id, status="analyzed", progress=100, phase="ready_to_select",
            message=f"Found {len(analysis['candidates'])} clip ideas across the video. Choose which ones to render.",
            clips=analysis["candidates"], eta_seconds=0, elapsed_seconds=now - started,
            phase_durations=phase_durations,
        )
    except Exception as exc:
        logger.error("Clip analysis job %s failed (%s)", job_id, type(exc).__name__)
        if source is not None:
            source.unlink(missing_ok=True)
        creator_store.update_clip_job(
            job_id, status="failed", progress=100, phase="failed",
            message="Video analysis failed", error=_redact_clip_error(exc),
            eta_seconds=0, elapsed_seconds=time.monotonic() - started, phase_durations=phase_durations,
        )


@router.post("/shorts/render")
def render_selected_shorts(background_tasks: BackgroundTasks, req: RenderSelectedClipsRequest):
    """Step 2: Render only the user-selected clip topics from an analyzed video."""
    from backend.services.shorts import MEDIA_ROOT
    analysis_file = MEDIA_ROOT / "inbox" / f"{req.job_id}.analysis.json"
    if not analysis_file.is_file():
        raise HTTPException(status_code=404, detail="Video analysis expired or not found. Upload and analyze the video again.")
    render_job_id = uuid4().hex
    existing = creator_store.clip_job(req.job_id) or {}
    source_name = existing.get("source_name") or "Analyzed video"
    creator_store.create_clip_job(render_job_id, source_name)
    background_tasks.add_task(_render_selected_clip_job, render_job_id, str(analysis_file), req.model_dump())
    return success_response({"job_id": render_job_id, "status": "queued"}, "Rendering selected clips")


def _render_selected_clip_job(render_job_id: str, analysis_path: str, payload: dict) -> None:
    from backend.services.shorts import prune_unused_clip_history, render_selected_clips
    import time
    started = time.monotonic()
    phase_durations = {}

    def report(stage: str, progress: int, message: str) -> None:
        elapsed = time.monotonic() - started
        eta = elapsed * max(0, 100 - progress) / max(progress, 1)
        creator_store.update_clip_job(
            render_job_id, status="processing", progress=progress, phase=stage,
            message=message, eta_seconds=eta, elapsed_seconds=elapsed, phase_durations=phase_durations,
        )

    try:
        analysis = json.loads(Path(analysis_path).read_text(encoding="utf-8"))
        custom_titles = {int(k): str(v) for k, v in (payload.get("custom_titles") or {}).items()}
        clips = render_selected_clips(
            analysis,
            payload["selected_indices"],
            custom_titles=custom_titles,
            platform=payload.get("platform", "instagram_reel"),
            layout=payload.get("layout", "blur"),
            center_foreground=bool(payload.get("center_foreground", True)),
            title_overlay=bool(payload.get("title_overlay", True)),
            title_position=payload.get("title_position", "top"),
            title_font=payload.get("title_font", "impact"),
            title_size=int(payload.get("title_size", 44)),
            template=payload.get("template", "viral_pop"),
            caption_style=payload.get("caption_style", ""),
            caption_position=payload.get("caption_position", "bottom"),
            caption_y_pct=payload.get("caption_y_pct"),
            caption_color=payload.get("caption_color", "#FFE820"),
            caption_size=int(payload.get("caption_size", 64)),
            page_handle=payload.get("page_handle", ""),
            speed=float(payload.get("speed", 1.0)),
            color_boost=bool(payload.get("color_boost", True)),
            filter_preset=payload.get("filter_preset", "none"),
            progress_bar=bool(payload.get("progress_bar", False)),
            normalize_audio=bool(payload.get("normalize_audio", False)),
            fade_transitions=bool(payload.get("fade_transitions", True)),
            progress_callback=report,
        )
        platform = payload.get("platform", "instagram_reel")
        with creator_store.connect() as db:
            for clip in clips:
                meta_str = json.dumps(clip.get("meta") or {}, ensure_ascii=False)
                db.execute(
                    "INSERT OR REPLACE INTO short_clips (path,raw_path,title,hook,caption,meta_json,platform,duration) VALUES (?,?,?,?,?,?,?,?)",
                    (clip["path"], clip.get("raw_path", ""), clip["title"], clip.get("hook", ""), clip.get("caption", ""), meta_str, platform, clip["duration"]),
                )
                clip["id"] = db.execute("SELECT id FROM short_clips WHERE path=?", (clip["path"],)).fetchone()[0]
                clip["url"] = f"/media/{clip['path']}"
        prune_unused_clip_history(keep_latest=max(20, len(clips) + 8))
        creator_store.update_clip_job(
            render_job_id, status="completed", progress=100, phase="completed",
            message="Selected clips are ready", clips=clips, eta_seconds=0,
            elapsed_seconds=time.monotonic() - started, phase_durations=phase_durations,
        )
    except Exception as exc:
        logger.error("Render selected clips job %s failed (%s)", render_job_id, type(exc).__name__)
        creator_store.update_clip_job(
            render_job_id, status="failed", progress=100, phase="failed",
            message="Clip rendering failed", error=_redact_clip_error(exc),
            eta_seconds=0, elapsed_seconds=time.monotonic() - started, phase_durations=phase_durations,
        )


@router.post("/shorts")
async def create_shorts(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    platform: str = Query(default="instagram_reel"),
    count: int = Query(default=3, ge=1, le=10),
    layout: str = Query(default="blur"),
    center_foreground: bool = Query(default=True),
    title_overlay: bool = Query(default=True),
    title_position: str = Query(default="top", pattern="^(top|bottom|none)$"),
    title_font: str = Query(default="impact", max_length=40),
    title_size: int = Query(default=44, ge=26, le=68),
    template: str = Query(default="viral_pop"),
    caption_style: str = Query(default=""),
    caption_position: str = Query(default="bottom", pattern="^(bottom|center|top)$"),
    page_handle: str = Query(default="", max_length=48),
    speed: float = Query(default=1.0, ge=0.85, le=1.35),
    color_boost: bool = Query(default=True),
):
    """Transcribe and cut a local video into platform-sized vertical clips with Reel templates and captions."""
    from backend.services.shorts import MEDIA_ROOT
    extension = Path(file.filename or "").suffix.lower()
    if extension not in {".mp4", ".mov", ".mkv", ".webm", ".mpeg", ".mpg"}:
        raise HTTPException(status_code=415, detail="Upload an MP4, MOV, MKV, WebM, or MPEG video")
    inbox = MEDIA_ROOT / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    path = inbox / f"{uuid4().hex}{extension}"
    total = 0
    try:
        with path.open("wb") as output:
            while chunk := await file.read(1024 * 1024):
                total += len(chunk)
                if total > 1024 * 1024 * 1024:
                    raise HTTPException(status_code=413, detail="Video exceeds the 1 GB local intake limit")
                output.write(chunk)
        job_id = uuid4().hex
        source_name = Path(file.filename or path.name).name
        creator_store.create_clip_job(job_id, source_name)
        background_tasks.add_task(
            _process_clip_job,
            job_id,
            str(path),
            source_name,
            platform,
            count,
            layout,
            center_foreground,
            title_overlay,
            title_position,
            title_font,
            title_size,
            template,
            caption_style,
            caption_position,
            page_handle,
            speed,
            color_boost,
        )
        return success_response({"job_id": job_id, "status": "queued", "source_name": source_name},
                                "Local clip job queued")
    except HTTPException:
        path.unlink(missing_ok=True)
        raise
    except Exception as exc:
        path.unlink(missing_ok=True)
        return error_response(f"Short generation failed: {exc}", status_code=502)
    finally:
        await file.close()


def _process_clip_job(
    job_id: str,
    source_path: str,
    source_name: str,
    platform: str,
    count: int,
    layout: str,
    center_foreground: bool = True,
    title_overlay: bool = True,
    title_position: str = "top",
    title_font: str = "impact",
    title_size: int = 44,
    template: str = "viral_pop",
    caption_style: str = "",
    caption_position: str = "bottom",
    page_handle: str = "",
    speed: float = 1.0,
    color_boost: bool = True,
) -> None:
    from backend.services.shorts import make_shorts
    import time
    source = Path(source_path)
    started = time.monotonic()
    phase_started = started
    current_phase = "queued"
    phase_durations = {}
    def report(stage: str, progress: int, message: str) -> None:
        nonlocal current_phase, phase_started
        now = time.monotonic()
        if stage != current_phase:
            if current_phase != "queued":
                phase_durations[current_phase] = round(now - phase_started, 1)
                logger.info("Clip job %s phase %s finished in %.1fs", job_id, current_phase, phase_durations[current_phase])
            current_phase, phase_started = stage, now
        elapsed = now - started
        eta = elapsed * max(0, 100 - progress) / max(progress, 1)
        creator_store.update_clip_job(job_id, status="processing", progress=progress, phase=stage,
                                      message=message, eta_seconds=eta, elapsed_seconds=elapsed,
                                      phase_durations=phase_durations)
    try:
        report("queued", 2, "Starting clip job")
        clips = make_shorts(
            str(source),
            platform,
            count,
            layout,
            progress_callback=report,
            center_foreground=center_foreground,
            title_overlay=title_overlay,
            title_position=title_position,
            title_font=title_font,
            title_size=title_size,
            template=template,
            caption_style=caption_style,
            caption_position=caption_position,
            page_handle=page_handle,
            speed=speed,
            color_boost=color_boost,
        )
        now = time.monotonic()
        if current_phase != "queued":
            phase_durations[current_phase] = round(now - phase_started, 1)
            logger.info("Clip job %s phase %s finished in %.1fs", job_id, current_phase, phase_durations[current_phase])
        with creator_store.connect() as db:
            for clip in clips:
                meta_str = json.dumps(clip.get("meta") or {}, ensure_ascii=False)
                db.execute(
                    "INSERT OR REPLACE INTO short_clips (path,raw_path,title,hook,caption,meta_json,platform,duration) VALUES (?,?,?,?,?,?,?,?)",
                    (clip["path"], clip.get("raw_path", ""), clip["title"], clip.get("hook", ""), clip.get("caption", ""), meta_str, platform, clip["duration"]),
                )
                clip["id"] = db.execute("SELECT id FROM short_clips WHERE path=?", (clip["path"],)).fetchone()[0]
                clip["url"] = f"/media/{clip['path']}"
        prune_unused_clip_history(keep_latest=max(20, len(clips) + 8))
        creator_store.update_clip_job(job_id, status="completed", progress=100, phase="completed",
                                      message="Clips are ready", clips=clips, eta_seconds=0,
                                      elapsed_seconds=now-started, phase_durations=phase_durations)
    except Exception as exc:
        logger.error("Local clip job %s failed (%s)", job_id, type(exc).__name__)
        detail = str(exc)
        for secret in [settings.GROQ_API_KEY, settings.GROQ_API_KEY_2, settings.GEMINI_API_KEY,
                       settings.TELEGRAM_BOT_TOKEN, settings.IG_TOKEN, settings.SUPABASE_KEY]:
            if secret:
                detail = detail.replace(secret, "[redacted]")
        creator_store.update_clip_job(job_id, status="failed", progress=100, phase="failed",
                                      message="Clip generation failed", error=detail[:600], eta_seconds=0,
                                      elapsed_seconds=time.monotonic()-started, phase_durations=phase_durations)
    finally:
        source.unlink(missing_ok=True)


@router.post("/shorts/auto-best-3")
async def auto_best_three_shorts(
    background_tasks: BackgroundTasks,
    file: UploadFile | None = File(default=None),
    video_url: str = Form(default=""),
    video_url_q: str = Query(default="", alias="video_url"),
    platform: str = Query(default="instagram_reel"),
):
    """One-click mode: analyze video (upload or link) and auto-render the top 3 highest-scoring clips."""
    from backend.services.shorts import MEDIA_ROOT
    inbox = MEDIA_ROOT / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    _cleanup_stale_inbox(inbox)
    job_id = uuid4().hex
    chosen_url = (video_url or video_url_q or "").strip()
    source_path: str | None = None
    try:
        source_path, clean_url, source_name = await _prepare_clip_intake(file, chosen_url, inbox, job_id)
        creator_store.create_clip_job(job_id, source_name)
        creator_store.create_persistent_job(job_id, "auto_best_3", {"source_name": source_name}, step="transcribing", timeout_seconds=900)
        background_tasks.add_task(_auto_best_3_job, job_id, source_path or "", platform, clean_url)
        return success_response({"job_id": job_id, "status": "queued", "source_name": source_name},
                                "Auto-making the best 3 clips with your default preset")
    except HTTPException:
        if source_path:
            Path(source_path).unlink(missing_ok=True)
        raise
    finally:
        if file is not None:
            await file.close()


def _auto_best_3_job(job_id: str, source_path: str, platform: str, video_url: str = "") -> None:
    import time
    from backend.services.shorts import MEDIA_ROOT, analyze_video_for_clips, download_video_url_to_inbox, prune_unused_clip_history, render_selected_clips

    source: Path | None = Path(source_path) if source_path else None
    started = time.monotonic()

    def report(stage: str, progress: int, message: str) -> None:
        creator_store.update_clip_job(job_id, status="processing", progress=progress, phase=stage, message=message, elapsed_seconds=time.monotonic() - started)
        creator_store.update_persistent_job(job_id, status="running", step=stage, progress=progress)

    try:
        if source is None and video_url:
            report("downloading", 5, "Downloading video from link")
            source = download_video_url_to_inbox(video_url, MEDIA_ROOT / "inbox" / job_id)
        if source is None:
            raise ValueError("Video source missing")
        report("transcribing", 12, "Transcribing & scoring clip candidates")
        analysis = analyze_video_for_clips(str(source), platform=platform, count=10, progress_callback=report)
        candidates = sorted(analysis.get("candidates", []), key=lambda c: float(c.get("score") or 0), reverse=True)
        top_indices = [int(c["index"]) for c in candidates[:3]]
        preset = creator_store.get_setting("default_clip_preset", {}) or {}
        clips = render_selected_clips(
            analysis,
            top_indices,
            platform=platform,
            template=str(preset.get("template") or "viral_pop"),
            layout=str(preset.get("layout") or "blur"),
            caption_style=str(preset.get("caption_style") or ""),
            caption_position=str(preset.get("caption_position") or "bottom"),
            caption_y_pct=preset.get("caption_y_pct"),
            caption_color=str(preset.get("caption_color") or "#FFE820"),
            caption_size=int(preset.get("caption_size") or 64),
            title_position=str(preset.get("title_position") or "top"),
            title_font=str(preset.get("title_font") or "impact"),
            title_size=int(preset.get("title_size") or 44),
            page_handle=str(preset.get("page_handle") or ""),
            speed=float(preset.get("speed") or 1.0),
            color_boost=bool(preset.get("color_boost", True)),
            filter_preset=str(preset.get("filter_preset") or "none"),
            progress_bar=bool(preset.get("progress_bar", False)),
            normalize_audio=bool(preset.get("normalize_audio", False)),
            progress_callback=report,
        )
        with creator_store.connect() as db:
            for clip in clips:
                meta_str = json.dumps(clip.get("meta") or {}, ensure_ascii=False)
                db.execute(
                    "INSERT OR REPLACE INTO short_clips (path,raw_path,title,hook,caption,meta_json,platform,duration) VALUES (?,?,?,?,?,?,?,?)",
                    (clip["path"], clip.get("raw_path", ""), clip["title"], clip.get("hook", ""), clip.get("caption", ""), meta_str, platform, clip["duration"]),
                )
                clip["id"] = db.execute("SELECT id FROM short_clips WHERE path=?", (clip["path"],)).fetchone()[0]
                clip["url"] = f"/media/{clip['path']}"
        prune_unused_clip_history(keep_latest=max(20, len(clips) + 8))
        creator_store.update_clip_job(job_id, status="completed", progress=100, phase="completed",
                                      message="Top 3 clips ready", clips=clips, elapsed_seconds=time.monotonic() - started)
        creator_store.update_persistent_job(job_id, status="done", step="completed", progress=100, result={"count": len(clips)})
    except Exception as exc:
        err = _redact_clip_error(exc)
        creator_store.update_clip_job(job_id, status="failed", progress=100, phase="failed", message="Auto-best-3 failed", error=err)
        creator_store.update_persistent_job(job_id, status="failed", step="failed", progress=100, error=err)
    finally:
        if source is not None:
            source.unlink(missing_ok=True)


@router.post("/shorts/raw-to-reel")
async def convert_raw_footage_to_reel(
    background_tasks: BackgroundTasks,
    file: UploadFile | None = File(default=None),
    video_url: str = Form(default=""),
    title: str = Form(default="Raw Recording Reel"),
    cta_variant: str = Form(default="comment"),
):
    """Auto-remove silences & filler words from raw footage (upload or link), jump-cut, and render a styled Reel."""
    from backend.services.shorts import MEDIA_ROOT
    inbox = MEDIA_ROOT / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    _cleanup_stale_inbox(inbox)
    job_id = uuid4().hex
    source_path: str | None = None
    try:
        source_path, clean_url, source_name = await _prepare_clip_intake(file, video_url, inbox, job_id)
        creator_store.create_clip_job(job_id, source_name)
        background_tasks.add_task(_raw_to_reel_job, job_id, source_path or "", title[:140], cta_variant, clean_url)
        return success_response({"job_id": job_id, "status": "queued"}, "Trimming silences & fillers to build your Reel")
    except HTTPException:
        if source_path:
            Path(source_path).unlink(missing_ok=True)
        raise
    finally:
        if file is not None:
            await file.close()


def _raw_to_reel_job(job_id: str, source_path: str, title: str, cta_variant: str, video_url: str = "") -> None:
    import time
    from backend.services.shorts import MEDIA_ROOT, download_video_url_to_inbox, prune_unused_clip_history, raw_footage_to_reel

    source: Path | None = Path(source_path) if source_path else None
    started = time.monotonic()

    def report(stage: str, progress: int, message: str) -> None:
        creator_store.update_clip_job(job_id, status="processing", progress=progress, phase=stage, message=message, elapsed_seconds=time.monotonic() - started)

    try:
        if source is None and video_url:
            report("downloading", 5, "Downloading video from link")
            source = download_video_url_to_inbox(video_url, MEDIA_ROOT / "inbox" / job_id)
        if source is None:
            raise ValueError("Video source missing")
        clip = raw_footage_to_reel(source, title=title, cta_variant=cta_variant, progress_callback=report)
        with creator_store.connect() as db:
            db.execute(
                "INSERT OR REPLACE INTO short_clips (path,raw_path,title,hook,caption,meta_json,platform,duration) VALUES (?,?,?,?,?,?,?,?)",
                (clip["path"], clip["raw_path"], clip["title"], clip["hook"], clip["caption"],
                 json.dumps(clip.get("meta") or {}, ensure_ascii=False), "instagram_reel", clip["duration"]),
            )
            clip["id"] = db.execute("SELECT id FROM short_clips WHERE path=?", (clip["path"],)).fetchone()[0]
            clip["url"] = f"/media/{clip['path']}"
        prune_unused_clip_history(keep_latest=20)
        creator_store.update_clip_job(
            job_id, status="completed", progress=100, phase="completed",
            message=f"Removed {clip['trimmed_seconds']}s silence/fillers ({clip['jump_cuts']} jump cuts)",
            clips=[clip], elapsed_seconds=time.monotonic() - started,
        )
    except Exception as exc:
        creator_store.update_clip_job(job_id, status="failed", progress=100, phase="failed",
                                      message="Raw footage edit failed", error=_redact_clip_error(exc))
    finally:
        if source is not None:
            source.unlink(missing_ok=True)


@router.get("/shorts/jobs/{job_id}")
def get_clip_job(job_id: str):
    job = creator_store.clip_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Clip job not found")
    return success_response(job)


@router.get("/carousel/themes")
def get_carousel_themes():
    from backend.services.series_carousel import CAROUSEL_THEME_CATALOG
    return success_response({"themes": CAROUSEL_THEME_CATALOG})


@router.get("/series")
def get_series_templates():
    return success_response({"series": creator_store.list_series_templates()})


@router.post("/series")
def save_series_template_endpoint(req: SeriesTemplateRequest):
    item = creator_store.save_series_template(
        req.name,
        kind=req.kind,
        structure=req.structure,
        default_preset=req.default_preset,
        hashtags=req.hashtags,
        cta_variant=req.cta_variant,
    )
    return success_response({"series": item}, f"Saved series template '{item['name']}'")


@router.post("/series/{template_id}/generate-carousel")
def generate_series_carousel_endpoint(template_id: int):
    from backend.services.series_carousel import generate_carousel_for_series
    try:
        result = generate_carousel_for_series(template_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None
    except Exception as exc:
        logger.error("Weekly series carousel generation failed (%s)", type(exc).__name__)
        return error_response(f"Carousel generation failed: {str(exc)[:300]}", status_code=502)
    return success_response(result, f"Generated weekly carousel and saved '{result['asset'].get('title', 'Carousel')}' to Collection Vault")


@router.delete("/series/{template_id}")
def delete_series_template_endpoint(template_id: int):
    removed = creator_store.delete_series_template(template_id)
    if not removed:
        raise HTTPException(status_code=404, detail="Series template not found")
    return success_response({"deleted": True}, "Series template deleted")


@router.post("/batch/generate")
def generate_batch_endpoint(req: BatchGenerateRequest):
    from backend.services.telegram_idea_bot import generate_and_push_batch_to_telegram
    try:
        batch = generate_and_push_batch_to_telegram(
            chat_id=settings.TELEGRAM_CHAT_ID if req.push_telegram else None,
            days=req.days,
        )
    except Exception as exc:
        return error_response(f"Batch generation failed: {str(exc)[:300]}", status_code=502)
    return success_response({"batch": batch}, f"Generated {len(batch['items'])}-day batch")


@router.post("/batch/{batch_id}/action")
def batch_item_action(batch_id: str, req: BatchActionRequest):
    batch = creator_store.get_setting(f"batch_{batch_id}")
    if not batch or not (0 <= req.idx < len(batch.get("items", []))):
        raise HTTPException(status_code=404, detail="Batch or item not found")
    item = batch["items"][req.idx]
    if req.action == "approve":
        item["decision"] = "approved"
        with creator_store.connect() as db:
            db.execute(
                "INSERT INTO calendar_items (slot_date,slot_time,platform,topic,status,content) VALUES (?,?,?,?,?,?)",
                (item["slot_date"], item["slot_time"], "instagram_" + item["kind"], item["title"], "approved", item["caption"]),
            )
    elif req.action == "skip":
        item["decision"] = "skipped"
    elif req.action == "regen":
        from backend.services.instagram import generate_caption_with_hashtags
        item["caption"] = generate_caption_with_hashtags(item["title"], item.get("hook", ""), cta_variant="save")
    creator_store.set_setting(f"batch_{batch_id}", batch)
    return success_response({"batch": batch}, f"Batch item updated ({req.action})")


@router.get("/usage-metrics")
def get_usage_metrics():
    return success_response(creator_store.usage_summary())


@router.get("/system-health")
def get_system_health():
    import shutil
    import urllib.request
    from backend.services.cloud_schedule import cloud_health
    from backend.services.creator_library import storage_stats
    from backend.services.instagram import public_url_health

    ollama_ok = False
    ollama_detail = "Offline"
    try:
        with urllib.request.urlopen(f"{settings.OLLAMA_BASE_URL}/api/tags", timeout=2) as resp:
            ollama_ok = resp.status == 200
            ollama_detail = "Running"
    except Exception as exc:
        ollama_detail = str(exc)[:120]

    ffmpeg_path = shutil.which("ffmpeg")
    ffprobe_path = shutil.which("ffprobe")
    return success_response({
        "ollama": {"ok": ollama_ok, "detail": ollama_detail, "model": settings.OLLAMA_MODEL},
        "ffmpeg": {"ok": bool(ffmpeg_path and ffprobe_path), "ffmpeg": bool(ffmpeg_path), "ffprobe": bool(ffprobe_path)},
        "keys": {
            "groq": bool(settings.groq_keys),
            "gemini": bool(settings.GEMINI_API_KEY),
            "instagram": bool(settings.IG_USER_ID and settings.IG_TOKEN),
            "supabase": bool(settings.SUPABASE_URL and (settings.SUPABASE_SERVICE_KEY or settings.SUPABASE_KEY)),
            "telegram": bool(settings.TELEGRAM_BOT_TOKEN and settings.TELEGRAM_CHAT_ID),
        },
        "tunnel": public_url_health(),
        "cloud_publisher": cloud_health(),
        "storage": storage_stats(),
        "backups": creator_store.list_sqlite_backups(),
    })


@router.post("/backups/run")
def run_sqlite_backup_now():
    info = creator_store.backup_sqlite_db()
    return success_response(info, "SQLite database backup created")


@router.post("/jobs/{job_id}/resume")
def resume_persistent_job(job_id: str):
    job = creator_store.get_persistent_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    creator_store.update_persistent_job(job_id, status="queued", step="resumed", error="")
    return success_response({"job": creator_store.get_persistent_job(job_id)}, "Job marked ready to resume")


@router.get("/features")
def feature_status():
    from backend.services.youtube_runtime import get_youtube_runtime_status
    return success_response({"features": {
        "trending_topics": "available",
        "voice_profile": "available_from_transcripts",
        "thorough_writing": "available_via_existing_pipeline",
        "multilingual_writing": "partial_existing_model_support",
        "telegram_idea_bank": "active_for_configured_chat" if settings.TELEGRAM_BOT_TOKEN and settings.TELEGRAM_CHAT_ID else "local_idea_storage_and_transcript_decode; add_bot_token_and_chat_id_to_enable_telegram",
        "competitor_gap_finder": "available_from_saved_youtube_or_reddit_rss_feeds",
        "content_calendar": "local_planning_drafting_and_manual_approval",
        "long_video_to_shorts": "available_after_local_faster_whisper_and_ffmpeg_setup",
        "youtube_runtime": get_youtube_runtime_status(),
        "voicefinder_tts": "configured" if settings.VOICEFINDER_API_KEY else "not_configured",
        "instagram_publish": "manual_button_only; requires_meta_credentials_and_public_https_media_url",
    }})


class VoiceFinderTTSRequest(BaseModel):
    text: str = Field(..., min_length=2, max_length=5000)
    voice_id: str = Field(default="bernard", max_length=120)
    speed: float = Field(default=1.0, ge=0.7, le=1.3)
    stability: float = Field(default=0.5, ge=0.0, le=1.0)
    output_format: str = Field(default="mp3", pattern="^(mp3|wav)$")


class ClipVoiceoverRequest(BaseModel):
    text: str = Field(..., min_length=2, max_length=5000)
    voice_id: str = Field(default="bernard", max_length=120)
    speed: float = Field(default=1.0, ge=0.7, le=1.3)
    replace_original: bool = True
    original_volume: float = Field(default=0.12, ge=0.0, le=1.0)


class ViralHooksRequest(BaseModel):
    topic: str = Field(..., min_length=2, max_length=240)
    audience: str = Field(default="Tech & AI Creators", max_length=120)
    goal: str = Field(default="saves", max_length=40)
    niche: str = Field(default="AI and technology", max_length=120)
    transcript_excerpt: str = Field(default="", max_length=1200)


class HumanizeRequest(BaseModel):
    text: str = Field(..., min_length=5, max_length=8000)
    tone: str = Field(default="conversational creator", max_length=80)


class ResearchReelRequest(BaseModel):
    source_type: str = Field(default="pdf", pattern="^(pdf|factcheck|fact_check|live-rag)$")
    title: str = Field(default="", max_length=240)
    summary_text: str = Field(default="", max_length=15000)
    document_filename: str = Field(default="", max_length=240)
    claims: list[dict] = Field(default_factory=list, max_length=15)
    voice_id: str = Field(default="bernard", max_length=120)
    speed: float = Field(default=1.0, ge=0.7, le=1.3)
    caption_style: str = Field(default="pop_highlight", max_length=40)
    caption_color: str = Field(default="#FFD400", max_length=16)
    caption_y_pct: int = Field(default=67, ge=16, le=78)
    page_handle: str = Field(default="", max_length=48)
    background_mode: str = Field(default="ambient_loop", max_length=40)
    background_preset: str = Field(default="neon_flow", max_length=60)
    template: str = Field(default="viral_pop", max_length=40)
    progress_bar: bool = True
    renderer: str = Field(default="ffmpeg", pattern="^(ffmpeg|remotion)$")


@router.post("/shorts/import-short")
async def import_ready_short_endpoint(
    file: UploadFile | None = File(default=None),
    video_url: str = Form(default=""),
    title: str = Form(default=""),
    caption: str = Form(default=""),
    platform: str = Form(default="instagram_reel"),
    auto_transcribe: bool = Form(default=True),
):
    """Ingest a short clip you already have so you can edit captions/style or post/schedule immediately."""
    from backend.services.shorts import MEDIA_ROOT, download_video_url_to_inbox, import_ready_short, prune_unused_clip_history

    inbox = MEDIA_ROOT / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    _cleanup_stale_inbox(inbox)
    job_id = f"ready_{uuid4().hex[:10]}"
    source_path: str | None = None
    downloaded: Path | None = None
    try:
        source_path, clean_url, source_name = await _prepare_clip_intake(file, video_url, inbox, job_id)
        if source_path:
            src = Path(source_path)
        else:
            downloaded = download_video_url_to_inbox(clean_url, inbox / job_id)
            src = downloaded
        clip = import_ready_short(
            src,
            title=title or Path(source_name).stem,
            caption=caption,
            platform=platform,
            auto_transcribe=auto_transcribe,
        )
        with creator_store.connect() as db:
            db.execute(
                "INSERT OR REPLACE INTO short_clips (path,raw_path,title,hook,caption,meta_json,platform,duration) VALUES (?,?,?,?,?,?,?,?)",
                (clip["path"], clip["raw_path"], clip["title"], clip["hook"], clip["caption"],
                 json.dumps(clip.get("meta") or {}, ensure_ascii=False), clip["platform"], clip["duration"]),
            )
            clip["id"] = db.execute("SELECT id FROM short_clips WHERE path=?", (clip["path"],)).fetchone()[0]
        prune_unused_clip_history(keep_latest=20)
        return success_response({"clip": clip}, "Short clip imported and ready to edit, post, or schedule")
    except HTTPException:
        raise
    except Exception as exc:
        return error_response(f"Could not import short clip: {_redact_clip_error(exc)}", status_code=422)
    finally:
        if source_path:
            Path(source_path).unlink(missing_ok=True)
        if downloaded is not None:
            downloaded.unlink(missing_ok=True)
        if file is not None:
            await file.close()


@router.post("/shorts/{clip_id}/transcribe")
def transcribe_existing_short_endpoint(clip_id: int):
    """Generate timed Hinglish/English subtitle cues for an existing or imported short clip."""
    from backend.services.shorts import transcribe_short_clip

    rows = creator_store.rows("SELECT * FROM short_clips WHERE id=? AND creator_id=1", (clip_id,))
    if not rows:
        raise HTTPException(status_code=404, detail="Short clip not found")
    row = rows[0]
    try:
        subtitles = transcribe_short_clip(row)
        meta = json.loads(row.get("meta_json") or "{}") if row.get("meta_json") else {}
        meta["subtitles"] = subtitles
        with creator_store.connect() as db:
            db.execute("UPDATE short_clips SET meta_json=? WHERE id=? AND creator_id=1",
                       (json.dumps(meta, ensure_ascii=False), clip_id))
        return success_response({"subtitles": subtitles, "count": len(subtitles)},
                                f"Generated {len(subtitles)} timed caption cues")
    except Exception as exc:
        return error_response(f"Transcription failed: {_redact_clip_error(exc)}", status_code=500)


@router.post("/shorts/{clip_id}/voiceover")
def dub_clip_with_voicefinder(clip_id: int, req: ClipVoiceoverRequest):
    """Generate VoiceFinder speech (default Bernard) and dub/mix it onto the clip."""
    from backend.services.shorts import dub_short_with_voiceover
    from backend.services.voicefinder import synthesize_speech

    rows = creator_store.rows("SELECT * FROM short_clips WHERE id=? AND creator_id=1", (clip_id,))
    if not rows:
        raise HTTPException(status_code=404, detail="Short clip not found")
    try:
        vo = synthesize_speech(req.text, voice_id=req.voice_id, speed=req.speed)
        updated = dub_short_with_voiceover(
            rows[0], Path(vo["abs_path"]),
            replace_original=req.replace_original,
            original_volume=req.original_volume,
        )
        with creator_store.connect() as db:
            db.execute(
                "UPDATE short_clips SET path=?,duration=?,meta_json=? WHERE id=? AND creator_id=1",
                (updated["path"], updated["duration"], json.dumps(updated["meta"], ensure_ascii=False), clip_id),
            )
            clip = dict(db.execute("SELECT * FROM short_clips WHERE id=? AND creator_id=1", (clip_id,)).fetchone())
        clip["url"] = updated["url"]
        clip["meta"] = updated["meta"]
        return success_response({"clip": clip, "voiceover": vo}, f"Dubbed clip with {vo['voice_name']}")
    except ValueError as exc:
        return error_response(str(exc), status_code=422)
    except Exception as exc:
        return error_response(f"Voiceover dubbing failed: {_redact_clip_error(exc)}", status_code=502)


@router.get("/voicefinder/voices")
def list_voicefinder_voices(q: str = Query(default="", max_length=80), limit: int = Query(default=40, ge=1, le=120)):
    """List VoiceFinder catalog voices with Bernard promoted first."""
    from backend.services.voicefinder import list_voices

    try:
        voices = list_voices(query=q, limit=limit)
        return success_response({"voices": voices, "configured": bool(settings.VOICEFINDER_API_KEY)})
    except ValueError as exc:
        return error_response(str(exc), status_code=422)
    except Exception as exc:
        return error_response(f"VoiceFinder catalog unavailable: {exc}", status_code=502)


@router.post("/voicefinder/tts")
def generate_voicefinder_tts(req: VoiceFinderTTSRequest):
    """Synthesize human voice narration via VoiceFinder Voyager-1 (Bernard default)."""
    from backend.services.voicefinder import synthesize_speech

    try:
        result = synthesize_speech(
            req.text,
            voice_id=req.voice_id,
            speed=req.speed,
            stability=req.stability,
            output_format=req.output_format,
        )
        return success_response({"audio": result}, f"Generated narration with {result['voice_name']}")
    except ValueError as exc:
        return error_response(str(exc), status_code=422)
    except Exception as exc:
        return error_response(f"VoiceFinder TTS error: {exc}", status_code=502)


@router.post("/hooks/generate")
def generate_viral_hooks_endpoint(req: ViralHooksRequest):
    """Generate 10 3-second scroll-stopping Reel hooks & first-line caption."""
    from backend.services.viral_skills import build_viral_hooks

    try:
        data = build_viral_hooks(
            req.topic,
            audience=req.audience,
            goal=req.goal,
            niche=req.niche,
            transcript_excerpt=req.transcript_excerpt,
        )
        return success_response(data, f"Generated {len(data.get('hooks', []))} viral hooks")
    except ValueError as exc:
        return error_response(str(exc), status_code=422)
    except Exception as exc:
        return error_response(f"Hook generation failed: {exc}", status_code=502)


@router.post("/humanize")
def humanize_copy_endpoint(req: HumanizeRequest):
    """Rewrite AI-sounding copy to remove AI writing tells while keeping facts intact."""
    from backend.services.viral_skills import humanize_copy

    try:
        cleaned = humanize_copy(req.text, tone=req.tone)
        return success_response({"text": cleaned}, "Copy humanized")
    except ValueError as exc:
        return error_response(str(exc), status_code=422)
    except Exception as exc:
        return error_response(f"Humanizer failed: {exc}", status_code=502)


class LintReelRequest(BaseModel):
    script_text: str = Field(..., min_length=1, max_length=8000)
    target_seconds: float = Field(default=30.0, ge=10.0, le=90.0)
    wpm: int = Field(default=165, ge=100, le=240)
    caption_text: str = Field(default="", max_length=2500)


class LintCaptionRequest(BaseModel):
    caption_text: str = Field(default="", max_length=2500)


@router.post("/skills/lint-reel")
def lint_reel_script_endpoint(req: LintReelRequest):
    """Sandboxed MIT script pacing (165 WPM), hook scorer & 5-check AI-slop auditor."""
    from backend.services.skills_sandbox.ig_linters import audit_slop_text, lint_ig_caption, lint_reel_beats

    beats_report = lint_reel_beats(req.script_text, target_seconds=req.target_seconds, wpm=req.wpm)
    slop_report = audit_slop_text(req.script_text)
    cap_report = lint_ig_caption(req.caption_text) if req.caption_text.strip() else None
    return success_response(
        {"pacing": beats_report, "slop": slop_report, "caption": cap_report},
        "Reel pacing & hook check complete",
    )


@router.post("/skills/lint-caption")
def lint_caption_endpoint(req: LintCaptionRequest):
    """Sandboxed 125-char Instagram feed fold preview & strict AI-tell check."""
    from backend.services.skills_sandbox.ig_linters import audit_slop_text, humanize_strict, lint_ig_caption

    return success_response(
        {
            "caption": lint_ig_caption(req.caption_text),
            "slop": audit_slop_text(req.caption_text),
            "cleaned": humanize_strict(req.caption_text),
        },
        "Caption lint complete",
    )


@router.get("/shorts/backgrounds")
def get_faceless_backgrounds():
    """List built-in 9:16 ambient motion loop backgrounds, animation styles & character presets."""
    from backend.services.animation_reels import ANIMATION_STYLES, CHARACTER_PRESETS
    from backend.services.shorts import list_background_loops

    return success_response(
        {
            "backgrounds": list_background_loops(),
            "animation_styles": list(ANIMATION_STYLES.values()),
            "character_presets": list(CHARACTER_PRESETS.values()),
        }
    )


@router.get("/shorts/faceless-estimate")
def estimate_faceless_reel(text: str = Query(default=""), speed: float = Query(default=1.0, ge=0.7, le=1.3)):
    """Estimate word count and spoken duration (~2.5 words/sec) for Faceless Reel scripts."""
    from backend.services.shorts import estimate_faceless_script
    return success_response(estimate_faceless_script(text, speed=speed))


@router.get("/shorts/jobs/{job_id}/stream")
async def stream_clip_job_sse(job_id: str):
    """Stream Server-Sent Events (SSE) progress updates for a clip or faceless Reel job."""
    import asyncio
    from fastapi.responses import StreamingResponse

    if not creator_store.clip_job(job_id):
        raise HTTPException(status_code=404, detail="Clip job not found")

    async def event_gen():
        last_sig = None
        for _ in range(360):
            job = creator_store.clip_job(job_id) or {}
            pjob = creator_store.get_persistent_job(job_id) or {}
            payload = {
                "job_id": job_id,
                "status": job.get("status") or pjob.get("status", "processing"),
                "phase": job.get("phase") or pjob.get("step", ""),
                "progress": int(job.get("progress", 0)),
                "message": job.get("message", ""),
                "error": job.get("error", ""),
                "clips": job.get("clips", []),
                "result": pjob.get("result") or {},
            }
            sig = (payload["status"], payload["phase"], payload["progress"], payload["message"])
            if sig != last_sig:
                yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
                last_sig = sig
            if payload["status"] in {"completed", "done", "failed"}:
                break
            await asyncio.sleep(0.4)

    return StreamingResponse(event_gen(), media_type="text/event-stream")


def _run_faceless_reel_job(job_id: str, params: dict) -> None:
    import time
    from backend.services.shorts import prune_unused_clip_history, render_faceless_reel_from_script

    started = time.monotonic()

    def report(stage: str, progress: int, message: str) -> None:
        creator_store.update_clip_job(
            job_id,
            status="processing",
            progress=progress,
            phase=stage,
            message=message,
            elapsed_seconds=time.monotonic() - started,
        )
        creator_store.update_persistent_job(job_id, status="running", step=stage, progress=progress)

    tmp_bg: Path | None = Path(params["background_file"]) if params.get("background_file") else None
    try:
        carousel_paths = [Path(p) for p in (params.get("carousel_slide_paths") or []) if p]
        clip = render_faceless_reel_from_script(
            params["script_text"],
            title=params.get("title", ""),
            voice_id=params.get("voice_id", "bernard"),
            speed=float(params.get("speed", 1.0)),
            template=params.get("template", "viral_pop"),
            caption_style=params.get("caption_style", "pop_highlight"),
            caption_color=params.get("caption_color", "#FFD400"),
            caption_y_pct=int(params.get("caption_y_pct", 67)),
            page_handle=params.get("page_handle", ""),
            background_mode=params.get("background_mode", "ambient_loop"),
            background_preset=params.get("background_preset", "neon_flow"),
            background_file=tmp_bg,
            carousel_slide_paths=carousel_paths or None,
            progress_bar=bool(params.get("progress_bar", True)),
            anim_sfx=bool(params.get("anim_sfx", True)),
            anim_music=bool(params.get("anim_music", False)),
            character_preset=str(params.get("character_preset") or "auto"),
            character_accent=str(params.get("character_accent") or ""),
            renderer=params.get("renderer", "ffmpeg"),
            progress_callback=report,
        )
        report("save", 95, "[Save] Saving Faceless Reel to Clips")
        with creator_store.connect() as db:
            meta_str = json.dumps(clip.get("meta") or {}, ensure_ascii=False)
            db.execute(
                "INSERT OR REPLACE INTO short_clips (path,raw_path,title,hook,caption,meta_json,platform,duration) VALUES (?,?,?,?,?,?,?,?)",
                (clip["path"], clip.get("raw_path", ""), clip["title"], clip.get("hook", ""), clip.get("caption", ""), meta_str, "instagram_reel", clip["duration"]),
            )
            clip["id"] = db.execute("SELECT id FROM short_clips WHERE path=?", (clip["path"],)).fetchone()[0]
            clip["url"] = f"/media/{clip['path']}"
        prune_unused_clip_history(keep_latest=20)
        warnings = list(clip.get("warnings") or []) + list(params.get("warnings") or [])
        result_meta = {
            "clip_id": clip["id"],
            "duration_s": clip["duration"],
            "warnings": warnings,
            "cache_hit": bool(clip.get("cache_hit")),
        }
        warn_suffix = f" ({len(warnings)} note)" if warnings else ""
        creator_store.update_clip_job(
            job_id,
            status="completed",
            progress=100,
            phase="completed",
            message=f"Faceless Reel ready ({clip['duration']}s){warn_suffix}",
            clips=[clip],
            elapsed_seconds=time.monotonic() - started,
        )
        creator_store.update_persistent_job(job_id, status="done", step="completed", progress=100, result=result_meta)
    except Exception as exc:
        err = _redact_clip_error(exc)
        creator_store.update_clip_job(job_id, status="failed", progress=100, phase="failed", message="Faceless Reel failed", error=err)
        creator_store.update_persistent_job(job_id, status="failed", step="failed", progress=100, error=err)
    finally:
        if tmp_bg is not None and "inbox" in tmp_bg.parts:
            tmp_bg.unlink(missing_ok=True)


@router.post("/shorts/faceless-reel")
async def create_faceless_reel_endpoint(request: Request, background_tasks: BackgroundTasks):
    """Queue a 9:16 Faceless Reel generated from spoken script text (supports JSON or FormData upload)."""
    from backend.services.shorts import MEDIA_ROOT, estimate_faceless_script, list_background_loops
    from backend.services.creator_library import get_asset

    ctype = (request.headers.get("content-type") or "").lower()
    saved_bg_path = ""
    carousel_slide_paths: list[str] = []

    if "multipart/form-data" in ctype:
        form = await request.form()
        data = {k: form.get(k) for k in form.keys() if k not in {"background_file"}}
        upload = form.get("background_file")
        if hasattr(upload, "filename") and getattr(upload, "filename", ""):
            inbox = MEDIA_ROOT / "inbox"
            inbox.mkdir(parents=True, exist_ok=True)
            ext = Path(str(upload.filename)).suffix.lower() or ".mp4"
            dest = inbox / f"broll_{uuid4().hex[:10]}{ext}"
            content = await upload.read()
            if content:
                dest.write_bytes(content)
                saved_bg_path = str(dest)
    else:
        try:
            data = await request.json()
            if not isinstance(data, dict):
                raise ValueError("JSON object expected")
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid JSON request payload")

    script_text = str(data.get("script_text") or "").strip()
    if not script_text:
        if saved_bg_path:
            Path(saved_bg_path).unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="Enter a script before generating a Faceless Reel.")

    def _as_bool(v, default=False):
        if isinstance(v, bool):
            return v
        if isinstance(v, str):
            return v.strip().lower() in {"1", "true", "yes", "on"}
        return default if v is None else bool(v)

    speed = float(data.get("speed") or 1.0)
    allow_long = _as_bool(data.get("allow_long"), False)
    est = estimate_faceless_script(script_text, speed=speed)
    if est["over_220_words"] and not allow_long:
        if saved_bg_path:
            Path(saved_bg_path).unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=f"{est['warning']} Set allow_long=true to render anyway.")

    from backend.services.animation_reels import ANIMATION_STYLES
    background_mode = str(data.get("background_mode") or "ambient_loop").strip().lower()
    background_preset = str(data.get("background_preset") or "neon_flow").strip()
    valid_bg_modes = {"ambient_loop", "ambient_gradient", "uploaded_broll", "carousel_slides"} | set(ANIMATION_STYLES.keys())
    if background_mode not in valid_bg_modes:
        raise HTTPException(status_code=400, detail=f"Unsupported background mode '{background_mode}'.")
    if background_mode == "ambient_loop":
        valid_ids = {b["id"] for b in list_background_loops()}
        if background_preset and valid_ids and background_preset not in valid_ids:
            raise HTTPException(status_code=400, detail=f"Unknown background preset '{background_preset}'.")
    elif background_mode == "uploaded_broll":
        raw_bg = saved_bg_path or str(data.get("background_file") or "").strip()
        if not raw_bg or not Path(raw_bg).is_file():
            raise HTTPException(status_code=400, detail="Upload a B-roll video file when using 'uploaded_broll' mode.")
        saved_bg_path = raw_bg
    elif background_mode == "carousel_slides":
        asset_id = str(data.get("carousel_asset_id") or "").strip()
        if asset_id:
            asset = get_asset(asset_id)
            if asset and asset.get("files"):
                carousel_slide_paths = [str((MEDIA_ROOT / rel).resolve()) for rel in asset["files"] if (MEDIA_ROOT / rel).is_file()]
        elif isinstance(data.get("carousel_slide_paths"), list):
            carousel_slide_paths = [str(p) for p in data["carousel_slide_paths"] if Path(str(p)).is_file()]
        if not carousel_slide_paths:
            raise HTTPException(status_code=400, detail="Select a saved Carousel deck or slide images for carousel_slides mode.")

    preset = creator_store.get_setting("default_clip_preset") or {}
    job_id = uuid4().hex
    title = str(data.get("title") or "Faceless Reel").strip()[:140]
    params = {
        "script_text": script_text,
        "title": title,
        "voice_id": str(data.get("voice_id") or "bernard").strip(),
        "speed": speed,
        "template": str(data.get("template") or "viral_pop"),
        "caption_style": str(data.get("caption_style") or "pop_highlight"),
        "caption_color": str(data.get("caption_color") or "#FFD400"),
        "caption_y_pct": int(data.get("caption_y_pct") or 67),
        "page_handle": str(data.get("page_handle") or preset.get("page_handle") or "").strip(),
        "background_mode": background_mode,
        "background_preset": background_preset,
        "background_file": saved_bg_path,
        "carousel_slide_paths": carousel_slide_paths,
        "progress_bar": _as_bool(data.get("progress_bar"), True),
        "anim_sfx": _as_bool(data.get("anim_sfx"), True),
        "anim_music": _as_bool(data.get("anim_music"), False),
        "character_preset": str(data.get("character_preset") or "auto").strip(),
        "character_accent": str(data.get("character_accent") or "").strip(),
        "renderer": str(data.get("renderer") or "ffmpeg"),
        "warnings": [est["warning"]] if est.get("warning") else [],
    }
    creator_store.create_clip_job(job_id, f"Faceless: {title}")
    creator_store.create_persistent_job(job_id, "faceless_reel", {"title": title, "words": est["words"]}, step="tts", timeout_seconds=600)
    background_tasks.add_task(_run_faceless_reel_job, job_id, params)
    return success_response(
        {"job_id": job_id, "status": "queued", **est},
        "Faceless Reel generation queued",
    )


@router.post("/shorts/from-research")
def create_reel_from_research_endpoint(req: ResearchReelRequest, background_tasks: BackgroundTasks):
    """Distill a Library PDF or Fact-Check synthesis into a 45-60s narrated 9:16 Reel."""
    from backend.services.viral_skills import build_research_reel_script
    from backend.services.shorts import estimate_faceless_script

    try:
        profile = creator_store.voice_profile() or {}
        script_info = build_research_reel_script(
            req.source_type,
            title=req.title,
            summary_text=req.summary_text,
            claims=req.claims,
            document_filename=req.document_filename,
            niche=profile.get("niche", "AI and technology"),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        return error_response(f"Research Reel synthesis failed: {_redact_clip_error(exc)}", status_code=500)

    preset = creator_store.get_setting("default_clip_preset") or {}
    est = estimate_faceless_script(script_info["script_text"], speed=req.speed)
    job_id = uuid4().hex
    params = {
        "script_text": script_info["script_text"],
        "title": script_info["title"],
        "voice_id": req.voice_id,
        "speed": req.speed,
        "template": req.template,
        "caption_style": req.caption_style,
        "caption_color": req.caption_color,
        "caption_y_pct": req.caption_y_pct,
        "page_handle": (req.page_handle or preset.get("page_handle") or "").strip(),
        "background_mode": req.background_mode,
        "background_preset": req.background_preset,
        "progress_bar": req.progress_bar,
        "renderer": req.renderer,
        "warnings": [est["warning"]] if est.get("warning") else [],
    }
    creator_store.create_clip_job(job_id, f"Research Reel: {script_info['title']}")
    creator_store.create_persistent_job(job_id, "research_reel", {"title": script_info["title"], "source_type": script_info["source_type"]}, step="tts", timeout_seconds=600)
    background_tasks.add_task(_run_faceless_reel_job, job_id, params)
    return success_response(
        {"job_id": job_id, "status": "queued", **script_info},
        "60s Audio Reel generation started",
    )
