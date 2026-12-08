"""Offline tests for 7-day creator collection, scheduled autoposting, and writing improvements."""
import inspect
import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from backend.config.settings import settings
from backend.main import app
from backend.services import creator_library, creator_store
from backend.services.content_pipeline.agents.writer import WriterAgent
from backend.services.content_pipeline.repurposer import ContentRepurposer
from backend.services.instagram import generate_caption_with_hashtags


@pytest.fixture()
def isolated_creator_env(tmp_path, monkeypatch):
    db_path = tmp_path / "kiln_creator_test.db"
    media_root = tmp_path / "kiln_media"
    collection_root = media_root / "collection"
    shorts_root = media_root / "shorts"
    collection_root.mkdir(parents=True, exist_ok=True)
    shorts_root.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(settings, "CREATOR_DB_PATH", str(db_path))
    monkeypatch.setattr(settings, "DATA_DIR", tmp_path)
    monkeypatch.setattr(settings, "CLOUD_SCHEDULING", False)
    monkeypatch.setattr(creator_library, "MEDIA_ROOT", media_root)
    monkeypatch.setattr(creator_library, "COLLECTION_ROOT", collection_root)

    import backend.services.shorts as shorts_service
    monkeypatch.setattr(shorts_service, "MEDIA_ROOT", media_root)
    monkeypatch.setattr(shorts_service, "SHORTS_ROOT", shorts_root)

    creator_store.init()
    return tmp_path, media_root, collection_root, shorts_root


def _client():
    return TestClient(app), {"x-session-id": "guest@kiln.local"}


def test_collection_carousel_save_reopen_metadata_and_expiry_cleanup(isolated_creator_env):
    _tmp, media_root, collection_root, _shorts = isolated_creator_env
    client, headers = _client()
    jpeg_bytes = b"\xff\xd8\xff\xe0\x00\x10JFIF" + b"\x00" * 64
    metadata = {
        "slides": [
            {"slide_number": 1, "type": "hook", "headline": "Test Hook"},
            {"slide_number": 2, "type": "cta", "headline": "Save This"},
        ],
        "theme": "aura_glass",
        "aspect_ratio": "portrait",
        "author_handle": "@creator",
    }

    resp = client.post(
        "/api/creator/collection/carousel",
        headers=headers,
        data={
            "topic": "Local Carousel Test",
            "caption": "Sharp insight.\n\n#testing #kilnstudio",
            "metadata_json": json.dumps(metadata),
        },
        files=[
            ("slides", ("slide-01.jpg", jpeg_bytes, "image/jpeg")),
            ("slides", ("slide-02.jpg", jpeg_bytes, "image/jpeg")),
        ],
    )
    assert resp.status_code == 200, resp.text
    asset = resp.json()["data"]["asset"]
    assert asset["kind"] == "carousel"
    assert len(asset["files"]) == 2
    assert len(asset["preview_urls"]) == 2
    assert asset["metadata"]["theme"] == "aura_glass"
    assert asset["expires_in_seconds"] > 6 * 86400
    for rel in asset["files"]:
        assert (media_root / rel).is_file()

    # Force expiry on unscheduled asset -> cleanup removes DB row and disk files
    expired_iso = (datetime.now(timezone.utc) - timedelta(hours=2)).replace(microsecond=0).isoformat()
    with creator_store.connect() as db:
        db.execute("UPDATE creator_assets SET expires_at=? WHERE id=?", (expired_iso, asset["id"]))

    removed = creator_library.cleanup_expired_assets()
    assert removed == 1
    assert creator_library.get_asset(asset["id"]) is None
    assert list(collection_root.rglob("*.jpg")) == []


def test_collection_content_preserves_long_text_and_slides(isolated_creator_env):
    client, headers = _client()
    long_text = "Section detail. " * 300  # > 4,500 chars
    resp = client.post(
        "/api/creator/collection/content",
        headers=headers,
        json={
            "topic": "Deep Analysis",
            "caption": long_text,
            "format_type": "infometry_blog",
            "metadata": {"slides": [{"slide_number": 1, "headline": "Slide 1"}]},
        },
    )
    assert resp.status_code == 200, resp.text
    asset = resp.json()["data"]["asset"]
    assert len(asset["caption"]) <= 2200
    assert asset["metadata"]["format_type"] == "infometry_blog"
    assert asset["metadata"]["full_content"] == long_text.strip()
    assert asset["metadata"]["slides"][0]["headline"] == "Slide 1"


