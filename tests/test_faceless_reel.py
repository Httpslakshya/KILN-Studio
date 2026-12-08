"""Integration & endpoint tests for Phase 2 Faceless Reel and 1-Click Research Audio Reels."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.main import app
from backend.services import creator_library, creator_store, shorts, tts_cache, voicefinder
from backend.utils.subprocess_utils import windows_no_window_kwargs


def _make_sample_mp3(path: Path, duration: float = 1.6) -> bytes:
    subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-nostdin",
            "-f", "lavfi", "-i", f"sine=frequency=480:duration={duration}",
            "-c:a", "libmp3lame", str(path),
        ],
        check=True, capture_output=True, timeout=30, **windows_no_window_kwargs(),
    )
    return path.read_bytes()


def _make_sample_mp4(path: Path, duration: float = 1.0) -> None:
    subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-nostdin",
            "-f", "lavfi", "-i", f"color=c=#1E3A8A:s=360x640:d={duration}:r=30",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(path),
        ],
        check=True, capture_output=True, timeout=30, **windows_no_window_kwargs(),
    )


def _make_sample_png(path: Path) -> None:
    subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-nostdin",
            "-f", "lavfi", "-i", "color=c=#FF5B22:s=540x675:d=0.1", "-vframes", "1", str(path),
        ],
        check=True, capture_output=True, timeout=20, **windows_no_window_kwargs(),
    )


def _probe_stream(path: Path) -> dict:
    out = subprocess.run(
        [
            "ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_name,width,height,codec_type",
            "-of", "json", str(path),
        ],
        check=True, capture_output=True, text=True, timeout=20, **windows_no_window_kwargs(),
    ).stdout
    return json.loads(out)


def _setup_temp_env(tmp_path, monkeypatch):
    monkeypatch.setattr(creator_store.settings, "CREATOR_DB_PATH", str(tmp_path / "faceless.db"))
    creator_store.init()
    monkeypatch.setattr(tts_cache, "TTS_CACHE_ROOT", tmp_path / "tts_cache")
    monkeypatch.setattr(voicefinder, "MEDIA_ROOT", tmp_path / "media")
    monkeypatch.setattr(voicefinder, "VOICEOVER_ROOT", tmp_path / "media" / "voiceovers")
    monkeypatch.setattr(shorts, "MEDIA_ROOT", tmp_path / "media")
    monkeypatch.setattr(shorts, "SHORTS_ROOT", tmp_path / "media" / "shorts")
    monkeypatch.setattr(creator_library, "MEDIA_ROOT", tmp_path / "media")
    monkeypatch.setattr(creator_library, "COLLECTION_ROOT", tmp_path / "media" / "collection")
    monkeypatch.setattr(voicefinder.settings, "VOICEFINDER_API_KEY", "vf_test_dummy")


def test_faceless_validation_estimate_and_backgrounds(tmp_path, monkeypatch):
    _setup_temp_env(tmp_path, monkeypatch)
    client = TestClient(app)
    headers = {"x-session-id": "guest@kiln.local"}

    bg_res = client.get("/api/creator/shorts/backgrounds", headers=headers)
    assert bg_res.status_code == 200
    bgs = bg_res.json()["data"]["backgrounds"]
    assert len(bgs) >= 6

    est_res = client.get("/api/creator/shorts/faceless-estimate?text=One%20two%20three%20four%20five&speed=1.0", headers=headers)
    assert est_res.status_code == 200
    assert est_res.json()["data"]["words"] == 5

    empty_res = client.post("/api/creator/shorts/faceless-reel", headers=headers, json={"script_text": "   "})
    assert empty_res.status_code == 400

    too_long = "word " * 225
    long_res = client.post("/api/creator/shorts/faceless-reel", headers=headers, json={"script_text": too_long})
    assert long_res.status_code == 400

    bad_bg = client.post("/api/creator/shorts/faceless-reel", headers=headers, json={
        "script_text": "Quick AI tip for creators today.",
        "background_mode": "ambient_loop",
        "background_preset": "nonexistent_preset_xyz",
    })
    assert bad_bg.status_code == 400


def test_faceless_reel_all_background_modes_and_rerender_cache(tmp_path, monkeypatch):
    _setup_temp_env(tmp_path, monkeypatch)
    mp3_bytes = _make_sample_mp3(tmp_path / "vo.mp3", duration=1.6)

    class _FakeResp:
        status_code = 200
        headers = {"content-type": "audio/mpeg"}
        content = mp3_bytes

    broll_short = tmp_path / "broll_short.mp4"
    broll_long = tmp_path / "broll_long.mp4"
    _make_sample_mp4(broll_short, duration=0.8)
    _make_sample_mp4(broll_long, duration=3.0)
    slide1 = tmp_path / "slide1.png"
    slide2 = tmp_path / "slide2.png"
    _make_sample_png(slide1)
    _make_sample_png(slide2)

    client = TestClient(app)
    headers = {"x-session-id": "guest@kiln.local"}

    with patch("backend.services.voicefinder.requests.post", return_value=_FakeResp()) as mock_post, \
         patch("backend.services.shorts._transcribe", return_value=[{"start": 0.0, "end": 1.5, "text": "Stop scrolling right now"}]):
        # 1. ambient_gradient (first call -> calls VoiceFinder once)
        r1 = client.post("/api/creator/shorts/faceless-reel", headers=headers, json={
            "script_text": "[friendly] Stop scrolling right now.",
            "title": "Gradient Hook",
            "background_mode": "ambient_gradient",
            "caption_style": "pop_highlight",
        })
        assert r1.status_code == 200, r1.text
        j1 = client.get(f"/api/creator/shorts/jobs/{r1.json()['data']['job_id']}", headers=headers).json()["data"]
        assert j1["status"] == "completed", j1
        clip1 = j1["clips"][0]
        assert clip1["meta"]["source"] == "faceless"
        probe = _probe_stream(shorts.MEDIA_ROOT / clip1["path"])
        vstreams = [s for s in probe["streams"] if s["codec_type"] == "video"]
        astreams = [s for s in probe["streams"] if s["codec_type"] == "audio"]
        assert vstreams[0]["width"] == 1080 and vstreams[0]["height"] == 1920
        assert vstreams[0]["codec_name"] == "h264" and astreams[0]["codec_name"] == "aac"
        assert abs(float(probe["format"]["duration"]) - 2.1) <= 0.45

        # 2. Re-render exact same script with different style & ambient_loop -> MUST reuse TTS cache (call_count stays 1)
        r2 = client.post("/api/creator/shorts/faceless-reel", headers=headers, json={
            "script_text": "[friendly] Stop scrolling right now.",
            "title": "Loop Rerender",
            "background_mode": "ambient_loop",
            "background_preset": "navy_drift",
            "caption_style": "karaoke_fill",
        })
        assert r2.status_code == 200
        j2 = client.get(f"/api/creator/shorts/jobs/{r2.json()['data']['job_id']}", headers=headers).json()["data"]
        assert j2["status"] == "completed"
        assert j2["clips"][0]["cache_hit"] is True
        assert mock_post.call_count == 1

        # 3. Direct render checks for uploaded_broll (shorter & longer) and carousel_slides
        c_short = shorts.render_faceless_reel_from_script(
            "[friendly] Stop scrolling right now.", title="Short Broll",
            background_mode="uploaded_broll", background_file=broll_short, caption_style="clean_bottom",
        )
        assert (shorts.MEDIA_ROOT / c_short["path"]).is_file()

        c_long = shorts.render_faceless_reel_from_script(
            "[friendly] Stop scrolling right now.", title="Long Broll",
            background_mode="uploaded_broll", background_file=broll_long, caption_style="bold_center",
        )
        assert any("Trimmed uploaded B-roll" in w for w in c_long["warnings"])

        c_slides = shorts.render_faceless_reel_from_script(
            "[friendly] Stop scrolling right now.", title="Carousel BG",
            background_mode="carousel_slides", carousel_slide_paths=[slide1, slide2], caption_style="auto",
        )
        assert (shorts.MEDIA_ROOT / c_slides["path"]).is_file()
        assert mock_post.call_count == 1  # All 5 renders reused the single cached VoiceFinder MP3!


def test_from_research_pdf_and_factcheck_reel(tmp_path, monkeypatch):
    _setup_temp_env(tmp_path, monkeypatch)
    mp3_bytes = _make_sample_mp3(tmp_path / "vo_research.mp3", duration=1.5)

    class _FakeResp:
        status_code = 200
        headers = {"content-type": "audio/mpeg"}
        content = mp3_bytes

    client = TestClient(app)
    headers = {"x-session-id": "guest@kiln.local"}

    with patch("backend.services.viral_skills.call_llm", side_effect=RuntimeError("offline")), \
         patch("backend.services.voicefinder.requests.post", return_value=_FakeResp()), \
         patch("backend.services.shorts._transcribe", return_value=[{"start": 0.0, "end": 1.4, "text": "Verified report breakdown"}]):
        res = client.post("/api/creator/shorts/from-research", headers=headers, json={
            "source_type": "factcheck",
            "title": "Open-weight coding models",
            "summary_text": "Independent benchmarks show local 27B models matching frontier speed. Latency dropped 40 percent on single GPUs. Developers save cloud spend.",
            "claims": [{"claim": "Latency dropped 40 percent locally", "verdict": "VERIFIED"}],
            "background_mode": "ambient_gradient",
        })
        assert res.status_code == 200, res.text
        data = res.json()["data"]
        assert data["job_id"]
        assert len(data["script_text"].split()) >= 12
        job = client.get(f"/api/creator/shorts/jobs/{data['job_id']}", headers=headers).json()["data"]
        assert job["status"] == "completed", job
        assert (shorts.MEDIA_ROOT / job["clips"][0]["path"]).is_file()
