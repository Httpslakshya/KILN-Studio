"""Interactive Telegram bot for Idea capture and automated Long-to-Reels creation & publishing."""
from __future__ import annotations

import asyncio
import json
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request, urlopen
from uuid import uuid4

import httpx

from backend.config.settings import settings
from backend.services import creator_store
from backend.utils.logging_config import logger
from backend.utils.subprocess_utils import windows_no_window_kwargs

_PENDING_NOTES: dict[str, int] = {}
_REEL_SESSIONS: dict[str, dict] = {}
_ACTIVE_SESSION_BY_CHAT: dict[str, str] = {}
_BATCH_SESSIONS: dict[str, dict] = {}

_TEMPLATE_ORDER = ["viral_pop", "podcast_card", "kinetic_zoom", "cinematic_letterbox", "clean_minimal"]
_TEMPLATE_LABELS = {
    "viral_pop": "Viral Pop",
    "podcast_card": "Studio Card",
    "kinetic_zoom": "Kinetic",
    "cinematic_letterbox": "Letterbox",
    "clean_minimal": "Clean",
}
_LAYOUT_ORDER = ["face_crop", "blur", "crop"]
_LAYOUT_LABELS = {
    "face_crop": "Face-Track",
    "blur": "Blur 9:16",
    "crop": "Center Crop",
}
_CAPTION_ORDER = ["highlight", "box", "smash", "push", "karaoke", "outline", "paper", "background", "classic"]
_CAPTION_LABELS = {
    "highlight": "Highlight",
    "box": "Box",
    "smash": "Smash",
    "push": "Push",
    "karaoke": "Karaoke",
    "outline": "Outline",
    "paper": "Paper",
    "background": "Dark Box",
    "classic": "Classic",
}
_TITLE_POS_ORDER = ["top", "bottom", "none"]
_TITLE_POS_LABELS = {"top": "Title: Top", "bottom": "Title: Bottom", "none": "Title: Off"}
_TITLE_FONT_ORDER = ["impact", "arial_black", "segoe_bold", "georgia_bold", "consolas_bold", "nirmala"]
_TITLE_FONT_LABELS = {
    "impact": "Impact",
    "arial_black": "Arial Blk",
    "segoe_bold": "Segoe",
    "georgia_bold": "Serif",
    "consolas_bold": "Tech Mono",
    "nirmala": "Hindi UI",
}


def _prefs_file() -> Path:
    root = settings.DATA_DIR / "kiln_media"
    root.mkdir(parents=True, exist_ok=True)
    return root / "tg_prefs.json"