def test_collection_schedule_preserve_expiry_cancel_and_publish(isolated_creator_env, monkeypatch):
    _tmp, _media_root, _collection_root, shorts_root = isolated_creator_env
    client, headers = _client()

    clip_file = shorts_root / "sample_reel.mp4"
    clip_file.write_bytes(b"fake-mp4-data")
    with creator_store.connect() as db:
        cursor = db.execute(
            "INSERT INTO short_clips (path,title,hook,caption,platform,duration) VALUES (?,?,?,?,?,?)",
            ("shorts/sample_reel.mp4", "Sample Clip", "Strong hook", "Clip caption", "instagram_reel", 28.5),
        )
        clip_id = cursor.lastrowid

    saved = client.post(f"/api/creator/collection/clips/{clip_id}", headers=headers)
    assert saved.status_code == 200, saved.text
    asset = saved.json()["data"]["asset"]
    assert asset["kind"] == "reel"

    # Past schedule must be rejected
    past = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
    bad_sched = client.post(
        f"/api/creator/collection/{asset['id']}/schedule",
        headers=headers,
        json={"scheduled_at": past, "caption": "Too late"},
    )
    assert bad_sched.status_code == 422

    # Valid future schedule succeeds
    future = (datetime.now(timezone.utc) + timedelta(hours=3)).isoformat()
    ok_sched = client.post(
        f"/api/creator/collection/{asset['id']}/schedule",
        headers=headers,
        json={"scheduled_at": future, "caption": "Scheduled reel caption #kilnstudio"},
    )
    assert ok_sched.status_code == 200, ok_sched.text
    schedule_id = ok_sched.json()["data"]["scheduled_post"]["id"]

    # Duplicate active schedule on same asset is rejected
    dup_sched = client.post(
        f"/api/creator/collection/{asset['id']}/schedule",
        headers=headers,
        json={"scheduled_at": future, "caption": "Duplicate"},
    )
    assert dup_sched.status_code == 422

    # Expired asset with pending schedule MUST NOT be deleted by cleanup
    expired_iso = (datetime.now(timezone.utc) - timedelta(days=1)).replace(microsecond=0).isoformat()
    with creator_store.connect() as db:
        db.execute("UPDATE creator_assets SET expires_at=? WHERE id=?", (expired_iso, asset["id"]))
    assert creator_library.cleanup_expired_assets() == 0
    listed = client.get("/api/creator/collection", headers=headers).json()["data"]["assets"]
    assert any(item["id"] == asset["id"] for item in listed)

    # Deleting asset while scheduled is blocked
    del_blocked = client.delete(f"/api/creator/collection/{asset['id']}", headers=headers)
    assert del_blocked.status_code == 409

    # Make schedule due and run worker once with mocked Instagram helpers
    import backend.services.instagram as ig
    monkeypatch.setattr(ig, "validate_reel_file", lambda _p: {"duration_seconds": 28.5})
    monkeypatch.setattr(ig, "upload_to_public_url", lambda _p: "https://example.com/media/collection/reel.mp4")
    monkeypatch.setattr(ig, "post_reel", lambda _url, _cap: ("ig_12345", "https://instagram.com/p/test123/"))

    due_iso = (datetime.now(timezone.utc) - timedelta(seconds=10)).replace(microsecond=0).isoformat()
    with creator_store.connect() as db:
        db.execute("UPDATE scheduled_posts SET scheduled_at=? WHERE id=?", (due_iso, schedule_id))

    assert creator_library.process_due_scheduled_post() is True
    schedules = client.get("/api/creator/collection/schedules", headers=headers).json()["data"]["scheduled_posts"]
    assert schedules[0]["status"] == "published"
    assert schedules[0]["remote_id"] == "ig_12345"


def test_repurposer_json_cleaning_and_markdown_stripping():
    raw = """Here is your carousel:
```json
{
  "title": "**AI Agents in 2026**",
  "slides": [
    {
      "slide_number": 1,
      "type": "hook",
      "badge": "core shift",
      "headline": "**Local Models Cut API Costs**",
      "highlight_word": "API Costs",
      "body": "**First line** with `command`\\nSecond line concrete takeaway.",
      "source_tag": "Verified"
    },
    {
      "slide_number": 2,
      "type": "unknown_type",
      "headline": "Second Slide Title",
      "highlight_word": "NotInHeadline",
      "body": "Line A\\nLine B"
    }
  ]
}
```
"""
    cleaned = ContentRepurposer._clean_json(raw)
    parsed = json.loads(cleaned)
    slides = ContentRepurposer._normalize_slides(parsed["slides"])
    assert len(slides) == 2
    assert "**" not in slides[0]["headline"]
    assert "`" not in slides[0]["body"]
    assert slides[0]["badge"] == "CORE SHIFT"
    assert slides[0]["highlight_word"] == "API Costs"
    assert slides[1]["type"] == "cta"
    assert slides[1]["highlight_word"] == ""


def test_caption_generation_and_writer_prompt_hygiene():
    caption = generate_caption_with_hashtags(
        "Local Carousel Automation",
        "Line one explains local storage.\nLine two explains 7 day auto cleanup.",
    )
    assert "Local Carousel Automation" in caption
    assert "#kilnstudio" in caption
    assert "#slide" not in caption
    assert len(caption) <= 2200

    writer_src = inspect.getsource(WriterAgent.run)
    assert "Repomix" not in writer_src
    assert "Supermaven" not in writer_src


def test_instagram_supabase_public_url_fallback(tmp_path, monkeypatch):
    import backend.services.instagram as ig
    import backend.services.shorts as shorts_service

    media_root = tmp_path / "kiln_media"
    sample = media_root / "collection" / "slide-01.jpg"
    sample.parent.mkdir(parents=True, exist_ok=True)
    sample.write_bytes(b"\xff\xd8\xff\xe0test")

    monkeypatch.setattr(shorts_service, "MEDIA_ROOT", media_root)
    monkeypatch.setattr(ig.settings, "PUBLIC_BASE_URL", "")
    monkeypatch.setattr(ig.settings, "SUPABASE_URL", "https://proj.supabase.co")
    monkeypatch.setattr(ig.settings, "SUPABASE_KEY", "test-key")
    monkeypatch.setattr(ig.settings, "SUPABASE_BUCKET", "docmind")

    class _FakeBucket:
        def upload(self, path, file, file_options):
            assert path.startswith("kiln_ig_media/")
            assert file_options["content-type"] == "image/jpeg"

        def create_signed_url(self, path, expires_in):
            return {"signedURL": f"https://proj.supabase.co/storage/v1/object/sign/docmind/{path}?token=abc"}

    class _FakeStorage:
        def from_(self, _bucket):
            return _FakeBucket()

    class _FakeClient:
        storage = _FakeStorage()

    monkeypatch.setattr("supabase.create_client", lambda *_a, **_kw: _FakeClient())
    url = ig.upload_to_public_url(str(sample))
    assert url.startswith("https://proj.supabase.co/")
    assert url.split("?")[0].endswith(".jpg")
    health = ig.public_url_health()
    assert health["configured"] is True
    assert health["healthy"] is True
    assert health["mode"] == "supabase_signed"


def test_youtube_runtime_node_fallback(monkeypatch):
    from backend.services import youtube_runtime

    monkeypatch.setattr(youtube_runtime.shutil, "which", lambda cmd: "C:/node/node.exe" if cmd == "node" else None)
    status = youtube_runtime.get_youtube_runtime_status()
    assert status["js_runtime"] == "node"
    assert status["node_available"] is True
    assert youtube_runtime.ytdlp_js_options() == {"js_runtimes": {"node": {"path": "C:/node/node.exe"}}}


