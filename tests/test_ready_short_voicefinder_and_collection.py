"""Tests for Ready-Short import/dubbing, Collection sorting, VoiceFinder TTS, and Viral Skills."""
from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.main import app
from backend.services import cloud_schedule, creator_library, creator_store, shorts, telegram_idea_bot, viral_skills, voicefinder
from backend.utils.subprocess_utils import windows_no_window_kwargs


def _make_sample_mp4(path: Path, duration: float = 2.0) -> None:
    subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", f"color=c=black:s=360x640:d={duration}",
            "-f", "lavfi", "-i", f"sine=frequency=440:duration={duration}",
            "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac",
            "-shortest", str(path),
        ],
        check=True,
        capture_output=True,
        timeout=30,
        **windows_no_window_kwargs(),
    )


def _make_sample_mp3(path: Path, duration: float = 1.5) -> None:
    subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", f"sine=frequency=520:duration={duration}",
            "-c:a", "libmp3lame", str(path),
        ],
        check=True,
        capture_output=True,
        timeout=30,
        **windows_no_window_kwargs(),
    )


def test_collection_sorting_modes(tmp_path, monkeypatch):
    monkeypatch.setattr(creator_store.settings, "CREATOR_DB_PATH", str(tmp_path / "sort.db"))
    creator_store.init()
    monkeypatch.setattr(creator_library, "MEDIA_ROOT", tmp_path / "media")
    monkeypatch.setattr(creator_library, "COLLECTION_ROOT", tmp_path / "media" / "collection")

    a = creator_library.create_asset("reel", "Zebra Video", "Cap Z", ["z.mp4"])
    b = creator_library.create_asset("reel", "Alpha Video", "Cap A", ["a.mp4"], pinned=True)
    c = creator_library.create_asset("reel", "Middle Video", "Cap M", ["m.mp4"])

    titles_alpha = [x["title"] for x in creator_library.list_assets(sort="title")]
    assert titles_alpha == ["Alpha Video", "Middle Video", "Zebra Video"]

    pinned_first = [x["title"] for x in creator_library.list_assets(sort="pinned_newest")]
    assert pinned_first[0] == "Alpha Video"
    assert c["id"] and b["id"] and a["id"]

    # Mark Alpha Video as published and schedule Middle Video -> test not_uploaded and scheduled filters
    from datetime import datetime, timedelta, timezone
    monkeypatch.setattr(creator_library.settings, "CLOUD_SCHEDULING", False)
    with creator_store.connect() as db:
        db.execute("UPDATE creator_assets SET published_at=? WHERE id=?", (creator_library.utc_iso(), b["id"]))
    creator_library.schedule_asset(c["id"], datetime.now(timezone.utc) + timedelta(days=1), permission_status="own_content")

    not_uploaded_titles = {x["title"] for x in creator_library.list_assets(sort="not_uploaded")}
    assert not_uploaded_titles == {"Zebra Video", "Middle Video"}

    scheduled_titles = [x["title"] for x in creator_library.list_assets(sort="scheduled")]
    assert scheduled_titles == ["Middle Video"]


def test_import_ready_short_and_voiceover_dub(tmp_path, monkeypatch):
    monkeypatch.setattr(shorts, "MEDIA_ROOT", tmp_path / "media")
    monkeypatch.setattr(shorts, "SHORTS_ROOT", tmp_path / "media" / "shorts")

    src = tmp_path / "my_ready_short.mp4"
    _make_sample_mp4(src, duration=2.0)

    imported = shorts.import_ready_short(
        src,
        title="Ready Clip",
        caption="Already edited short",
        platform="instagram_reel",
        auto_transcribe=False,
    )
    assert imported["title"] == "Ready Clip"
    assert imported["duration"] >= 1.5
    assert imported["meta"]["imported_ready"] is True
    assert (shorts.MEDIA_ROOT / imported["path"]).is_file()

    vo_audio = tmp_path / "bernard.mp3"
    _make_sample_mp3(vo_audio, duration=1.5)
    dubbed = shorts.dub_short_with_voiceover(
        {"id": 99, "path": imported["path"], "raw_path": imported["raw_path"], "duration": imported["duration"], "meta_json": "{}"},
        vo_audio,
        replace_original=True,
    )
    assert dubbed["meta"]["voiceover_dubbed"] is True
    assert (shorts.MEDIA_ROOT / dubbed["path"]).is_file()