def _load_prefs() -> dict:
    default = {
        "page_handle": "",
        "template": "viral_pop",
        "layout": "face_crop",
        "caption_style": "highlight",
        "caption_y_pct": 67,
        "title_position": "top",
        "title_font": "impact",
        "title_size": 44,
    }
    try:
        saved_preset = creator_store.get_setting("default_clip_preset", {})
        if isinstance(saved_preset, dict):
            default.update({k: v for k, v in saved_preset.items() if k in default and v is not None})
    except Exception:
        pass
    try:
        data = json.loads(_prefs_file().read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {**default, **data}
    except (OSError, json.JSONDecodeError):
        pass
    return default


def _save_prefs(prefs: dict) -> None:
    try:
        _prefs_file().write_text(json.dumps(prefs, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass
    try:
        cur = creator_store.get_setting("default_clip_preset", {}) or {}
        if isinstance(cur, dict):
            merged = {**cur, **{k: prefs[k] for k in ("page_handle", "template", "layout", "caption_style", "caption_y_pct", "title_position", "title_font", "title_size") if k in prefs}}
            creator_store.set_setting("default_clip_preset", merged)
    except Exception:
        pass


def _telegram(method: str, payload: dict | None = None) -> dict:
    base = f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/{method}"
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = Request(base, data=body, headers={"Content-Type": "application/json"} if body else {})
    with urlopen(request, timeout=35) as response:
        result = json.loads(response.read().decode("utf-8"))
    if not result.get("ok"):
        raise RuntimeError(result.get("description", "Telegram API error"))
    return result


def _telegram_send_video(chat_id: str, video_path: Path, caption: str, reply_markup: dict) -> dict:
    url = f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/sendVideo"
    data = {
        "chat_id": str(chat_id),
        "caption": caption[:1000],
        "supports_streaming": "true",
        "reply_markup": json.dumps(reply_markup),
    }
    with video_path.open("rb") as fh:
        resp = httpx.post(url, data=data, files={"video": (video_path.name, fh, "video/mp4")}, timeout=180.0)
    resp.raise_for_status()
    payload = resp.json()
    if not payload.get("ok"):
        raise RuntimeError(payload.get("description", "Telegram sendVideo error"))
    return payload


def _save_link(text: str, url: str) -> int:
    note = text.replace(url, " ").strip()
    host = (urlparse(url).hostname or "").lower()
    default_title = "Instagram Reel" if host.endswith("instagram.com") else "YouTube video" if "youtube.com" in host or host == "youtu.be" else "Saved video"
    title = note[:300] if note else default_title
    with creator_store.connect() as db:
        db.execute(
            "INSERT INTO ideas (url,title,note) VALUES (?,?,?) ON CONFLICT(creator_id,url) DO UPDATE SET "
            "note=CASE WHEN excluded.note='' THEN ideas.note ELSE excluded.note END,"
            "title=CASE WHEN excluded.title='' THEN ideas.title ELSE excluded.title END",
            (url, title, note),
        )
        return int(db.execute("SELECT id FROM ideas WHERE creator_id=1 AND url=?", (url,)).fetchone()[0])


def _ytdlp_base_cmd() -> list[str]:
    ytdlp_bin = shutil.which("yt-dlp")
    return [ytdlp_bin] if ytdlp_bin else [sys.executable, "-m", "yt_dlp"]


def _download_video_for_reels(url: str, destination: Path) -> Path:
    from backend.services.youtube_runtime import ytdlp_js_options

    js_args: list[str] = []
    for rt_name, rt_cfg in ytdlp_js_options().get("js_runtimes", {}).items():
        rt_path = (rt_cfg or {}).get("path") if isinstance(rt_cfg, dict) else None
        js_args.extend(["--js-runtimes", f"{rt_name}:{rt_path}" if rt_path else str(rt_name)])

    destination.parent.mkdir(parents=True, exist_ok=True)
    template = str(destination.with_suffix("")) + ".%(ext)s"
    cmd = [
        *_ytdlp_base_cmd(),
        *js_args,
        "--no-playlist",
        "--max-filesize", "950M",
        "-f", "bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/best[height<=720]/best",
        "--merge-output-format", "mp4",
        "--no-warnings",
        "-o", template,
        url,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=600, **windows_no_window_kwargs())
    matches = sorted(destination.parent.glob(f"{destination.stem}.*"))
    video_files = [m for m in matches if m.suffix.lower() in {".mp4", ".mkv", ".webm", ".mov"} and m.stat().st_size > 1024]
    if proc.returncode == 0 and video_files:
        return video_files[0]

    host = (urlparse(url).hostname or "").lower()
    if (host == "instagram.com" or host.endswith(".instagram.com")) and settings.KILN_REEL_FALLBACK_ENABLED:
        from backend.services.reel_download_fallback import download_public_reel
        return download_public_reel(url, destination)

    tail = (proc.stderr or proc.stdout or "").strip()[-280:]
    raise RuntimeError(tail or "yt-dlp could not download the video link")


def _session_keyboard(session: dict) -> dict:
    sid = session["sid"]
    candidates = session["candidates"]
    selected = session["selected"]
    rows = []
    current_row = []
    for cand in candidates:
        idx = int(cand["index"])
        mark = "✅" if idx in selected else "⬜"
        current_row.append({"text": f"{mark} {idx + 1}", "callback_data": f"tg_tog:{sid}:{idx}"})
        if len(current_row) == 5:
            rows.append(current_row)
            current_row = []
    if current_row:
        rows.append(current_row)

    tpl_lbl = _TEMPLATE_LABELS.get(session["template"], session["template"])
    lay_lbl = _LAYOUT_LABELS.get(session["layout"], session["layout"])
    cap_lbl = _CAPTION_LABELS.get(session["caption_style"], session["caption_style"])
    tpos_lbl = _TITLE_POS_LABELS.get(session.get("title_position", "top"), "Title: Top")
    tfnt_lbl = _TITLE_FONT_LABELS.get(session.get("title_font", "impact"), "Impact")
    h_lbl = session.get("page_handle") or "@handle (off)"
    rows.append([
        {"text": f"🎨 {tpl_lbl}", "callback_data": f"tg_tpl:{sid}"},
        {"text": f"📐 {lay_lbl}", "callback_data": f"tg_lay:{sid}"},
        {"text": f"💬 {cap_lbl}", "callback_data": f"tg_cap:{sid}"},
    ])
    rows.append([
        {"text": f"🏷️ {tpos_lbl}", "callback_data": f"tg_tpos:{sid}"},
        {"text": f"🔤 {tfnt_lbl}", "callback_data": f"tg_tfnt:{sid}"},
        {"text": f"✍️ {h_lbl[:18]}", "callback_data": f"tg_hnd:{sid}"},
    ])
    rows.append([
        {"text": f"🚀 Cut & Render Selected ({len(selected)})", "callback_data": f"tg_go:{sid}"},
    ])
    return {"inline_keyboard": rows}


def _format_session_text(session: dict) -> str:
    lines = [
        f"🎬 Found {len(session['candidates'])} Hinglish/English clip topics:",
        "",
    ]
    for cand in session["candidates"]:
        idx = int(cand["index"])
        mark = "✅" if idx in session["selected"] else "▫️"
        dur = int(round(float(cand.get("duration") or 0)))
        s = int(float(cand.get("start") or 0))
        e = int(float(cand.get("end") or 0))
        title = session["custom_titles"].get(idx) or cand.get("title") or f"Clip {idx + 1}"
        lines.append(f"{mark} {idx + 1}. [{s // 60}:{s % 60:02d}–{e // 60}:{e % 60:02d} · {dur}s] {title}")
    lines.append("")
    lines.append(
        f"⚙️ Handle: {session.get('page_handle') or '(none)'} · "
        f"{_TITLE_POS_LABELS.get(session.get('title_position', 'top'), 'Title: Top')} · "
        f"Font: {_TITLE_FONT_LABELS.get(session.get('title_font', 'impact'), 'Impact')}"
    )
    lines.append("Reply `1, 3, 5`, `@yourpage` (handle), `title 1: New Hook`, or `render`.")
    return "\n".join(lines)[:4000]


def _start_reels_pipeline(chat_id: str, url: str, label: str = "") -> None:
    from backend.services.shorts import MEDIA_ROOT, analyze_video_for_clips

    sid = uuid4().hex[:10]
    inbox = MEDIA_ROOT / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    raw_dest = inbox / f"tg_{sid}.mp4"

    _telegram("sendMessage", {
        "chat_id": chat_id,
        "text": f"⬇️ [Download] Fetching {label or 'video'} and scanning 10 Hinglish clip topics…",
    })
    job_id = f"tg_reels_{sid}"
    creator_store.create_persistent_job(job_id, "tg_reels_analyze", {"chat_id": str(chat_id), "url": url, "label": label}, step="download", timeout_seconds=900)
    step_name = "Download"
    try:
        creator_store.update_persistent_job(job_id, status="running", step="download", progress=15)
        local_video = _download_video_for_reels(url, raw_dest)
        step_name = "Transcribe & Analyze"
        creator_store.update_persistent_job(job_id, step="analyze", progress=55)
        analysis = analyze_video_for_clips(str(local_video), platform="instagram_reel", count=10)
        analysis_file = inbox / f"tg_{sid}.analysis.json"
        analysis_file.write_text(json.dumps(analysis, ensure_ascii=False), encoding="utf-8")

        candidates = analysis.get("candidates", [])
        if not candidates:
            raise RuntimeError("No self-contained clip topics were found in this video.")

        prefs = _load_prefs()
        session = {
            "sid": sid,
            "chat_id": str(chat_id),
            "analysis_file": str(analysis_file),
            "candidates": candidates,
            "selected": {int(c["index"]) for c in candidates[:3]},
            "custom_titles": {},
            "template": prefs.get("template", "viral_pop"),
            "layout": prefs.get("layout", "face_crop"),
            "caption_style": prefs.get("caption_style", "highlight"),
            "caption_y_pct": int(prefs.get("caption_y_pct", 67)),
            "title_position": prefs.get("title_position", "top"),
            "title_font": prefs.get("title_font", "impact"),
            "title_size": int(prefs.get("title_size", 44)),
            "page_handle": prefs.get("page_handle", ""),
            "msg_id": None,
        }
        _REEL_SESSIONS[sid] = session
        _ACTIVE_SESSION_BY_CHAT[str(chat_id)] = sid
        sent = _telegram("sendMessage", {
            "chat_id": chat_id,
            "text": _format_session_text(session),
            "reply_markup": _session_keyboard(session),
        })
        session["msg_id"] = sent.get("result", {}).get("message_id")
        creator_store.update_persistent_job(job_id, status="done", step="ready", progress=100, result={"sid": sid, "candidates": len(candidates)})
    except Exception as exc:
        raw_dest.unlink(missing_ok=True)
        err_msg = f"[{step_name}] {str(exc)[:260]}"
        creator_store.update_persistent_job(job_id, status="failed", step=step_name.lower(), progress=100, error=err_msg)
        logger.warning("Telegram reels analyze failed (%s): %s", type(exc).__name__, exc)
        _telegram("sendMessage", {
            "chat_id": chat_id,
            "text": f"❌ {err_msg}",
        })


def _render_telegram_session(session: dict) -> None:
    from backend.services.shorts import MEDIA_ROOT, prune_unused_clip_history, render_selected_clips

    chat_id = session["chat_id"]
    selected_indices = sorted(session["selected"])
    if not selected_indices:
        _telegram("sendMessage", {"chat_id": chat_id, "text": "Select at least 1 clip number first."})
        return

    _telegram("sendMessage", {
        "chat_id": chat_id,
        "text": (
            f"🎬 Cutting & rendering {len(selected_indices)} Reel(s)…\n"
            f"Template: {_TEMPLATE_LABELS.get(session['template'], session['template'])} · "
            f"Framing: {_LAYOUT_LABELS.get(session['layout'], session['layout'])} · "
            f"Captions: {_CAPTION_LABELS.get(session['caption_style'], session['caption_style'])} (Hinglish)"
        ),
    })

    try:
        analysis = json.loads(Path(session["analysis_file"]).read_text(encoding="utf-8"))
        title_pos = session.get("title_position", "top")
        clips = render_selected_clips(
            analysis,
            selected_indices,
            custom_titles=session["custom_titles"],
            platform="instagram_reel",
            layout=session["layout"],
            template=session["template"],
            title_overlay=title_pos != "none",
            title_position=title_pos,
            title_font=session.get("title_font", "impact"),
            title_size=int(session.get("title_size", 44)),
            caption_style=session["caption_style"],
            caption_position="bottom",
            caption_y_pct=session["caption_y_pct"],
            page_handle=session.get("page_handle", ""),
            normalize_audio=True,
        )
        with creator_store.connect() as db:
            for clip in clips:
                meta_str = json.dumps(clip.get("meta") or {}, ensure_ascii=False)
                db.execute(
                    "INSERT OR REPLACE INTO short_clips (path,raw_path,title,hook,caption,meta_json,platform,duration) VALUES (?,?,?,?,?,?,?,?)",
                    (clip["path"], clip.get("raw_path", ""), clip["title"], clip.get("hook", ""), clip.get("caption", ""), meta_str, "instagram_reel", clip["duration"]),
                )
                clip["id"] = db.execute("SELECT id FROM short_clips WHERE path=?", (clip["path"],)).fetchone()[0]
        prune_unused_clip_history(keep_latest=max(20, len(clips) + 8))

        for clip in clips:
            local_mp4 = MEDIA_ROOT / clip["path"]
            cap_text = f"🎥 {clip['title']} ({clip['duration']}s)\n\n{(clip.get('caption') or clip.get('hook') or '')[:700]}"
            buttons = {"inline_keyboard": [[
                {"text": "💾 Save to Collection (7d)", "callback_data": f"tg_save:{clip['id']}"},
                {"text": "📲 Post to Instagram Now", "callback_data": f"tg_ig:{clip['id']}"},
            ]]}
            if local_mp4.is_file() and local_mp4.stat().st_size <= 49 * 1024 * 1024:
                _telegram_send_video(chat_id, local_mp4, cap_text, buttons)
            else:
                _telegram("sendMessage", {
                    "chat_id": chat_id,
                    "text": f"{cap_text}\n(File exceeds Telegram 50MB direct upload; open in Kiln Clips workspace.)",
                    "reply_markup": buttons,
                })
    except Exception as exc:
        logger.warning("Telegram reels render failed (%s): %s", type(exc).__name__, exc)
        _telegram("sendMessage", {
            "chat_id": chat_id,
            "text": f"❌ Clip rendering failed: {str(exc)[:300]}",
        })


def _save_clip_from_telegram(clip_id: int, chat_id: str) -> None:
    from backend.services.creator_library import COLLECTION_ROOT, create_asset
    from backend.services.shorts import MEDIA_ROOT, resolve_clip_media_file

    rows = creator_store.rows("SELECT * FROM short_clips WHERE id=? AND creator_id=1", (clip_id,))
    if not rows:
        _telegram("sendMessage", {"chat_id": chat_id, "text": f"Clip #{clip_id} is no longer available."})
        return
    clip = rows[0]
    source = resolve_clip_media_file(clip)
    if source is None:
        _telegram("sendMessage", {"chat_id": chat_id, "text": f"Rendered file for clip #{clip_id} is missing."})
        return
    COLLECTION_ROOT.mkdir(parents=True, exist_ok=True)
    destination = COLLECTION_ROOT / f"{uuid4().hex}{source.suffix.lower()}"
    shutil.copy2(source, destination)
    asset = create_asset(
        "reel",
        clip.get("title") or "Saved short",
        clip.get("caption") or clip.get("hook") or "",
        [destination.relative_to(MEDIA_ROOT).as_posix()],
        {"source_clip_id": clip_id, "source_clip_path": clip["path"], "duration": clip.get("duration"), "platform": "instagram_reel"},
    )
    _telegram("sendMessage", {
        "chat_id": chat_id,
        "text": f"✅ Saved '{asset['title']}' to your 7-day Collection Vault (ID: {asset['id'][:8]}).",
    })


def _post_clip_from_telegram(clip_id: int, chat_id: str) -> None:
    from backend.services.instagram import generate_caption_with_hashtags, post_reel, upload_to_public_url, validate_reel_file
    from backend.services.shorts import MEDIA_ROOT

    rows = creator_store.rows("SELECT * FROM short_clips WHERE id=? AND creator_id=1", (clip_id,))
    if not rows:
        _telegram("sendMessage", {"chat_id": chat_id, "text": f"Clip #{clip_id} was not found."})
        return
    clip = rows[0]
    local_path = (MEDIA_ROOT / Path(clip["path"])).resolve()
    if not local_path.is_file():
        _telegram("sendMessage", {"chat_id": chat_id, "text": f"Rendered video file for clip #{clip_id} is missing."})
        return

    _telegram("sendMessage", {"chat_id": chat_id, "text": f"📲 [Prepare] Validating & uploading '{clip['title']}' to Instagram…"})
    step_name = "Validate"
    try:
        caption = (clip.get("caption") or "").strip() or generate_caption_with_hashtags(
            clip.get("title") or "Video highlight",
            clip.get("hook") or "",
        )
        validate_reel_file(local_path)
        step_name = "Upload Media"
        public_url = upload_to_public_url(str(local_path))
        step_name = "IG Publish"
        remote_id, permalink = post_reel(public_url, caption[:2200])
        msg = f"✅ Posted to Instagram!\nID: {remote_id}"
        if permalink:
            msg += f"\n{permalink}"
        _telegram("sendMessage", {"chat_id": chat_id, "text": msg})
    except Exception as exc:
        logger.warning("Telegram Instagram publish failed (%s): %s", type(exc).__name__, exc)
        _telegram("sendMessage", {
            "chat_id": chat_id,
            "text": f"❌ [{step_name}] Instagram post failed: {str(exc)[:300]}",
        })


def _download_telegram_file(file_id: str, dest: Path) -> Path:
    info = _telegram("getFile", {"file_id": file_id})
    file_path = info.get("result", {}).get("file_path")
    if not file_path:
        raise RuntimeError("Telegram did not return a downloadable file_path")
    url = f"https://api.telegram.org/file/bot{settings.TELEGRAM_BOT_TOKEN}/{file_path}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    with httpx.stream("GET", url, timeout=90.0) as resp:
        resp.raise_for_status()
        with dest.open("wb") as fh:
            for chunk in resp.iter_bytes():
                fh.write(chunk)
    return dest


def _process_voice_note(chat_id: str, file_id: str, duration_s: int = 0) -> None:
    """Voice note -> Whisper transcribe -> Carousel + Reel script + Caption in creator's voice."""
    from backend.services.creator_library import MEDIA_ROOT, create_asset
    from backend.services.rag import call_llm
    from backend.services.transcription import transcribe_file

    job_id = f"voice_{uuid4().hex[:8]}"
    creator_store.create_persistent_job(job_id, "voice_note_to_post", {"chat_id": chat_id, "file_id": file_id}, step="download", timeout_seconds=420)
    inbox = MEDIA_ROOT / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    audio_dest = inbox / f"{job_id}.ogg"
    step_name = "Download"
    _telegram("sendMessage", {"chat_id": chat_id, "text": f"🎙️ [{step_name}] Got your voice note ({duration_s or '?'}s). Transcribing & turning it into posts…"})
    try:
        creator_store.update_persistent_job(job_id, status="running", step="download", progress=15)
        _download_telegram_file(file_id, audio_dest)

        step_name = "Transcribe"
        creator_store.update_persistent_job(job_id, step="transcribe", progress=45)
        tr = transcribe_file(audio_dest)
        transcript = (tr.text or "").strip()
        if not transcript:
            raise RuntimeError("No speech detected in the voice note.")

        step_name = "Write Posts"
        creator_store.update_persistent_job(job_id, step="generate", progress=75)
        vp = creator_store.voice_profile().get("voice_profile", {})
        voice_hint = (
            f"Match creator voice (~{vp.get('average_words_per_sentence')} words/sentence, "
            f"first-person rate {vp.get('first_person_words_per_100')}/100)."
            if vp else "Keep the creator's direct, authentic first-person voice."
        )
        raw = call_llm(
            "Turn this creator's spoken voice note into 3 deliverables grounded strictly in what they said. "
            "Return JSON ONLY: {\"title\":\"\",\"carousel_slides\":[\"Slide 1...\",...],\"reel_script\":\"\",\"caption\":\"\"}. "
            "Include 5-7 crisp carousel slides, a 30-45s reel script with hook + body + payoff, and an Instagram caption with 3-5 relevant hashtags. "
            + voice_hint,
            f"SPOKEN VOICE NOTE TRANSCRIPT:\n{transcript[:12000]}",
            role="writer",
            tier="strong",
            phase="voice_note_post",
        )
        clean = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip(), flags=re.IGNORECASE)
        try:
            data = json.loads(clean)
        except json.JSONDecodeError:
            data = {"title": transcript[:70], "carousel_slides": [transcript[:250]], "reel_script": transcript, "caption": raw[:1200]}

        title = str(data.get("title") or transcript[:70]).strip()[:140]
        slides = [str(s).strip() for s in (data.get("carousel_slides") or []) if str(s).strip()]
        reel_script = str(data.get("reel_script") or "").strip()
        caption = str(data.get("caption") or "").strip()
        full_doc = (
            f"# {title}\n\n"
            f"## Voice Transcript\n{transcript}\n\n"
            f"## Carousel Slides\n" + "\n".join(f"{i}. {s}" for i, s in enumerate(slides, 1))
            + f"\n\n## Reel Script\n{reel_script}\n\n## Instagram Caption\n{caption}"
        )
        asset = create_asset(
            "content",
            title,
            caption[:2200] or title,
            [],
            metadata={"source": "telegram_voice", "transcript": transcript, "slides": slides, "reel_script": reel_script, "full_content": full_doc},
            tags=["voice-note", "original"],
        )
        creator_store.update_persistent_job(job_id, status="done", step="done", progress=100, result={"asset_id": asset.get("id")})
        reply = (
            f"✅ Voice note converted & saved to Vault (ID: {str(asset.get('id',''))[:8]})\n\n"
            f"📌 *{title}*\n\n"
            f"🖼️ *Carousel ({len(slides)} slides):*\n" + "\n".join(f"{i}. {s[:110]}" for i, s in enumerate(slides[:6], 1))
            + f"\n\n🎬 *Reel Script:*\n{reel_script[:900]}\n\n"
            f"✍️ *Caption:*\n{caption[:700]}"
        )
        _telegram("sendMessage", {"chat_id": chat_id, "text": reply[:4000]})
    except Exception as exc:
        err = f"[{step_name}] {str(exc)[:280]}"
        creator_store.update_persistent_job(job_id, status="failed", step=step_name.lower(), progress=100, error=err)
        logger.warning("Voice note processing failed: %s", err)
        _telegram("sendMessage", {"chat_id": chat_id, "text": f"❌ {err}"})
    finally:
        audio_dest.unlink(missing_ok=True)


def generate_and_push_batch_to_telegram(chat_id: str | None = None, days: int = 5) -> dict:
    """Create a multi-day batch of drafts using Series Templates, Voice Profile, and Insights, and start Telegram swipe approval."""
    from datetime import date, timedelta
    from backend.services.rag import call_llm

    target_chat = str(chat_id or settings.TELEGRAM_CHAT_ID or "").strip()
    trends = creator_store.rows("SELECT title, source FROM trending_topics WHERE creator_id=1 ORDER BY score DESC LIMIT 12")
    series = creator_store.list_series_templates()
    learnings = creator_store.get_performance_learnings()
    vp = creator_store.voice_profile().get("voice_profile", {})
    niche = creator_store.voice_profile().get("niche") or "AI and technology"

    series_note = "\n".join(f"- Series '{s['name']}' ({s['kind']}): CTA={s['cta_variant']}" for s in series[:4]) or "No series templates yet."
    trends_note = "\n".join(f"- {t['title']}" for t in trends[:8]) or f"General practical lessons in {niche}"
    learn_note = f"Best hours: {learnings.get('best_hours', [])}; Winning patterns: {learnings.get('winning_patterns', [])}" if learnings else ""

    raw = call_llm(
        f"Plan a {days}-day Instagram batch for niche '{niche}'. Use available Series Templates & Trends. "
        "Return JSON ONLY: {\"items\":[{\"day_offset\":1,\"slot_time\":\"10:00\",\"kind\":\"reel|carousel\",\"title\":\"\",\"hook\":\"\",\"caption\":\"\"}]}. "
        "Keep captions punchy with 3-5 hashtags.",
        f"Series Templates:\n{series_note}\n\nTrends:\n{trends_note}\n\nLearnings:\n{learn_note}\n\nVoice: {vp}",
        role="writer",
        tier="strong",
        phase="batch_generate",
    )
    clean = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip(), flags=re.IGNORECASE)
    try:
        parsed = json.loads(clean).get("items", [])
    except (json.JSONDecodeError, AttributeError):
        parsed = []
    if not parsed:
        parsed = [
            {
                "day_offset": i + 1,
                "slot_time": "10:00",
                "kind": "reel" if i % 2 == 0 else "carousel",
                "title": (trends[i]["title"][:90] if i < len(trends) else f"{niche} Tip #{i+1}"),
                "hook": "Here is what actually changed this week.",
                "caption": f"{trends[i]['title'] if i < len(trends) else niche}\n\nSave this breakdown. #tech #ai #creator",
            }
            for i in range(days)
        ]

    batch_id = uuid4().hex[:8]
    today = date.today()
    items = []
    for idx, item in enumerate(parsed[:days]):
        slot_dt = (today + timedelta(days=int(item.get("day_offset") or (idx + 1)))).isoformat()
        items.append({
            "idx": idx,
            "slot_date": slot_dt,
            "slot_time": str(item.get("slot_time") or "10:00")[:5],
            "kind": "carousel" if "carousel" in str(item.get("kind", "")).lower() else "reel",
            "title": str(item.get("title") or f"Day {idx+1}")[:180],
            "hook": str(item.get("hook") or "")[:240],
            "caption": str(item.get("caption") or "")[:1200],
            "decision": "pending",
        })
    batch = {"batch_id": batch_id, "chat_id": target_chat, "items": items, "cursor": 0}
    _BATCH_SESSIONS[batch_id] = batch
    creator_store.set_setting(f"batch_{batch_id}", batch)
    if target_chat and settings.TELEGRAM_BOT_TOKEN:
        _send_batch_card(batch)
    return batch


def _send_batch_card(batch: dict, message_id: int | None = None) -> None:
    items = batch["items"]
    idx = batch["cursor"]
    chat_id = batch["chat_id"]
    if idx >= len(items):
        approved = sum(1 for it in items if it["decision"] == "approved")
        txt = f"✅ Batch `{batch['batch_id']}` complete! Approved & added to Calendar: {approved}/{len(items)}."
        if message_id:
            _telegram("editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": txt})
        else:
            _telegram("sendMessage", {"chat_id": chat_id, "text": txt})
        return
    it = items[idx]
    txt = (
        f"📅 *Batch Day Review ({idx + 1}/{len(items)})*\n"
        f"Date: {it['slot_date']} {it['slot_time']} · Format: {it['kind'].upper()}\n"
        f"Title: {it['title']}\n"
        f"Hook: {it['hook']}\n\n"
        f"Caption:\n{it['caption'][:600]}"
    )
    kb = {"inline_keyboard": [[
        {"text": "✅ Approve", "callback_data": f"batch_ok:{batch['batch_id']}:{idx}"},
        {"text": "🔄 Regen", "callback_data": f"batch_regen:{batch['batch_id']}:{idx}"},
        {"text": "⏭️ Skip", "callback_data": f"batch_skip:{batch['batch_id']}:{idx}"},
    ]]}
    if message_id:
        _telegram("editMessageText", {"chat_id": chat_id, "message_id": message_id, "text": txt[:4000], "reply_markup": kb})
    else:
        _telegram("sendMessage", {"chat_id": chat_id, "text": txt[:4000], "reply_markup": kb})


