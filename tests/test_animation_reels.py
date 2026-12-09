"""Tests for multi-beat, voice-synced flat-vector and stick-figure animation Reels."""
from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.main import app
from backend.services import animation_reels, creator_store, shorts, voicefinder
from backend.utils.subprocess_utils import windows_no_window_kwargs


def _make_sample_mp3(path: Path, duration: float = 3.0) -> None:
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


def test_speech_envelope_and_multi_beat_storyboard(tmp_path, monkeypatch):
    monkeypatch.setattr(animation_reels, "call_llm", lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("offline")))
    mp3 = tmp_path / "voice.mp3"
    _make_sample_mp3(mp3, duration=3.0)
    env = animation_reels.compute_speech_envelope(mp3, 3.0, hz=20)
    assert len(env) == 60
    assert max(env) >= 70

    script = (
        "[friendly] Stop writing boring static scripts! "
        "Local AI models cut production cost to $0 right on your laptop. "
        "Here is how creators grow 3x faster on Instagram this week."
    )
    for style in ("flat_vector", "stick_figure"):
        beats = animation_reels.extract_animation_storyboard(
            script,
            title="3x Faster AI Reels",
            style=style,
            duration_s=12.0,
        )
        assert len(beats) == 3
        assert beats[0]["start_s"] == 0.0
        assert beats[-1]["end_s"] == 12.0
        # Ensure consecutive scenes actually vary background & hero movement
        assert len({b["scene_bg"] for b in beats}) >= 2
        assert any(abs(b["char_x_to"] - b["char_x_from"]) >= 0.05 for b in beats)

        html = (
            animation_reels.build_flat_vector_html(beats, 12.0, speech_envelope=env)
            if style == "flat_vector"
            else animation_reels.build_stick_figure_html(beats, 12.0, speech_envelope=env)
        )
        assert "window.DURATION" in html
        assert "window.seek" in html
        assert "speechAmp" in html
        assert "activeBeat" in html
        assert 'width="1080" height="1920"' in html


def test_faceless_reel_renders_flat_vector_and_stick_figure(tmp_path, monkeypatch):
    monkeypatch.setattr(creator_store.settings, "CREATOR_DB_PATH", str(tmp_path / "anim.db"))
    creator_store.init()
    monkeypatch.setattr(shorts, "MEDIA_ROOT", tmp_path / "media")
    monkeypatch.setattr(shorts, "SHORTS_ROOT", tmp_path / "media" / "shorts")
    monkeypatch.setattr(animation_reels, "call_llm", lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("offline")))
    # Use fast deterministic OpenCV fallback in unit tests
    monkeypatch.setattr(animation_reels, "_render_via_chrome_cdp", lambda *a, **kw: False)

    fake_mp3 = tmp_path / "vo_anim.mp3"
    _make_sample_mp3(fake_mp3, duration=3.0)

    def _fake_tts(text, **kwargs):
        return {
            "voice_id": voicefinder.BERNARD_VOICE_ID,
            "voice_name": "Bernard",
            "duration": 3.0,
            "path": "voiceovers/vo_anim.mp3",
            "abs_path": str(fake_mp3),
            "cache_path": str(fake_mp3),
            "cache_key": "anim_key",
            "cache_hit": False,
        }

    with patch("backend.services.voicefinder.synthesize_speech", side_effect=_fake_tts), \
         patch("backend.services.shorts._transcribe", return_value=[]):
        fv_clip = shorts.render_faceless_reel_from_script(
            "[friendly] Why do builders ship faster? Local tools remove wait time. Try this setup today.",
            title="Ship Faster",
            background_mode="flat_vector",
            page_handle="@kilnstudio",
        )
        sf_clip = shorts.render_faceless_reel_from_script(
            "Stop ignoring audio retention! Good captions double watch time. Save this framework now.",
            title="Double Retention",
            background_mode="stick_figure",
            page_handle="@kilnstudio",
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
                "script_text": "Stop wasting hours. Here is how daily habits compound fast.",
                "title": "Habits Compound",
                "background_mode": "flat_vector",
            },
        )
        assert res.status_code == 200
        assert res.json()["data"]["job_id"]
        assert mock_bg.call_args.args[1]["background_mode"] == "flat_vector"