def test_process_clip_job_handles_error_without_logger_nameerror(isolated_creator_env, monkeypatch):
    from backend.api import creator as creator_api
    import backend.services.shorts as shorts_service

    _tmp, media_root, _col, _shorts = isolated_creator_env
    src = media_root / "inbox" / "clip_test.mp4"
    src.parent.mkdir(parents=True, exist_ok=True)
    src.write_bytes(b"video-bytes")
    creator_store.create_clip_job("job-err-1", "clip_test.mp4")

    def boom(*_args, **_kwargs):
        raise RuntimeError("simulated render failure")

    monkeypatch.setattr(shorts_service, "make_shorts", boom)
    creator_api._process_clip_job("job-err-1", str(src), "clip_test.mp4", "instagram_reel", 1, "blur")
    job = creator_store.clip_job("job-err-1")
    assert job is not None
    assert job["status"] == "failed"
    assert "simulated render failure" in job["error"]


def test_reel_subtitle_chunking_and_ass_generation(tmp_path):
    from backend.services.shorts import chunk_clip_subtitles, write_ass_subtitles

    segments = [
        {"start": 10.0, "end": 14.0, "text": "Here is why local AI models run faster on your laptop now"},
        {"start": 14.0, "end": 16.5, "text": "And save API calls every week"},
    ]
    cues = chunk_clip_subtitles(segments, clip_start=10.0, clip_end=16.5, words_per_cue=4)
    assert len(cues) >= 3
    assert cues[0]["start"] == 0.0
    ass_file = tmp_path / "captions.ass"
    count = write_ass_subtitles(cues, ass_file, caption_style="yellow_box", trim_start=1.0, trim_end=6.0, speed=1.1)
    assert count >= 2
    content = ass_file.read_text(encoding="utf-8")
    assert "PlayResX: 1080" in content
    assert "Dialogue: 0," in content


def test_reel_templates_and_clip_edit_endpoint(isolated_creator_env):
    import shutil
    import subprocess
    from backend.services.shorts import REEL_TEMPLATES

    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg not installed")

    _tmp, media_root, _col, shorts_root = isolated_creator_env
    raw_clip = shorts_root / "raw_demo.mp4"
    subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "testsrc=size=1280x720:rate=24:duration=4",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=4",
            "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(raw_clip),
        ],
        check=True,
    )
    meta = {
        "template": "viral_pop",
        "layout": "blur",
        "caption_style": "bold_pop",
        "speed": 1.0,
        "subtitles": [{"start": 0.2, "end": 2.0, "text": "Original spoken hook"}],
    }
    with creator_store.connect() as db:
        cur = db.execute(
            "INSERT INTO short_clips (path,raw_path,title,hook,caption,meta_json,platform,duration) VALUES (?,?,?,?,?,?,?,?)",
            (
                "shorts/raw_demo.mp4",
                "shorts/raw_demo.mp4",
                "Demo Hook",
                "Original hook",
                "Original caption",
                json.dumps(meta),
                "instagram_reel",
                4.0,
            ),
        )
        clip_id = cur.lastrowid

    client, headers = _client()
    tpl_resp = client.get("/api/creator/shorts/templates", headers=headers)
    assert tpl_resp.status_code == 200
    assert set(REEL_TEMPLATES).issubset(set(tpl_resp.json()["data"]["templates"].keys()))

    edit_resp = client.post(
        f"/api/creator/shorts/{clip_id}/edit",
        headers=headers,
        json={
            "title": "Groq's Transparent Reasoning: 100% Fast, Local",
            "trim_start": 0.5,
            "trim_end": 3.5,
            "template": "podcast_card",
            "layout": "blur",
            "caption_style": "clean_bar",
            "caption_position": "bottom",
            "title_position": "bottom",
            "page_handle": "@kilnstudio",
            "speed": 1.1,
            "color_boost": True,
            "title_overlay": True,
            "center_foreground": True,
            "subtitles": [{"start": 0.6, "end": 2.8, "text": "Edited Reel Caption"}],
            "social_caption": "Updated Instagram caption #reels",
        },
    )
    assert edit_resp.status_code == 200, edit_resp.text
    updated = edit_resp.json()["data"]["clip"]
    assert updated["title"] == "Groq's Transparent Reasoning: 100% Fast, Local"
    assert updated["caption"] == "Updated Instagram caption #reels"
    assert updated["meta"]["template"] == "podcast_card"
    assert updated["meta"]["caption_style"] in {"clean_bar", "background"}
    assert updated["meta"]["title_position"] == "bottom"
    assert updated["meta"]["caption_position"] == "bottom"
    assert updated["meta"]["page_handle"] == "@kilnstudio"
    assert (media_root / updated["path"]).is_file()