def _launch_bg(target, *args) -> None:
    threading.Thread(target=target, args=args, daemon=True).start()


def _refresh_picker_message(session: dict) -> None:
    if not session.get("msg_id"):
        return
    try:
        _telegram("editMessageText", {
            "chat_id": session["chat_id"],
            "message_id": session["msg_id"],
            "text": _format_session_text(session),
            "reply_markup": _session_keyboard(session),
        })
    except Exception:
        pass


def _handle_update(update: dict) -> None:
    message = update.get("message") or update.get("channel_post")
    if message:
        chat_id = str(message.get("chat", {}).get("id", ""))
        sender_id = str(message.get("from", {}).get("id", ""))
        allowed_user = settings.TELEGRAM_USER_ID or settings.TELEGRAM_CHAT_ID
        if chat_id != settings.TELEGRAM_CHAT_ID or sender_id != allowed_user:
            logger.warning("Ignored Telegram update because chat/user does not match the configured allowlist")
            return
        text = message.get("text") or message.get("caption") or ""
        command = text.strip().split(maxsplit=1)[0].split("@", 1)[0].lower() if text.strip() else ""
        if command in {"/start", "/help"}:
            prefs = _load_prefs()
            handle_note = prefs.get("page_handle") or "(not set)"
            _telegram("sendMessage", {
                "chat_id": chat_id,
                "text": (
                    "🔥 Kiln Studio Bot is active!\n\n"
                    "• 🎙️ Send a Voice Note → transcribes & turns it into Carousel + Reel Script + Caption in your voice\n"
                    "• 🔗 Send any YouTube / Reel URL → choose Decode Idea or Make Reels\n"
                    "• `/reels <url>` → auto-download & find 10 Hinglish clip topics immediately\n"
                    "• `/batch` → generate a 5-day batch with swipe approval\n"
                    "• `/status` → check jobs, scheduler & IG readiness\n"
                    f"• `/handle @yourpage` → watermark (current: {handle_note})\n"
                    f"• `/titlepos top|bottom|none` → title banner ({prefs.get('title_position', 'top')})\n"
                    f"• `/titlefont impact|arial_black|segoe_bold|georgia_bold|consolas_bold|nirmala` → font ({prefs.get('title_font', 'impact')})\n"
                    "• `/title <num> <new title>` → rename a clip title in active session\n"
                    "• `/igstatus` → verify Instagram publishing readiness"
                ),
            })
            return

        if command == "/status":
            try:
                from backend.services.cloud_schedule import cloud_health
                ch = cloud_health()
                creator_store.mark_timed_out_jobs()
                jobs = creator_store.list_persistent_jobs(limit=5)
                sched_cnt = creator_store.rows("SELECT COUNT(*) AS c FROM scheduled_posts WHERE creator_id=1 AND status IN ('scheduled','creating','publishing')")[0]["c"]
                lines = [
                    "📊 *Kiln System Status*",
                    f"• Cloud Publisher: {ch.get('message', 'unknown')}",
                    f"• Active Scheduled Posts: {sched_cnt}",
                    f"• Recent Jobs ({len(jobs)}):",
                ]
                for j in jobs:
                    lines.append(f"  - `{j['job_id']}` [{j['job_type']}] {j['status']} ({j['step']} · {j['progress']}%)")
                _telegram("sendMessage", {"chat_id": chat_id, "text": "\n".join(lines)[:4000]})
            except Exception as exc:
                _telegram("sendMessage", {"chat_id": chat_id, "text": f"[Status] Error: {exc}"})
            return

        if command == "/batch":
            _telegram("sendMessage", {"chat_id": chat_id, "text": "🗓️ Generating a 5-day batch using your Voice Profile, Trends, and Insights…"})
            _launch_bg(generate_and_push_batch_to_telegram, chat_id, 5)
            return

        voice_obj = message.get("voice") or message.get("audio")
        if voice_obj and voice_obj.get("file_id"):
            _launch_bg(_process_voice_note, chat_id, str(voice_obj["file_id"]), int(voice_obj.get("duration") or 0))
            return

        if command == "/handle":
            new_handle = text.partition(" ")[2].strip()[:48]
            if new_handle.lower() in {"clear", "none", "off"}:
                new_handle = ""
            prefs = _load_prefs()
            prefs["page_handle"] = new_handle
            _save_prefs(prefs)
            sid = _ACTIVE_SESSION_BY_CHAT.get(chat_id)
            if sid and sid in _REEL_SESSIONS:
                _REEL_SESSIONS[sid]["page_handle"] = new_handle
                _refresh_picker_message(_REEL_SESSIONS[sid])
            _telegram("sendMessage", {
                "chat_id": chat_id,
                "text": f"✅ Default page handle set to: {new_handle or '(cleared)'}",
            })
            return

        if command == "/titlepos":
            val = text.partition(" ")[2].strip().lower()
            prefs = _load_prefs()
            if val not in _TITLE_POS_ORDER:
                cur_pos = prefs.get("title_position", "top")
                val = _TITLE_POS_ORDER[(_TITLE_POS_ORDER.index(cur_pos) + 1) % len(_TITLE_POS_ORDER)] if cur_pos in _TITLE_POS_ORDER else "top"
            prefs["title_position"] = val
            _save_prefs(prefs)
            sid = _ACTIVE_SESSION_BY_CHAT.get(chat_id)
            if sid and sid in _REEL_SESSIONS:
                _REEL_SESSIONS[sid]["title_position"] = val
                _refresh_picker_message(_REEL_SESSIONS[sid])
            _telegram("sendMessage", {"chat_id": chat_id, "text": f"✅ Title placement set to: {_TITLE_POS_LABELS.get(val, val)}"})
            return

        if command == "/titlefont":
            val = text.partition(" ")[2].strip().lower()
            prefs = _load_prefs()
            if val not in _TITLE_FONT_ORDER:
                cur_f = prefs.get("title_font", "impact")
                val = _TITLE_FONT_ORDER[(_TITLE_FONT_ORDER.index(cur_f) + 1) % len(_TITLE_FONT_ORDER)] if cur_f in _TITLE_FONT_ORDER else "impact"
            prefs["title_font"] = val
            _save_prefs(prefs)
            sid = _ACTIVE_SESSION_BY_CHAT.get(chat_id)
            if sid and sid in _REEL_SESSIONS:
                _REEL_SESSIONS[sid]["title_font"] = val
                _refresh_picker_message(_REEL_SESSIONS[sid])
            _telegram("sendMessage", {"chat_id": chat_id, "text": f"✅ Title font set to: {_TITLE_FONT_LABELS.get(val, val)}"})
            return

        if command == "/title":
            rest = text.partition(" ")[2].strip()
            m_title = re.match(r"^(\d+)[\s:.\-]+(.+)$", rest)
            sid = _ACTIVE_SESSION_BY_CHAT.get(chat_id)
            if not sid or sid not in _REEL_SESSIONS:
                _telegram("sendMessage", {"chat_id": chat_id, "text": "No active Reel picker session. Send a video URL first, then reply `/title 1 Your Hook`."})
                return
            if not m_title:
                _telegram("sendMessage", {"chat_id": chat_id, "text": "Usage: `/title 1 Your New Title`"})
                return
            idx = int(m_title.group(1)) - 1
            new_t = m_title.group(2).strip()[:140]
            session = _REEL_SESSIONS[sid]
            if not (0 <= idx < len(session["candidates"])):
                _telegram("sendMessage", {"chat_id": chat_id, "text": f"Pick a clip number between 1 and {len(session['candidates'])}."})
                return
            session["custom_titles"][idx] = new_t
            _refresh_picker_message(session)
            _telegram("sendMessage", {"chat_id": chat_id, "text": f"✅ Updated Clip #{idx + 1} title to: {new_t}"})
            return

        if command == "/igstatus":
            try:
                from backend.services.instagram import public_url_health
                ready = public_url_health()
                _telegram("sendMessage", {
                    "chat_id": chat_id,
                    "text": (
                        f"Instagram configured: {bool(settings.IG_USER_ID and settings.IG_TOKEN)}\n"
                        f"Public media mode: {ready.get('mode', 'unknown')} ({ready.get('message', '')})"
                    ),
                })
            except Exception as exc:
                _telegram("sendMessage", {"chat_id": chat_id, "text": f"[IG Status] Error: {exc}"})
            return

        url_match = re.search(r"https?://[^\s<>]+", text)
        if url_match:
            url = url_match.group(0).rstrip(".,!?)]")
            idea_id = _save_link(text, url)
            _PENDING_NOTES.pop(chat_id, None)
            if command == "/reels":
                _launch_bg(_start_reels_pipeline, chat_id, url, f"idea #{idea_id}")
                return
            keyboard = {"inline_keyboard": [[
                {"text": "🧠 Decode it", "callback_data": f"decode:{idea_id}"},
                {"text": "🎬 Make Reels (AI Clips)", "callback_data": f"reels_start:{idea_id}"},
            ]]}
            _telegram("sendMessage", {
                "chat_id": chat_id,
                "text": f"Saved idea #{idea_id}. Pick an action:",
                "reply_markup": keyboard,
            })
            return

        # Quick text controls for an active Telegram Reel picker session
        active_sid = _ACTIVE_SESSION_BY_CHAT.get(chat_id)
        if active_sid and active_sid in _REEL_SESSIONS:
            session = _REEL_SESSIONS[active_sid]
            raw_txt = text.strip()
            clean = raw_txt.lower()
            if clean == "render":
                _launch_bg(_render_telegram_session, session)
                return
            if raw_txt.startswith("@") and " " not in raw_txt and len(raw_txt) <= 48:
                prefs = _load_prefs()
                prefs["page_handle"] = raw_txt
                _save_prefs(prefs)
                session["page_handle"] = raw_txt
                _refresh_picker_message(session)
                _telegram("sendMessage", {"chat_id": chat_id, "text": f"✅ Handle updated to `{raw_txt}` and saved as default."})
                return
            m_ct = re.match(r"^(?:title\s+)?(\d+)\s*[:\-]\s*(.+)$", raw_txt, flags=re.I)
            if m_ct:
                idx = int(m_ct.group(1)) - 1
                new_t = m_ct.group(2).strip()[:140]
                if 0 <= idx < len(session["candidates"]) and new_t:
                    session["custom_titles"][idx] = new_t
                    _refresh_picker_message(session)
                    _telegram("sendMessage", {"chat_id": chat_id, "text": f"✅ Updated Clip #{idx + 1} title to: {new_t}"})
                    return
            if re.fullmatch(r"[\d,\s]+", clean):
                max_idx = len(session["candidates"]) - 1
                picks = {int(n) - 1 for n in re.findall(r"\d+", clean) if 1 <= int(n) <= max_idx + 1}
                if picks:
                    session["selected"] = picks
                    _refresh_picker_message(session)
                    _telegram("sendMessage", {
                        "chat_id": chat_id,
                        "text": f"Updated selection to clip(s): {', '.join(str(i + 1) for i in sorted(picks))}. Tap 🚀 Cut & Render or reply `render`.",
                    })
                    return

        pending_id = _PENDING_NOTES.pop(chat_id, None)
        if command == "/transcript":
            if not pending_id:
                _telegram("sendMessage", {"chat_id": chat_id, "text": "Decode a saved idea first, then send /transcript followed by its transcript."})
                return
            notes = text.partition(" ")[2].strip()[:30000]
            if not notes:
                _PENDING_NOTES[chat_id] = pending_id
                _telegram("sendMessage", {"chat_id": chat_id, "text": "Send /transcript followed by the pasted transcript."})
                return
            with creator_store.connect() as db:
                db.execute("UPDATE ideas SET note=?,transcript=? WHERE id=? AND creator_id=1", (notes, notes, pending_id))
            _telegram("sendMessage", {"chat_id": chat_id, "text": "Transcript received. Decoding…"})
            _decode_idea(pending_id, chat_id, transcript=notes)
            return
        if pending_id and text.strip():
            notes = text.strip()[:30000]
            with creator_store.connect() as db:
                db.execute("UPDATE ideas SET note=?,transcript=? WHERE id=? AND creator_id=1",
                           (notes, notes, pending_id))
            _telegram("sendMessage", {"chat_id": chat_id, "text": "Got your notes. Decoding the saved idea…"})
            _decode_idea(pending_id, chat_id, transcript=notes)
            return
        _telegram("sendMessage", {
            "chat_id": chat_id,
            "text": "Send a public video/reel link (or `/reels <url>`), or paste notes after tapping Decode it.",
        })
        return

    callback = update.get("callback_query")
    if not callback:
        return
    chat_id = str(callback.get("message", {}).get("chat", {}).get("id", ""))
    sender_id = str(callback.get("from", {}).get("id", ""))
    allowed_user = settings.TELEGRAM_USER_ID or settings.TELEGRAM_CHAT_ID
    if chat_id != settings.TELEGRAM_CHAT_ID or sender_id != allowed_user:
        return
    data = callback.get("data", "")

    if data.startswith("decode:"):
        _telegram("answerCallbackQuery", {"callback_query_id": callback["id"], "text": "Decoding this idea…"})
        try:
            idea_id = int(data.split(":", 1)[1])
            _launch_bg(_decode_idea, idea_id, chat_id)
        except Exception as exc:
            logger.warning("Telegram idea decode failed (%s)", type(exc).__name__)
            _telegram("sendMessage", {"chat_id": chat_id, "text": "Couldn't start decode. Check model availability."})
        return

    if data.startswith("reels_start:"):
        _telegram("answerCallbackQuery", {"callback_query_id": callback["id"], "text": "Starting Video-to-Reels pipeline…"})
        try:
            idea_id = int(data.split(":", 1)[1])
            with creator_store.connect() as db:
                row = db.execute("SELECT url,title FROM ideas WHERE id=? AND creator_id=1", (idea_id,)).fetchone()
            if not row:
                _telegram("sendMessage", {"chat_id": chat_id, "text": "Saved idea no longer exists."})
                return
            _launch_bg(_start_reels_pipeline, chat_id, row["url"], row["title"] or f"idea #{idea_id}")
        except Exception as exc:
            logger.warning("Telegram reels_start failed (%s)", type(exc).__name__)
            _telegram("sendMessage", {"chat_id": chat_id, "text": f"Couldn't start Reels pipeline: {exc}"})
        return

    if data.startswith("tg_tog:"):
        _, sid, idx_str = data.split(":", 2)
        session = _REEL_SESSIONS.get(sid)
        if not session:
            _telegram("answerCallbackQuery", {"callback_query_id": callback["id"], "text": "Session expired. Send link again."})
            return
        idx = int(idx_str)
        if idx in session["selected"]:
            session["selected"].remove(idx)
        else:
            session["selected"].add(idx)
        _telegram("answerCallbackQuery", {"callback_query_id": callback["id"]})
        _refresh_picker_message(session)
        return

    if data.startswith(("tg_tpl:", "tg_lay:", "tg_cap:", "tg_tpos:", "tg_tfnt:", "tg_hnd:")):
        kind, sid = data.split(":", 1)
        session = _REEL_SESSIONS.get(sid)
        if not session:
            _telegram("answerCallbackQuery", {"callback_query_id": callback["id"], "text": "Session expired. Send link again."})
            return
        if kind == "tg_hnd":
            _telegram("answerCallbackQuery", {"callback_query_id": callback["id"], "text": "Send @yourpage or title 1: Hook text"})
            _telegram("sendMessage", {
                "chat_id": chat_id,
                "text": (
                    f"✍️ Current handle: `{session.get('page_handle') or '(none)'}`\n"
                    "• Send `@yourpage` (or `/handle clear`) to change watermark\n"
                    "• Send `title 1: Your Hook Title` to rename any clip title\n"
                    "• Or tap 🏷️ Title / 🔤 Font buttons above"
                ),
            })
            return
        prefs = _load_prefs()
        if kind == "tg_tpl":
            cur = _TEMPLATE_ORDER.index(session["template"]) if session["template"] in _TEMPLATE_ORDER else 0
            session["template"] = _TEMPLATE_ORDER[(cur + 1) % len(_TEMPLATE_ORDER)]
            prefs["template"] = session["template"]
        elif kind == "tg_lay":
            cur = _LAYOUT_ORDER.index(session["layout"]) if session["layout"] in _LAYOUT_ORDER else 0
            session["layout"] = _LAYOUT_ORDER[(cur + 1) % len(_LAYOUT_ORDER)]
            prefs["layout"] = session["layout"]
        elif kind == "tg_cap":
            cur = _CAPTION_ORDER.index(session["caption_style"]) if session["caption_style"] in _CAPTION_ORDER else 0
            session["caption_style"] = _CAPTION_ORDER[(cur + 1) % len(_CAPTION_ORDER)]
            prefs["caption_style"] = session["caption_style"]
        elif kind == "tg_tpos":
            cur_tp = session.get("title_position", "top")
            cur = _TITLE_POS_ORDER.index(cur_tp) if cur_tp in _TITLE_POS_ORDER else 0
            session["title_position"] = _TITLE_POS_ORDER[(cur + 1) % len(_TITLE_POS_ORDER)]
            prefs["title_position"] = session["title_position"]
        elif kind == "tg_tfnt":
            cur_tf = session.get("title_font", "impact")
            cur = _TITLE_FONT_ORDER.index(cur_tf) if cur_tf in _TITLE_FONT_ORDER else 0
            session["title_font"] = _TITLE_FONT_ORDER[(cur + 1) % len(_TITLE_FONT_ORDER)]
            prefs["title_font"] = session["title_font"]
        _save_prefs(prefs)
        _telegram("answerCallbackQuery", {"callback_query_id": callback["id"]})
        _refresh_picker_message(session)
        return

    if data.startswith("tg_go:"):
        sid = data.split(":", 1)[1]
        session = _REEL_SESSIONS.get(sid)
        if not session:
            _telegram("answerCallbackQuery", {"callback_query_id": callback["id"], "text": "Session expired. Send link again."})
            return
        _telegram("answerCallbackQuery", {"callback_query_id": callback["id"], "text": "Rendering selected Reels…"})
        _launch_bg(_render_telegram_session, session)
        return

    if data.startswith("tg_save:"):
        clip_id = int(data.split(":", 1)[1])
        _telegram("answerCallbackQuery", {"callback_query_id": callback["id"], "text": "Saving to 7-day Collection…"})
        _launch_bg(_save_clip_from_telegram, clip_id, chat_id)
        return

    if data.startswith("tg_ig:"):
        clip_id = int(data.split(":", 1)[1])
        rows = creator_store.rows("SELECT title FROM short_clips WHERE id=? AND creator_id=1", (clip_id,))
        clip_title = rows[0]["title"] if rows else f"Clip #{clip_id}"
        _telegram("answerCallbackQuery", {"callback_query_id": callback["id"], "text": "Tap Confirm to publish."})
        _telegram("sendMessage", {
            "chat_id": chat_id,
            "text": f"⚠️ Confirm Instagram Reel publish?\n🎬 {clip_title}",
            "reply_markup": {"inline_keyboard": [[
                {"text": "✅ Confirm Post to IG", "callback_data": f"tg_ig_confirm:{clip_id}"},
                {"text": "❌ Cancel", "callback_data": f"tg_ig_cancel:{clip_id}"},
            ]]},
        })
        return

    if data.startswith("tg_ig_confirm:"):
        clip_id = int(data.split(":", 1)[1])
        _telegram("answerCallbackQuery", {"callback_query_id": callback["id"], "text": "Confirmed! Posting to Instagram…"})
        _launch_bg(_post_clip_from_telegram, clip_id, chat_id)
        return

    if data.startswith("tg_ig_cancel:"):
        _telegram("answerCallbackQuery", {"callback_query_id": callback["id"], "text": "Publish cancelled."})
        _telegram("sendMessage", {"chat_id": chat_id, "text": "Cancelled Instagram publish."})
        return

    if data.startswith("sched_confirm:"):
        from backend.services.creator_library import confirm_scheduled_post
        sched_id = int(data.split(":", 1)[1])
        res = confirm_scheduled_post(sched_id)
        _telegram("answerCallbackQuery", {"callback_query_id": callback["id"], "text": "Schedule confirmed!" if res else "Not found."})
        _telegram("sendMessage", {"chat_id": chat_id, "text": f"✅ Confirmed scheduled post #{sched_id}." if res else f"Schedule #{sched_id} not found."})
        return

    if data.startswith(("batch_ok:", "batch_regen:", "batch_skip:")):
        action, batch_id, idx_s = data.split(":", 2)
        idx = int(idx_s)
        batch = _BATCH_SESSIONS.get(batch_id) or creator_store.get_setting(f"batch_{batch_id}")
        if not batch:
            _telegram("answerCallbackQuery", {"callback_query_id": callback["id"], "text": "Batch expired."})
            return
        msg_id = callback.get("message", {}).get("message_id")
        item = batch["items"][idx]
        if action == "batch_ok":
            item["decision"] = "approved"
            with creator_store.connect() as db:
                db.execute(
                    "INSERT INTO calendar_items (slot_date,slot_time,platform,topic,status,content) VALUES (?,?,?,?,?,?)",
                    (item["slot_date"], item["slot_time"], "instagram_" + item["kind"], item["title"], "approved", item["caption"]),
                )
            batch["cursor"] = idx + 1
            _telegram("answerCallbackQuery", {"callback_query_id": callback["id"], "text": "Approved -> added to Calendar!"})
        elif action == "batch_skip":
            item["decision"] = "skipped"
            batch["cursor"] = idx + 1
            _telegram("answerCallbackQuery", {"callback_query_id": callback["id"], "text": "Skipped."})
        elif action == "batch_regen":
            _telegram("answerCallbackQuery", {"callback_query_id": callback["id"], "text": "Regenerating hook & caption…"})
            from backend.services.instagram import generate_caption_with_hashtags
            item["caption"] = generate_caption_with_hashtags(item["title"], item.get("hook", ""), cta_variant="save")
        _BATCH_SESSIONS[batch_id] = batch
        creator_store.set_setting(f"batch_{batch_id}", batch)
        _send_batch_card(batch, message_id=msg_id)
        return


