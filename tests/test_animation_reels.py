"""Tests for flat-vector and stick-figure animation skills inside Faceless 9:16 Reels."""
from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.main import app
from backend.services import animation_reels, creator_store, shorts, voicefinder
from backend.utils.subprocess_utils import windows_no_window_kwargs


def _make_sample_mp3(path: Path, duration: float = 2.0) -> None:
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


def test_animation_scene_html_contract(monkeypatch):
    monkeypatch.setattr(animation_reels, "call_llm", lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("offline")))
    for style in ("flat_vector", "stick_figure"):
        spec = animation_reels.extract_animation_scene_spec(
            "[friendly] Why does focus drop at 3 pm? Your circadian rhythm dips in the afternoon.",
            title="Why do you crash at 3 pm?",
            style=style,
        )
        assert spec["line1"]
        assert spec["answer_pill"]
        html = (
            animation_reels.build_flat_vector_html(spec, 6.0)
            if style == "flat_vector"
            else animation_reels.build_stick_figure_html(spec, 6.0)
        )
        assert "window.DURATION" in html
        assert "window.seek" in html
        assert 'width="1080" height="1920"' in html
        assert "Why do you" in html


def test_faceless_reel_renders_flat_vector_and_stick_figure(tmp_path, monkeypatch):
    monkeypatch.setattr(creator_store.settings, "CREATOR_DB_PATH", str(tmp_path / "anim.db"))
    creator_store.init()
    monkeypatch.setattr(shorts, "MEDIA_ROOT", tmp_path / "media")
    monkeypatch.setattr(shorts, "SHORTS_ROOT", tmp_path / "media" / "shorts")
    monkeypatch.setattr(animation_reels, "call_llm", lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("offline")))
    # Use fast deterministic OpenCV fallback in unit tests
    monkeypatch.setattr(animation_reels, "_render_via_chrome_cdp", lambda *a, **kw: False)

    fake_mp3 = tmp_path / "vo_anim.mp3"
    _make_sample_mp3(fake_mp3, duration=2.0)

    def _fake_tts(text, **kwargs):
        return {
            "voice_id": voicefinder.BERNARD_VOICE_ID,
            "voice_name": "Bernard",
            "duration": 2.0,
            "path": "voiceovers/vo_anim.mp3",
            "abs_path": str(fake_mp3),
            "cache_path": str(fake_mp3),
            "cache_key": "anim_key",
            "cache_hit": False,
        }

    with patch("backend.services.voicefinder.synthesize_speech", side_effect=_fake_tts), \
         patch("backend.services.shorts._transcribe", return_value=[]):
        fv_clip = shorts.render_faceless_reel_from_script(
            "[friendly] Why do builders ship faster with tight feedback loops?",
            title="Ship Faster",
            background_mode="flat_vector",
        )
        sf_clip = shorts.render_faceless_reel_from_script(
            "Why do your ears pop on a climbing airplane?",
            title="Why Ears Pop",
            background_mode="stick_figure",
        )

    assert fv_clip["meta"]["background_mode"] == "flat_vector"
    assert sf_clip["meta"]["background_mode"] == "stick_figure"
    assert (shorts.MEDIA_ROOT / fv_clip["path"]).is_file()
    assert (shorts.MEDIA_ROOT / sf_clip["path"]).is_file()


def test_faceless_reel_endpoint_accepts_animation_modes(tmp_path, monkeypatch):
    monkeypatch.setattr(creator_store.settings, "CREATOR_DB_PATH", str(tmp_path / "api_anim.db"))
    creator_store.init()

    client = TestClient(app)
    headers = {"x-session-id": "guest@kiln.local"}

    with patch("backend.api.creator._run_faceless_reel_job") as mock_bg:
        res = client.post(
            "/api/creator/shorts/faceless-reel",
            headers=headers,
            json={
                "script_text": "Here is why daily habits compound fast.",
                "title": "Habits Compound",
                "background_mode": "flat_vector",
            },
        )
        assert res.status_code == 200
        assert res.json()["data"]["job_id"]
        assert mock_bg.call_args.args[1]["background_mode"] == "flat_vector"

        bad = client.post(
            "/api/creator/shorts/faceless-reel",
            headers=headers,
            json={
                "script_text": "Hello",
                "background_mode": "unknown_mode_xyz",
            },
        )
        assert bad.status_code == 400