def test_voicefinder_resolve_and_mocked_tts(tmp_path, monkeypatch):
    monkeypatch.setattr(voicefinder, "MEDIA_ROOT", tmp_path / "media")
    monkeypatch.setattr(voicefinder, "VOICEOVER_ROOT", tmp_path / "media" / "voiceovers")
    monkeypatch.setattr(voicefinder.settings, "VOICEFINDER_API_KEY", "vf_test_dummy")

    vid, name = voicefinder.resolve_voice("bernard")
    assert vid == voicefinder.BERNARD_VOICE_ID
    assert name == "Bernard"

    sample_mp3 = tmp_path / "resp.mp3"
    _make_sample_mp3(sample_mp3, duration=1.2)

    class _FakeResp:
        status_code = 200
        headers = {"content-type": "audio/mpeg"}
        content = sample_mp3.read_bytes()

    with patch("backend.services.voicefinder.requests.post", return_value=_FakeResp()):
        out = voicefinder.synthesize_speech("Hello from Bernard", voice_id="bernard")
    assert out["voice_id"] == voicefinder.BERNARD_VOICE_ID
    assert out["voice_name"] == "Bernard"
    assert Path(out["abs_path"]).is_file()


def test_viral_skills_hooks_and_humanizer_fallback():
    with patch("backend.services.viral_skills.call_llm", side_effect=RuntimeError("offline")):
        hooks = viral_skills.build_viral_hooks("Local AI Video Editing")
        assert len(hooks["hooks"]) >= 5
        assert hooks["caption_first_line"]

        cleaned = viral_skills.humanize_copy("In today's fast-paced world, AI — a true game-changer — helps creators.")
        assert "In today's" not in cleaned
        assert "—" not in cleaned

    title = shorts._concise_clip_title("So do an extensive research of this and give me a list of 100 roles for the product team.")
    assert len(title) <= 42
    assert not title.lower().startswith("so ")
    assert len(title.split()) <= 6


def test_creator_api_ready_short_and_collection_sort(tmp_path, monkeypatch):
    monkeypatch.setattr(creator_store.settings, "CREATOR_DB_PATH", str(tmp_path / "api.db"))
    creator_store.init()
    monkeypatch.setattr(shorts, "MEDIA_ROOT", tmp_path / "media")
    monkeypatch.setattr(shorts, "SHORTS_ROOT", tmp_path / "media" / "shorts")
    monkeypatch.setattr(creator_library, "MEDIA_ROOT", tmp_path / "media")
    monkeypatch.setattr(creator_library, "COLLECTION_ROOT", tmp_path / "media" / "collection")

    src = tmp_path / "upload_short.mp4"
    _make_sample_mp4(src, duration=2.0)

    client = TestClient(app)
    headers = {"x-session-id": "guest@kiln.local"}

    with src.open("rb") as fh:
        res = client.post(
            "/api/creator/shorts/import-short",
            headers=headers,
            files={"file": ("upload_short.mp4", fh, "video/mp4")},
            data={"title": "Uploaded Ready Short", "auto_transcribe": "false"},
        )
    assert res.status_code == 200, res.text
    clip = res.json()["data"]["clip"]
    assert clip["id"] >= 1

    col_res = client.get("/api/creator/collection?sort=title", headers=headers)
    assert col_res.status_code == 200

    with patch("backend.services.viral_skills.call_llm", side_effect=RuntimeError("offline")):
        hook_res = client.post("/api/creator/hooks/generate", headers=headers, json={"topic": "AI Reel Editing"})
        assert hook_res.status_code == 200
        assert len(hook_res.json()["data"]["hooks"]) >= 5

        hum_res = client.post("/api/creator/humanize", headers=headers, json={"text": "Let's dive in — it's a game-changer."})
        assert hum_res.status_code == 200
        assert "—" not in hum_res.json()["data"]["text"]