def test_two_step_analyze_and_selective_clip_render_with_fonts(isolated_creator_env, monkeypatch, tmp_path):
    import shutil
    import subprocess
    import backend.services.shorts as shorts_service

    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg not installed")

    _tmp, media_root, _col, _shorts_root = isolated_creator_env
    src_video = tmp_path / "source_long.mp4"
    subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "testsrc=size=640x360:rate=10:duration=25",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=25",
            "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(src_video),
        ],
        check=True,
    )

    monkeypatch.setattr(
        shorts_service,
        "_transcribe",
        lambda *_args, **_kwargs: [
            {"start": 0.0, "end": 5.0, "text": "Intro setup here for creators"},
            {"start": 5.0, "end": 10.0, "text": "Second key insight really matters"},
            {"start": 10.0, "end": 15.0, "text": "Third tip for faster reels"},
            {"start": 15.0, "end": 20.0, "text": "Fourth point about editing style"},
            {"start": 20.0, "end": 25.0, "text": "Final takeaway for strong hooks"},
        ],
    )
    monkeypatch.setattr(
        shorts_service,
        "_choose_clips",
        lambda _segments, _platform, count: [
            {"start": 0.0, "end": 16.0, "title": "Topic 1", "hook": "Hook 1", "score": 90},
            {"start": 5.0, "end": 21.0, "title": "Topic 2", "hook": "Hook 2", "score": 88},
            {"start": 0.0, "end": 20.0, "title": "Topic 3", "hook": "Hook 3", "score": 85},
            {"start": 5.0, "end": 25.0, "title": "Topic 4", "hook": "Hook 4", "score": 83},
            {"start": 10.0, "end": 25.0, "title": "Topic 5", "hook": "Hook 5", "score": 81},
        ][:count],
    )

    client, headers = _client()
    with src_video.open("rb") as fh:
        analyze_resp = client.post(
            "/api/creator/shorts/analyze?platform=instagram_reel&count=5",
            headers=headers,
            files={"file": ("source_long.mp4", fh, "video/mp4")},
        )
    assert analyze_resp.status_code == 200, analyze_resp.text
    analyze_job_id = analyze_resp.json()["data"]["job_id"]

    job_resp = client.get(f"/api/creator/shorts/jobs/{analyze_job_id}", headers=headers)
    assert job_resp.status_code == 200, job_resp.text
    job_data = job_resp.json()["data"]
    assert job_data["status"] == "analyzed"
    candidates = job_data["clips"]
    assert len(candidates) == 5
    assert [c["title"] for c in candidates] == ["Topic 1", "Topic 2", "Topic 3", "Topic 4", "Topic 5"]

    render_resp = client.post(
        "/api/creator/shorts/render",
        headers=headers,
        json={
            "job_id": analyze_job_id,
            "selected_indices": [1, 3],
            "custom_titles": {"1": "Custom AI Topic Two", "3": "Custom AI Topic Four"},
            "platform": "instagram_reel",
            "template": "viral_pop",
            "layout": "blur",
            "caption_style": "bold_pop",
            "caption_position": "bottom",
            "title_position": "top",
            "title_font": "impact",
            "title_size": 54,
            "page_handle": "@kilnstudio",
            "speed": 1.0,
            "color_boost": True,
            "center_foreground": True,
            "title_overlay": True,
        },
    )
    assert render_resp.status_code == 200, render_resp.text
    render_job_id = render_resp.json()["data"]["job_id"]

    rendered_resp = client.get(f"/api/creator/shorts/jobs/{render_job_id}", headers=headers)
    assert rendered_resp.status_code == 200, rendered_resp.text
    rendered_data = rendered_resp.json()["data"]
    assert rendered_data["status"] == "completed"
    clips = rendered_data["clips"]
    assert len(clips) == 2
    assert [c["title"] for c in clips] == ["Custom AI Topic Two", "Custom AI Topic Four"]
    for clip in clips:
        assert clip["meta"]["title_font"] == "impact"
        assert clip["meta"]["title_size"] == 54
        assert clip["meta"]["caption_position"] == "bottom"
        assert clip["meta"]["page_handle"] == "@kilnstudio"
        assert (media_root / clip["path"]).is_file()

    # Devanagari subtitles auto-convert to Hinglish (zero Devanagari in ASS output)
    from backend.services.hinglish import HAS_DEVANAGARI_RE
    hi_ass = tmp_path / "hi_captions.ass"
    shorts_service.write_ass_subtitles(
        [{"start": 0.0, "end": 1.5, "text": "नमस्ते दोस्तों कैसे हैं Python सीखते हैं"}],
        hi_ass,
    )
    hi_text = hi_ass.read_text(encoding="utf-8")
    assert "Dialogue: 0," in hi_text
    assert not HAS_DEVANAGARI_RE.search(hi_text)
    assert "PYTHON" in hi_text.upper()


def test_face_crop_and_ten_caption_styles_in_edit_endpoint(isolated_creator_env, tmp_path):
    import shutil
    import subprocess
    from backend.services.shorts import CAPTION_STYLE_CATALOG, _build_face_crop_filter, write_ass_subtitles

    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg not installed")

    expr = _build_face_crop_filter([(0.0, 120), (1.5, 420), (3.0, 260)], 1280, 720)
    assert "if(lt(t," in expr and "crop=w=" in expr

    for style_key in CAPTION_STYLE_CATALOG:
        if style_key == "none":
            continue
        ass_out = tmp_path / f"cap_{style_key}.ass"
        count = write_ass_subtitles(
            [{"start": 0.0, "end": 2.0, "text": "Today we are doing quick"}],
            ass_out,
            caption_style=style_key,
            caption_color="#7C3AED",
            caption_size=68,
        )
        assert count >= 1

    _tmp, media_root, _col, shorts_root = isolated_creator_env
    raw_clip = shorts_root / "face_demo.mp4"
    subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "testsrc=size=1280x720:rate=20:duration=3",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=3",
            "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(raw_clip),
        ],
        check=True,
    )
    with creator_store.connect() as db:
        cur = db.execute(
            "INSERT INTO short_clips (path,raw_path,title,hook,caption,meta_json,platform,duration) VALUES (?,?,?,?,?,?,?,?)",
            (
                "shorts/face_demo.mp4",
                "shorts/face_demo.mp4",
                "Face Track Demo",
                "Hook",
                "Cap",
                json.dumps({"subtitles": [{"start": 0.1, "end": 2.6, "text": "Today we are doing quick"}]}),
                "instagram_reel",
                3.0,
            ),
        )
        clip_id = cur.lastrowid

    client, headers = _client()
    tpl_resp = client.get("/api/creator/shorts/templates", headers=headers)
    assert tpl_resp.status_code == 200
    assert "karaoke" in tpl_resp.json()["data"]["caption_styles"]
    assert "vibrant" in tpl_resp.json()["data"]["filter_presets"]

    edit_resp = client.post(
        f"/api/creator/shorts/{clip_id}/edit",
        headers=headers,
        json={
            "layout": "face_crop",
            "caption_style": "box",
            "caption_y_pct": 68,
            "caption_color": "#7C3AED",
            "caption_size": 70,
            "filter_preset": "vibrant",
            "progress_bar": True,
            "normalize_audio": True,
            "fade_transitions": True,
            "subtitles": [{"start": 0.1, "end": 2.6, "text": "Boxed caption highlight test"}],
        },
    )
    assert edit_resp.status_code == 200, edit_resp.text
    meta = edit_resp.json()["data"]["clip"]["meta"]
    assert meta["layout"] == "face_crop"
    assert meta["caption_style"] == "box"
    assert meta["caption_y_pct"] == 68
    assert meta["caption_color"] == "#7C3AED"
    assert meta["filter_preset"] == "vibrant"
    assert meta["progress_bar"] is True
    assert meta["normalize_audio"] is True
    assert (media_root / edit_resp.json()["data"]["clip"]["path"]).is_file()


