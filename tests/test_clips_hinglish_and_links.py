"""Tests for Hinglish captions, word-level ASS sync, hook start snapping, video link intake, and no-window subprocesses."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

from fastapi.testclient import TestClient

from backend.config.settings import settings
from backend.main import app
from backend.services import creator_store


def test_windows_no_window_kwargs_and_merge():
    from backend.utils.subprocess_utils import merge_no_window_kwargs, windows_no_window_kwargs

    kw = windows_no_window_kwargs()
    merged = merge_no_window_kwargs({"capture_output": True})
    if os.name == "nt":
        assert kw["creationflags"] == subprocess.CREATE_NO_WINDOW
        assert merged["creationflags"] == subprocess.CREATE_NO_WINDOW
        assert merged["startupinfo"].wShowWindow == subprocess.SW_HIDE
        # Explicit CREATE_NEW_CONSOLE is preserved
        explicit = merge_no_window_kwargs({"creationflags": subprocess.CREATE_NEW_CONSOLE})
        assert explicit["creationflags"] == subprocess.CREATE_NEW_CONSOLE
    else:
        assert kw == {}
        assert merged == {"capture_output": True}


def test_hinglish_natural_romanization_and_hallucination_filter():
    from backend.services.hinglish import HAS_DEVANAGARI_RE, polish_transcript_segments, romanize_devanagari
    from backend.services.transcription import _is_whisper_hallucination

    assert _is_whisper_hallucination("Dhevanagari script is asking me", -0.4) is True
    assert _is_whisper_hallucination("This method is used to practice standard English Latin letters", -1.9) is True
    assert _is_whisper_hallucination("Aaj hum AI jobs ke baare mein baat karenge.", -0.2) is False

    rom = romanize_devanagari("नहीं भाई पहले सिर्फ इंडिया में टाइम लगता था")
    assert not HAS_DEVANAGARI_RE.search(rom)
    assert "nahi" in rom.lower()
    assert "pehle" in rom.lower()
    assert "sirf" in rom.lower()
    assert "india" in rom.lower()
    assert "time" in rom.lower()

    segs = [
        {
            "start": 1.0,
            "end": 3.0,
            "text": "नहीं भाई पहले",
            "words": [
                {"word": "नहीं", "start": 1.0, "end": 1.5},
                {"word": "भाई", "start": 1.6, "end": 2.1},
                {"word": "पहले", "start": 2.2, "end": 2.9},
            ],
        }
    ]
    cleaned = polish_transcript_segments(segs, allow_llm=False)
    assert cleaned[0]["text"] == "nahi bhai pehle"
    assert [w["word"] for w in cleaned[0]["words"]] == ["nahi", "bhai", "pehle"]
    assert cleaned[0]["words"][0]["start"] == 1.0


def test_word_level_subtitles_and_hook_start_snapping(tmp_path):
    from backend.services.shorts import _snap, chunk_clip_subtitles, write_ass_subtitles

    segments = [
        {
            "start": 0.0,
            "end": 6.0,
            "text": "Toh basically, AI tools never replace strong fundamentals.",
            "words": [
                {"word": "Toh", "start": 0.2, "end": 0.4},
                {"word": "basically,", "start": 0.45, "end": 0.9},
                {"word": "AI", "start": 1.2, "end": 1.5},
                {"word": "tools", "start": 1.55, "end": 1.9},
                {"word": "never", "start": 1.95, "end": 2.3},
                {"word": "replace", "start": 2.35, "end": 2.8},
                {"word": "strong", "start": 2.85, "end": 3.3},
                {"word": "fundamentals.", "start": 3.35, "end": 4.2},
            ],
        },
        {
            "start": 6.0,
            "end": 22.0,
            "text": "Build real projects every week to stand out in interviews.",
            "words": [
                {"word": "Build", "start": 6.2, "end": 6.6},
                {"word": "real", "start": 6.65, "end": 7.0},
                {"word": "projects", "start": 7.05, "end": 7.6},
                {"word": "every", "start": 7.65, "end": 8.0},
                {"word": "week", "start": 8.05, "end": 8.4},
                {"word": "to", "start": 8.45, "end": 8.7},
                {"word": "stand", "start": 8.75, "end": 9.1},
                {"word": "out", "start": 9.15, "end": 9.5},
                {"word": "in", "start": 9.55, "end": 9.8},
                {"word": "interviews.", "start": 9.85, "end": 21.0},
            ],
        },
    ]

    clip = {
        "start": 0.0,
        "end": 21.5,
        "start_quote": "Toh basically AI tools",
        "end_quote": "stand out in interviews",
    }
    snapped = _snap(clip, segments, minimum=15, maximum=90)
    # Weak connector "Toh basically," should be trimmed so hook starts cleanly on "AI" (~1.1s)
    assert 1.0 <= snapped["start"] <= 1.25
    assert snapped["end"] >= 20.5

    cues = chunk_clip_subtitles(segments, snapped["start"], snapped["end"], words_per_cue=3)
    assert cues
    assert "words" in cues[0]
    ass_path = tmp_path / "word_sync.ass"
    written = write_ass_subtitles(cues, ass_path, caption_style="highlight")
    assert written > 0
    assert "Dialogue: 0," in ass_path.read_text(encoding="utf-8")


def test_shorts_analyze_accepts_video_url_and_blocks_private_urls(tmp_path, monkeypatch):
    import backend.services.shorts as shorts_service

    db_path = tmp_path / "kiln_creator_url_test.db"
    media_root = tmp_path / "kiln_media"
    (media_root / "inbox").mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "CREATOR_DB_PATH", str(db_path))
    monkeypatch.setattr(settings, "DATA_DIR", tmp_path)
    monkeypatch.setattr(shorts_service, "MEDIA_ROOT", media_root)
    monkeypatch.setattr(shorts_service, "SHORTS_ROOT", media_root / "shorts")
    creator_store.init()

    client = TestClient(app)
    headers = {"x-session-id": "guest@kiln.local"}

    # Missing both file and URL -> 422
    empty = client.post("/api/creator/shorts/analyze", headers=headers)
    assert empty.status_code == 422

    # Private/loopback URL -> 422
    ssrf = client.post(
        "/api/creator/shorts/analyze",
        headers=headers,
        data={"video_url": "http://127.0.0.1:8000/secret.mp4"},
    )
    assert ssrf.status_code == 422

    # Valid public URL -> queues job, downloads into inbox, runs analysis
    downloaded = {}

    def fake_download(url: str, dest_stem: Path, **_kwargs) -> Path:
        downloaded["url"] = url
        out = dest_stem.with_suffix(".mp4")
        out.write_bytes(b"fake-mp4")
        return out

    monkeypatch.setattr(shorts_service, "validate_public_video_url", lambda u: u.strip())
    monkeypatch.setattr(shorts_service, "download_video_url_to_inbox", fake_download)
    monkeypatch.setattr(
        shorts_service,
        "analyze_video_for_clips",
        lambda src, platform="instagram_reel", count=10, progress_callback=None: {
            "source_path": src,
            "platform": platform,
            "segments": [{"start": 0.0, "end": 20.0, "text": "Hinglish hook here"}],
            "candidates": [{
                "index": 0, "start": 0.0, "end": 20.0, "duration": 20.0,
                "title": "Hook Title", "hook": "Strong hook", "score": 92,
                "score_reason": "Clear hook", "excerpt": "Hinglish hook here",
                "subtitles": [{"start": 0.0, "end": 2.0, "text": "Hinglish hook here"}],
            }],
        },
    )

    resp = client.post(
        "/api/creator/shorts/analyze?platform=instagram_reel&count=5",
        headers=headers,
        data={"video_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"},
    )
    assert resp.status_code == 200, resp.text
    job_id = resp.json()["data"]["job_id"]
    assert downloaded["url"] == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    job = client.get(f"/api/creator/shorts/jobs/{job_id}", headers=headers).json()["data"]
    assert job["status"] == "analyzed"
    assert job["clips"][0]["title"] == "Hook Title"