def test_cloud_schedule_upload_compresses_oversize_and_surfaces_error(tmp_path, monkeypatch):
    monkeypatch.setattr(cloud_schedule.settings, "SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setattr(cloud_schedule.settings, "SUPABASE_SERVICE_KEY", "srv_test_key")
    monkeypatch.setattr(cloud_schedule.settings, "CLOUD_BUCKET", "scheduled-media")
    monkeypatch.setattr(cloud_schedule, "MAX_CLOUD_UPLOAD_BYTES", 100)

    sample = tmp_path / "big_reel.mp4"
    _make_sample_mp4(sample, duration=1.5)
    compressed_out = tmp_path / "compressed_reel.mp4"
    compressed_out.write_bytes(b"small-mp4-bytes")

    captured_uploads = []

    class _FakeUploadResp:
        def __init__(self, status_code=200, text="OK"):
            self.status_code = status_code
            self.text = text

    def _fake_post(url, headers=None, content=None, timeout=600):
        captured_uploads.append((url, headers, content))
        return _FakeUploadResp(200, "OK")

    with patch("backend.services.cloud_schedule._compress_for_cloud_upload", return_value=compressed_out) as mock_comp, \
         patch("backend.services.cloud_schedule.httpx.post", side_effect=_fake_post):
        object_name = cloud_schedule.upload(sample)

    mock_comp.assert_called_once()
    assert object_name.endswith(".mp4")
    assert captured_uploads and captured_uploads[0][0] == f"https://example.supabase.co/storage/v1/object/scheduled-media/{object_name}"
    assert captured_uploads[0][1].get("x-upsert") == "true"
    assert captured_uploads[0][2] == b"small-mp4-bytes"
    assert not compressed_out.exists()

    def _fail_post(url, headers=None, content=None, timeout=600):
        return _FakeUploadResp(400, '{"error":"Payload too large"}')

    monkeypatch.setattr(cloud_schedule, "MAX_CLOUD_UPLOAD_BYTES", 10 * 1024 * 1024)
    with patch("backend.services.cloud_schedule.httpx.post", side_effect=_fail_post):
        try:
            cloud_schedule.upload(sample)
            assert False, "Expected RuntimeError on 400 upload"
        except RuntimeError as exc:
            assert "Payload too large" in str(exc)


def test_telegram_bot_title_and_handle_controls(tmp_path, monkeypatch):
    monkeypatch.setattr(creator_store.settings, "CREATOR_DB_PATH", str(tmp_path / "tg.db"))
    creator_store.init()
    monkeypatch.setattr(telegram_idea_bot.settings, "TELEGRAM_CHAT_ID", "1001")
    monkeypatch.setattr(telegram_idea_bot.settings, "TELEGRAM_USER_ID", "1001")
    telegram_idea_bot._REEL_SESSIONS.clear()
    telegram_idea_bot._ACTIVE_SESSION_BY_CHAT.clear()

    sent_msgs = []
    monkeypatch.setattr(telegram_idea_bot, "_telegram", lambda method, payload=None: sent_msgs.append((method, payload)) or {"ok": True, "result": {"message_id": 1}})

    analysis_path = tmp_path / "analysis.json"
    analysis_path.write_text('{"candidates": [{"title": "Original Hook", "start": 0.0, "end": 15.0}]}', encoding="utf-8")

    sid = "sess1"
    telegram_idea_bot._ACTIVE_SESSION_BY_CHAT["1001"] = sid
    telegram_idea_bot._REEL_SESSIONS[sid] = {
        "id": sid,
        "chat_id": "1001",
        "message_id": 42,
        "analysis_file": str(analysis_path),
        "candidates": [{"title": "Original Hook", "start": 0.0, "end": 15.0, "duration_s": 15.0, "reason": "hook"}],
        "custom_titles": {0: "Original Hook"},
        "selected": {0},
        "template": "viral_pop",
        "layout": "fit",
        "caption_style": "glow",
        "caption_y_pct": 85,
        "title_position": "top",
        "title_font": "impact",
        "title_size": 44,
        "page_handle": "@oldpage",
    }

    def _msg(text):
        telegram_idea_bot._handle_update({"message": {"chat": {"id": 1001}, "from": {"id": 1001}, "text": text}})

    _msg("/handle @lazycodex_media")
    _msg("/titlepos bottom")
    _msg("/titlefont segoe_bold")
    _msg("/title 1 Sharper New Hook")

    sess = telegram_idea_bot._REEL_SESSIONS[sid]
    assert sess["page_handle"] == "@lazycodex_media"
    assert sess["title_position"] == "bottom"
    assert sess["title_font"] == "segoe_bold"
    assert sess["custom_titles"][0] == "Sharper New Hook"

    # Inline button callbacks cycle title_position and title_font
    telegram_idea_bot._handle_update({"callback_query": {"id": "cb1", "from": {"id": 1001}, "message": {"chat": {"id": 1001}}, "data": f"tg_tpos:{sid}"}})
    telegram_idea_bot._handle_update({"callback_query": {"id": "cb2", "from": {"id": 1001}, "message": {"chat": {"id": 1001}}, "data": f"tg_tfnt:{sid}"}})
    assert sess["title_position"] == "none"
    assert sess["title_font"] == "georgia_bold"

    # Quick-text reply inside active session
    _msg("title 1: Final Viral Hook")
    _msg("@brand_new")
    assert sess["custom_titles"][0] == "Final Viral Hook"
    assert sess["page_handle"] == "@brand_new"

    captured_render = {}
    def _fake_render(*args, **kwargs):
        captured_render.update(kwargs)
        return []

    with patch("backend.services.shorts.render_selected_clips", side_effect=_fake_render):
        telegram_idea_bot._render_telegram_session(sess)
    assert captured_render["title_position"] == "none"
    assert captured_render["title_font"] == "georgia_bold"
    assert captured_render["page_handle"] == "@brand_new"
    assert captured_render["custom_titles"][0] == "Final Viral Hook"


def test_save_clip_to_collection_after_batch_and_raw_fallback(tmp_path, monkeypatch):
    monkeypatch.setattr(creator_store.settings, "CREATOR_DB_PATH", str(tmp_path / "batch.db"))
    creator_store.init()
    monkeypatch.setattr(shorts, "MEDIA_ROOT", tmp_path / "media")
    monkeypatch.setattr(shorts, "SHORTS_ROOT", tmp_path / "media" / "shorts")
    monkeypatch.setattr(creator_library, "MEDIA_ROOT", tmp_path / "media")
    monkeypatch.setattr(creator_library, "COLLECTION_ROOT", tmp_path / "media" / "collection")

    (tmp_path / "media" / "shorts").mkdir(parents=True, exist_ok=True)
    clip_ids = []
    with creator_store.connect() as db:
        for i in range(6):
            rel = f"shorts/clip_{i}.mp4"
            raw_rel = f"shorts/raw_{i}.mp4"
            (tmp_path / "media" / rel).write_bytes(b"mp4data")
            (tmp_path / "media" / raw_rel).write_bytes(b"rawmp4")
            db.execute(
                "INSERT INTO short_clips (path,raw_path,title,hook,caption,meta_json,platform,duration) VALUES (?,?,?,?,?,?,?,?)",
                (rel, raw_rel, f"Clip {i}", "hook", "cap", "{}", "instagram_reel", 15.0),
            )
            clip_ids.append(db.execute("SELECT last_insert_rowid()").fetchone()[0])

    client = TestClient(app)
    headers = {"x-session-id": "guest@kiln.local"}

    # Listing shorts with higher retention must not prune Clip 0 out of the 6-clip batch
    list_res = client.get("/api/creator/shorts", headers=headers)
    assert list_res.status_code == 200

    # Remove rendered file for Clip 0 so Save exercises raw_path fallback too
    (tmp_path / "media" / "shorts/clip_0.mp4").unlink()
    save_res = client.post(f"/api/creator/collection/clips/{clip_ids[0]}", headers=headers)
    assert save_res.status_code == 200, save_res.text
    assert save_res.json()["data"]["asset"]["title"] == "Clip 0"