def _decode_idea(idea_id: int, chat_id: str, transcript: str = "") -> None:
    with creator_store.connect() as db:
        idea = db.execute("SELECT * FROM ideas WHERE id=? AND creator_id=1", (idea_id,)).fetchone()
    if not idea:
        raise RuntimeError("Saved idea no longer exists")
    transcript = transcript.strip() or idea["note"].strip()
    if not transcript:
        host = (urlparse(idea["url"]).hostname or "").lower()
        is_instagram = host == "instagram.com" or host.endswith(".instagram.com")
        is_youtube = host in {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}
        if is_instagram or is_youtube:
            _telegram("sendMessage", {
                "chat_id": chat_id,
                "text": "Trying yt-dlp, then Whisper (Hinglish). This can take a couple of minutes.",
            })
            try:
                from backend.services.reel_transcript import fetch_video_transcript
                transcript = fetch_video_transcript(idea["url"])
            except Exception as download_exc:
                from backend.services.transcription import TranscriptQualityError
                if isinstance(download_exc, TranscriptQualityError):
                    _telegram("sendMessage", {"chat_id": chat_id, "text": str(download_exc)})
                    return
                if is_youtube:
                    try:
                        from backend.services.youtube_transcript import fetch_youtube_transcript
                        transcript = fetch_youtube_transcript(idea["url"])
                    except Exception as caption_exc:
                        _PENDING_NOTES[chat_id] = idea_id
                        error_text = f"{download_exc} {caption_exc}".casefold()
                        youtube_blocked = "sign in" in error_text or "not a bot" in error_text or "bot check" in error_text
                        logger.info("Could not download/transcribe video for idea %s (%s)", idea_id, type(caption_exc).__name__)
                        guidance = (
                            "YouTube requested sign-in or an anti-bot check, so automatic download and captions were blocked. "
                            if youtube_blocked else "Kiln couldn't download the video or find public captions. "
                        )
                        _telegram("sendMessage", {
                            "chat_id": chat_id,
                            "text": guidance + "Paste the transcript or a few notes in your next message and I'll analyze them.",
                        })
                        return
                else:
                    _PENDING_NOTES[chat_id] = idea_id
                    logger.info("Could not download/transcribe Reel for idea %s (%s)", idea_id, type(download_exc).__name__)
                    _telegram("sendMessage", {
                        "chat_id": chat_id,
                        "text": "I couldn't download or transcribe this Reel. Paste the transcript or notes in your next message.",
                    })
                    return
        else:
            try:
                from backend.services.youtube_transcript import fetch_youtube_transcript
                transcript = fetch_youtube_transcript(idea["url"])
            except Exception as exc:
                _PENDING_NOTES[chat_id] = idea_id
                logger.info("Could not fetch public captions for idea %s (%s)", idea_id, type(exc).__name__)
                _telegram("sendMessage", {
                    "chat_id": chat_id,
                    "text": "Couldn't fetch public captions. Paste a transcript or a few notes in your next message.",
                })
                return
    from backend.services.ideas import decode_reference
    from backend.services.transcription import TranscriptQualityError
    try:
        analysis = decode_reference(idea["title"], idea["url"], transcript)
    except TranscriptQualityError as exc:
        _telegram("sendMessage", {"chat_id": chat_id, "text": str(exc)})
        return
    with creator_store.connect() as db:
        db.execute("UPDATE ideas SET transcript=?,decoded=? WHERE id=? AND creator_id=1", (transcript, analysis, idea_id))
    _telegram("sendMessage", {"chat_id": chat_id, "text": analysis[:4000] or "No analysis returned."})


async def run_telegram_idea_bot() -> None:
    """Long-poll Telegram updates. No task starts until token and chat ID are set."""
    offset = 0
    while True:
        try:
            result = await asyncio.to_thread(_telegram, "getUpdates", {
                "offset": offset, "timeout": 25, "allowed_updates": ["message", "channel_post", "callback_query"]
            })
            for update in result.get("result", []):
                offset = max(offset, int(update.get("update_id", 0)) + 1)
                await asyncio.to_thread(_handle_update, update)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            message = str(exc)
            if settings.TELEGRAM_BOT_TOKEN:
                message = message.replace(settings.TELEGRAM_BOT_TOKEN, "[redacted]")
            logger.warning("Telegram polling failed (%s): %s; retrying", type(exc).__name__, message[:400])
            await asyncio.sleep(5)