def test_prune_unused_clip_history_and_ten_topic_heuristic(isolated_creator_env, monkeypatch):
    from backend.services.shorts import _choose_clips, prune_unused_clip_history
    import backend.services.rag as rag_service

    _tmp, _media_root, _col, shorts_root = isolated_creator_env
    # Insert 6 clips: clip 1 is protected in collection, clip 2 is unprotected old, clips 3..6 are latest 4
    with creator_store.connect() as db:
        for idx in range(1, 7):
            mp4 = shorts_root / f"c{idx}.mp4"
            raw = shorts_root / f"c{idx}_raw.mp4"
            mp4.write_bytes(b"mp4")
            raw.write_bytes(b"raw")
            db.execute(
                "INSERT INTO short_clips (path,raw_path,title,hook,caption,meta_json,platform,duration) VALUES (?,?,?,?,?,?,?,?)",
                (f"shorts/c{idx}.mp4", f"shorts/c{idx}_raw.mp4", f"Clip {idx}", "H", "C", "{}", "instagram_reel", 20.0),
            )
        db.execute(
            "INSERT INTO creator_assets (id,kind,title,caption,files_json,metadata_json,created_at,expires_at) VALUES (?,?,?,?,?,?,?,?)",
            ("asset-keep-1", "clip", "Saved Clip 1", "Cap", json.dumps(["shorts/c1.mp4"]), "{}", "2026-01-01T00:00:00Z", "2099-01-01T00:00:00Z"),
        )

    removed = prune_unused_clip_history(keep_latest=4)
    assert removed == 1
    assert (shorts_root / "c1.mp4").is_file()  # Protected in collection
    assert not (shorts_root / "c2.mp4").exists()  # Pruned old unused
    assert not (shorts_root / "c2_raw.mp4").exists()
    remaining_titles = [r["title"] for r in creator_store.rows("SELECT title FROM short_clips ORDER BY id")]
    assert remaining_titles == ["Clip 1", "Clip 3", "Clip 4", "Clip 5", "Clip 6"]

    monkeypatch.setattr(rag_service, "call_llm", lambda *_a, **_kw: (_ for _ in ()).throw(RuntimeError("offline")))
    # Heuristic fallback finds up to 10 non-overlapping clips over a long transcript
    long_segments = [
        {"start": i * 22.0, "end": (i + 1) * 22.0, "text": f"Here is the real mistake number {i + 1} why teams fail and how to fix it fast."}
        for i in range(22)
    ]
    chosen = _choose_clips(long_segments, "instagram_reel", count=10)
    assert len(chosen) == 10


def test_hinglish_conversion_and_telegram_reels_automation(isolated_creator_env, monkeypatch, tmp_path):
    from backend.services import instagram as ig_service
    from backend.services import telegram_idea_bot as tg_bot
    from backend.services.hinglish import HAS_DEVANAGARI_RE, ensure_hinglish_segments, romanize_devanagari

    # 1. Hinglish transliteration removes all Devanagari while keeping English terms intact
    sample = "आज हम FastAPI और Python के बारे में बात करेंगे"
    rom = romanize_devanagari(sample)
    assert not HAS_DEVANAGARI_RE.search(rom)
    assert "FastAPI" in rom and "Python" in rom

    segs = ensure_hinglish_segments([{"start": 0.0, "end": 2.0, "text": "नमस्ते दोस्तों AI बहुत तेज़ है"}], allow_llm=False)
    assert not HAS_DEVANAGARI_RE.search(segs[0]["text"])
    assert "AI" in segs[0]["text"]

    # 2. Telegram bot link capture + picker callbacks + save to collection + IG publish
    _tmp, _media_root, _col, shorts_root = isolated_creator_env
    tg_bot._REEL_SESSIONS.clear()
    tg_bot._ACTIVE_SESSION_BY_CHAT.clear()
    sent_messages = []
    monkeypatch.setattr(settings, "TELEGRAM_CHAT_ID", "1001")
    monkeypatch.setattr(settings, "TELEGRAM_USER_ID", "1001")
    monkeypatch.setattr(tg_bot, "_telegram", lambda method, payload=None: sent_messages.append((method, payload)) or {"ok": True, "result": {"message_id": 77}})

    tg_bot._handle_update({
        "message": {"chat": {"id": 1001}, "from": {"id": 1001}, "text": "/handle @kilnbot"}
    })
    assert tg_bot._load_prefs()["page_handle"] == "@kilnbot"

    tg_bot._handle_update({
        "message": {"chat": {"id": 1001}, "from": {"id": 1001}, "text": "Check https://youtu.be/dQw4w9WgXcQ"}
    })
    reply = sent_messages[-1][1]
    btn_callbacks = [b["callback_data"] for row in reply["reply_markup"]["inline_keyboard"] for b in row]
    assert any(cb.startswith("reels_start:") for cb in btn_callbacks)

    # Seed an active picker session and verify toggle, style cycle & text selection
    sid = "sess123"
    tg_bot._REEL_SESSIONS[sid] = {
        "sid": sid,
        "chat_id": "1001",
        "analysis_file": str(tmp_path / "a.json"),
        "candidates": [
            {"index": 0, "start": 0, "end": 20, "duration": 20, "title": "Topic 1"},
            {"index": 1, "start": 20, "end": 40, "duration": 20, "title": "Topic 2"},
            {"index": 2, "start": 40, "end": 60, "duration": 20, "title": "Topic 3"},
        ],
        "selected": {0, 1},
        "custom_titles": {},
        "template": "viral_pop",
        "layout": "face_crop",
        "caption_style": "highlight",
        "caption_y_pct": 76,
        "page_handle": "@kilnbot",
        "msg_id": 77,
    }
    tg_bot._ACTIVE_SESSION_BY_CHAT["1001"] = sid
    tg_bot._handle_update({"callback_query": {"id": "cb1", "from": {"id": 1001}, "message": {"chat": {"id": 1001}}, "data": f"tg_tog:{sid}:2"}})
    assert tg_bot._REEL_SESSIONS[sid]["selected"] == {0, 1, 2}
    tg_bot._handle_update({"callback_query": {"id": "cb2", "from": {"id": 1001}, "message": {"chat": {"id": 1001}}, "data": f"tg_lay:{sid}"}})
    assert tg_bot._REEL_SESSIONS[sid]["layout"] == "blur"
    tg_bot._handle_update({"message": {"chat": {"id": 1001}, "from": {"id": 1001}, "text": "1, 3"}})
    assert tg_bot._REEL_SESSIONS[sid]["selected"] == {0, 2}

    # Test save to collection + IG publish helpers directly on a rendered clip
    mp4 = shorts_root / "tg_clip.mp4"
    mp4.write_bytes(b"fake_mp4")
    with creator_store.connect() as db:
        cur = db.execute(
            "INSERT INTO short_clips (path,raw_path,title,hook,caption,meta_json,platform,duration) VALUES (?,?,?,?,?,?,?,?)",
            ("shorts/tg_clip.mp4", "shorts/tg_clip.mp4", "TG Hook", "H", "Great reel caption #ai", "{}", "instagram_reel", 25.0),
        )
        cid = cur.lastrowid

    tg_bot._save_clip_from_telegram(cid, "1001")
    saved_assets = creator_library.list_assets()
    assert any(a["kind"] == "reel" and a["title"] == "TG Hook" for a in saved_assets)

    monkeypatch.setattr(ig_service, "validate_reel_file", lambda _p: {"ok": True})
    monkeypatch.setattr(ig_service, "upload_to_public_url", lambda _p: "https://cdn.example/reel.mp4")
    monkeypatch.setattr(ig_service, "post_reel", lambda _u, _c: ("ig_123", "https://instagram.com/reel/abc"))
    tg_bot._post_clip_from_telegram(cid, "1001")
    assert any("https://instagram.com/reel/abc" in str((p or {}).get("text", "")) for _m, p in sent_messages)

    # Verify _download_video_for_reels builds valid yt-dlp command without import errors
    dl_cmds = []
    dest_dl = tmp_path / "inbox" / "dl.mp4"
    dest_dl.parent.mkdir(parents=True, exist_ok=True)

    def _fake_run(cmd, **_kwargs):
        dl_cmds.append(cmd)
        dest_dl.write_bytes(b"0" * 2048)
        return type("Res", (), {"returncode": 0, "stdout": "", "stderr": ""})()

    monkeypatch.setattr(tg_bot.subprocess, "run", _fake_run)
    out_dl = tg_bot._download_video_for_reels("https://www.youtube.com/live/JOU7iEe7cx4", dest_dl)
    assert out_dl == dest_dl
    assert "--no-playlist" in dl_cmds[0]


def test_cloud_scheduling_delegation_no_double_publish_and_health(isolated_creator_env, monkeypatch):
    from backend.services import cloud_schedule

    _tmp, media_root, collection_root, _shorts_root = isolated_creator_env
    reel_file = collection_root / "cloud_reel.mp4"
    reel_file.write_bytes(b"mp4bytes")
    reel_asset = creator_library.create_asset(
        "reel",
        "Cloud Reel",
        "Cloud caption #ai",
        [reel_file.relative_to(media_root).as_posix()],
    )
    slide1 = collection_root / "s1.jpg"
    slide2 = collection_root / "s2.jpg"
    slide1.write_bytes(b"\xff\xd8\xff\xe0" + b"0" * 16)
    slide2.write_bytes(b"\xff\xd8\xff\xe0" + b"0" * 16)
    carousel_asset = creator_library.create_asset(
        "carousel",
        "Local Carousel",
        "Carousel caption",
        [slide1.relative_to(media_root).as_posix(), slide2.relative_to(media_root).as_posix()],
    )

    monkeypatch.setattr(settings, "CLOUD_SCHEDULING", True)
    monkeypatch.setattr(settings, "SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setattr(settings, "SUPABASE_SERVICE_KEY", "svc_test_key")

    cloud_calls = {"scheduled": [], "cancelled": [], "rescheduled": [], "status_state": "dry_run_ok"}
    monkeypatch.setattr(
        cloud_schedule,
        "schedule_reel",
        lambda path, cap, pub, title, perm, **kw: cloud_calls["scheduled"].append((title, perm, kw.get("dry_run"))) or 42,
    )
    monkeypatch.setattr(cloud_schedule, "cancel", lambda cid: cloud_calls["cancelled"].append(cid))
    monkeypatch.setattr(cloud_schedule, "reschedule", lambda cid, ts: cloud_calls["rescheduled"].append((cid, ts)))
    monkeypatch.setattr(
        cloud_schedule,
        "list_status",
        lambda limit=50: [{
            "id": 42,
            "state": cloud_calls["status_state"],
            "publish_at": (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat(),
            "remote_id": "mid_42",
            "permalink": "",
            "last_error": "",
        }],
    )
    tick_ts = {"val": datetime.now(timezone.utc).isoformat()}
    monkeypatch.setattr(cloud_schedule, "last_tick", lambda: tick_ts["val"])

    client, headers = _client()
    future = (datetime.now(timezone.utc) + timedelta(minutes=20)).isoformat()

    # 1. Permission gate rejects pending rights
    bad = client.post(
        f"/api/creator/collection/{reel_asset['id']}/schedule",
        headers=headers,
        json={"scheduled_at": future, "caption": "Cap", "permission_status": "pending"},
    )
    assert bad.status_code == 422

    # 2. Reel routes to cloud with executor='cloud' & cloud_row_id=42
    ok = client.post(
        f"/api/creator/collection/{reel_asset['id']}/schedule",
        headers=headers,
        json={"scheduled_at": future, "caption": "Cap", "permission_status": "own_content", "dry_run": True},
    )
    assert ok.status_code == 200, ok.text
    assert "Stored in cloud" in ok.json()["message"]
    sp = ok.json()["data"]["scheduled_post"]
    assert sp["executor"] == "cloud"
    assert sp["cloud_row_id"] == 42
    assert cloud_calls["scheduled"] == [("Cloud Reel", "own_content", True)]

    # 3. Carousel stays local
    car = client.post(
        f"/api/creator/collection/{carousel_asset['id']}/schedule",
        headers=headers,
        json={"scheduled_at": future, "caption": "Carousel cap", "permission_status": "own_content"},
    )
    assert car.status_code == 200
    assert car.json()["data"]["scheduled_post"]["executor"] == "local"

    # 4. Local autopost worker strictly skips cloud items even if due
    past = (datetime.now(timezone.utc) - timedelta(minutes=2)).isoformat()
    with creator_store.connect() as db:
        db.execute("UPDATE scheduled_posts SET scheduled_at=? WHERE id=?", (past, sp["id"]))
    assert creator_library.process_due_scheduled_post() is False

    # 5. Schedules endpoint syncs live cloud state, reschedule & cancel forward to cloud
    scheds = client.get("/api/creator/collection/schedules", headers=headers).json()["data"]["scheduled_posts"]
    cloud_row = next(r for r in scheds if r["id"] == sp["id"])
    assert cloud_row["status"] == "dry_run_ok"

    with creator_store.connect() as db:
        db.execute("UPDATE scheduled_posts SET status='scheduled' WHERE id=?", (sp["id"],))
    new_future = (datetime.now(timezone.utc) + timedelta(minutes=45)).isoformat()
    resched = client.post(f"/api/creator/collection/schedules/{sp['id']}/reschedule", headers=headers, json={"scheduled_at": new_future})
    assert resched.status_code == 200
    assert len(cloud_calls["rescheduled"]) == 1

    cancelled = client.post(f"/api/creator/collection/schedules/{sp['id']}/cancel", headers=headers)
    assert cancelled.status_code == 200
    assert cloud_calls["cancelled"] == [42]

    # 6. Cloud health endpoint green < 3 min, red >= 3 min
    h1 = client.get("/api/creator/cloud-health", headers=headers).json()["data"]
    assert h1["enabled"] is True and h1["healthy"] is True
    tick_ts["val"] = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
    h2 = client.get("/api/creator/cloud-health", headers=headers).json()["data"]
    assert h2["enabled"] is True and h2["healthy"] is False
    assert "not responding" in h2["message"]


def test_vault_pin_archive_tags_search_dupes_and_backups(isolated_creator_env):
    client, headers = _client()
    # Save identical content twice -> second warns duplicate; pin prevents cleanup
    r1 = client.post("/api/creator/collection/content", headers=headers, json={
        "topic": "Agentic Testing Guide", "caption": "Write strict unit tests.", "tags": ["testing", "ai"],
    })
    assert r1.status_code == 200
    a1 = r1.json()["data"]["asset"]
    assert a1["tags"] == ["ai", "testing"]

    r2 = client.post("/api/creator/collection/content", headers=headers, json={
        "topic": "Agentic Testing Guide", "caption": "Write strict unit tests.", "tags": ["ai"],
    })
    assert r2.status_code == 200
    assert "Similar item already in Vault" in r2.json()["message"]

    assert client.post(f"/api/creator/collection/{a1['id']}/pin", headers=headers, json={"value": True}).json()["data"]["asset"]["pinned"] is True
    assert client.post(f"/api/creator/collection/{a1['id']}/tags", headers=headers, json={"tags": ["python", "qa"]}).json()["data"]["asset"]["tags"] == ["python", "qa"]

    # Force expiry into past -> pinned a1 survives cleanup, unpinned a2 expires
    past = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
    with creator_store.connect() as db:
        db.execute("UPDATE creator_assets SET expires_at=?", (past,))
    cleaned = creator_library.cleanup_expired_assets()
    assert cleaned >= 1
    assert creator_library.get_asset(a1["id"]) is not None

    search = client.get("/api/creator/collection?q=Agentic&tag=python", headers=headers).json()["data"]
    assert len(search["assets"]) == 1
    assert "total_mb" in search["storage"]

    # SQLite backup endpoint creates backup snapshot
    bk = client.post("/api/creator/backups/run", headers=headers).json()["data"]
    assert bk["created"] is True and len(bk["backups"]) >= 1


def test_series_batch_calendar_fill_drag_and_health_usage(isolated_creator_env, monkeypatch):
    import backend.services.rag as rag_service

    monkeypatch.setattr(rag_service, "call_llm", lambda s, u, role="writer", **kw: json.dumps({
        "items": [{"day_offset": 1, "slot_time": "10:00", "kind": "reel", "title": "AI News 60s", "hook": "Stop scrolling", "caption": "Quick recap #ai #tech #reels"}]
    }))
    client, headers = _client()

    # Series CRUD
    sr = client.post("/api/creator/series", headers=headers, json={
        "name": "AI news in 60 seconds", "kind": "reel", "hashtags": ["ai", "news", "tech"], "cta_variant": "save",
    })
    assert sr.status_code == 200
    sid = sr.json()["data"]["series"]["id"]
    assert len(client.get("/api/creator/series", headers=headers).json()["data"]["series"]) == 1

    # Calendar fill-week & drag-and-drop move
    fw = client.post("/api/creator/calendar/fill-week", headers=headers)
    assert fw.status_code == 200 and fw.json()["data"]["added"] >= 1
    cal_id = fw.json()["data"]["items"][0]["id"]
    target_date = (datetime.now(timezone.utc).date() + timedelta(days=9)).isoformat()
    mv = client.patch(f"/api/creator/calendar/{cal_id}", headers=headers, json={"slot_date": target_date})
    assert mv.status_code == 200 and mv.json()["data"]["item"]["slot_date"] == target_date

    # Batch generate & approve
    bg = client.post("/api/creator/batch/generate", headers=headers, json={"days": 2, "push_telegram": False})
    assert bg.status_code == 200
    bid = bg.json()["data"]["batch"]["batch_id"]
    act = client.post(f"/api/creator/batch/{bid}/action", headers=headers, json={"idx": 0, "action": "approve"})
    assert act.status_code == 200 and act.json()["data"]["batch"]["items"][0]["decision"] == "approved"

    # Usage & System Health & Persistent Job Resume
    creator_store.record_llm_usage("groq", model="llama-3.1-8b-instant", role="researcher", phase="clip_select", duration_ms=120, remaining_requests="99", remaining_tokens="50000")
    creator_store.create_persistent_job("job_res_1", "voice_note_to_post", {"test": True})
    creator_store.update_persistent_job("job_res_1", status="timeout", step="transcribe", error="Timed out")
    usage = client.get("/api/creator/usage-metrics", headers=headers).json()["data"]
    assert usage["quotas"]["groq"]["remaining_requests"] == "99"
    resumed = client.post("/api/creator/jobs/job_res_1/resume", headers=headers).json()["data"]["job"]
    assert resumed["status"] == "queued"

    health = client.get("/api/creator/system-health", headers=headers)
    assert health.status_code == 200 and "ffmpeg" in health.json()["data"]

    assert client.delete(f"/api/creator/series/{sid}", headers=headers).status_code == 200


def test_captions_insights_raw_footage_safezone_and_telegram_extensions(isolated_creator_env, tmp_path, monkeypatch):
    import re
    import shutil
    import subprocess
    from backend.services import instagram, shorts, telegram_idea_bot
    from backend.config.settings import settings

    # Captions enforce 3-5 hashtags + CTA variants
    cap = instagram.generate_caption_with_hashtags("AI Agent Debugging", "Line 1 details.\nLine 2 architecture takeaway.", cta_variant="dm")
    tags = re.findall(r"#[A-Za-z0-9_]+", cap)
    assert 3 <= len(tags) <= 5
    assert "DM" in cap

    assert shorts._enforce_hashtag_limit("Text #a #b #c #d #e #f #g", 5).count("#") == 5
    assert "pacing" in shorts._explain_clip_score("Why this matters right now?", 0.0, 25.0)

    # Insights analysis produces learnings
    with creator_store.connect() as db:
        db.execute(
            "INSERT INTO published_posts (calendar_item_id,platform,remote_id,caption,insights_json) VALUES (99,'instagram','m1','Hook line one\nMore',?)",
            (json.dumps({"reach": 500, "views": 1200, "saved": 40, "total_interactions": 90}),),
        )
    client, headers = _client()
    lrn = client.get("/api/creator/instagram/learnings", headers=headers).json()["data"]["learnings"]
    assert lrn["totals"]["views"] == 1200 and lrn["totals"]["saved"] == 40

    # Default preset endpoint & safe-zone bottom Y check
    assert client.post("/api/creator/shorts/default-preset", headers=headers, json={"template": "podcast_card", "caption_y_pct": 67}).status_code == 200
    assert client.get("/api/creator/shorts/default-preset", headers=headers).json()["data"]["preset"]["caption_y_pct"] == 67

    # Scheduler require_confirm gate & precheck
    asset = creator_library.create_asset("carousel", "Confirm Gate Post", "Caption body", ["collection/a.jpg", "collection/b.jpg"])
    fut = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()
    sched = creator_library.schedule_asset(asset["id"], datetime.fromisoformat(fut), "Confirm cap", permission_status="own_content", require_confirm=True)
    with creator_store.connect() as db:
        db.execute("UPDATE scheduled_posts SET scheduled_at=? WHERE id=?", ((datetime.now(timezone.utc) - timedelta(seconds=10)).isoformat(), sched["id"]))
    assert creator_library.process_due_scheduled_post() is False
    conf = client.post(f"/api/creator/collection/schedules/{sched['id']}/confirm", headers=headers)
    assert conf.status_code == 200 and conf.json()["data"]["scheduled_post"]["confirmed_at"] != ""

    # Telegram /status, voice note to post & tg_ig Confirm prompt
    sent_msgs = []
    monkeypatch.setattr(settings, "TELEGRAM_BOT_TOKEN", "fake-bot")
    monkeypatch.setattr(settings, "TELEGRAM_CHAT_ID", "123")
    monkeypatch.setattr(settings, "TELEGRAM_USER_ID", "123")
    monkeypatch.setattr(telegram_idea_bot, "_telegram", lambda m, p=None: sent_msgs.append((m, p)) or {"ok": True, "result": {"file_path": "v.ogg"}})
    monkeypatch.setattr(telegram_idea_bot, "_download_telegram_file", lambda fid, dest: dest.write_bytes(b"ogg") or dest)
    import backend.services.transcription as tr_mod
    import backend.services.rag as rag_mod
    monkeypatch.setattr(tr_mod, "transcribe_file", lambda p, **kw: type("R", (), {"text": "Always keep captions above the Instagram bottom UI bar.", "segments": []})())
    monkeypatch.setattr(rag_mod, "call_llm", lambda s, u, **kw: json.dumps({"title": "Caption Safe Zone", "carousel_slides": ["Slide 1"], "reel_script": "Hook + Body", "caption": "Stay safe #reels #ig #design"}))

    telegram_idea_bot._handle_update({"message": {"chat": {"id": 123}, "from": {"id": 123}, "text": "/status"}})
    assert any("Kiln System Status" in str(p) for _, p in sent_msgs)

    telegram_idea_bot._process_voice_note("123", "file_abc", 12)
    assert any("Voice note converted & saved to Vault" in str(p) for _, p in sent_msgs)

    sent_msgs.clear()
    telegram_idea_bot._handle_update({"callback_query": {"id": "cb1", "message": {"chat": {"id": 123}}, "from": {"id": 123}, "data": "tg_ig:1"}})
    assert any("Confirm Instagram Reel publish" in str(p) and "tg_ig_confirm:1" in str(p) for _, p in sent_msgs)

    # Raw footage jump-cut smoke test with ffmpeg
    if shutil.which("ffmpeg"):
        _tmp, media_root, _col, _shorts = isolated_creator_env
        raw_src = media_root / "inbox" / "raw_talk.mp4"
        raw_src.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
             "-f", "lavfi", "-i", "testsrc=size=1280x720:rate=20:duration=4",
             "-f", "lavfi", "-i", "sine=frequency=440:duration=4",
             "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(raw_src)],
            check=True,
        )
        monkeypatch.setattr(shorts, "_transcribe", lambda p, progress_callback=None: [
            {"start": 0.2, "end": 1.4, "text": "Um hello first point here"},
            {"start": 2.4, "end": 3.7, "text": "And second point cleanly"},
        ])
        res = shorts.raw_footage_to_reel(raw_src, title="Raw Cut Demo")
        assert res["jump_cuts"] == 2 and (media_root / res["path"]).is_file()








