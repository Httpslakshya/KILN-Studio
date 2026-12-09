"""Tests for all 7 voice-synced 2D animation styles, natural IK, and transition SFX."""
from __future__ import annotations

import subprocess
import wave
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.main import app
from backend.services import animation_reels, animation_sfx, creator_store, shorts, voicefinder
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


def test_speech_envelope_sfx_and_all_7_animation_styles(tmp_path, monkeypatch):
    monkeypatch.setattr(animation_reels, "call_llm", lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("offline")))
    mp3 = tmp_path / "voice.mp3"
    _make_sample_mp3(mp3, duration=3.0)
    env = animation_reels.compute_speech_envelope(mp3, 3.0, hz=20)
    assert len(env) == 60
    assert max(env) >= 70

    script = (
        "[friendly] Stop losing viewers with boring hooks! "
        "Save $5,000+ using local AI workflows on your laptop. "
        "Here is how creators grow 3x faster every week."
    )
    all_styles = tuple(animation_reels.ANIMATION_STYLES.keys())
    assert len(all_styles) == 9

    for style in all_styles:
        if style in {"ember_brief_host", "ember_brief"}:
            from backend.services import ember_brief
            spec = ember_brief.build_ember_spec_from_script(script, title="Save $5,000+ With AI", host=(style == "ember_brief_host"), duration_s=9.0)
            beats = ember_brief.ember_spec_to_sfx_beats(spec)
            html = ember_brief.build_ember_html(spec, speech_envelope=env)
            assert "window.DURATION" in html
            assert "window.seek" in html
            assert "arm2" in html
            continue
        beats = animation_reels.extract_animation_storyboard(
            script,
            title="Save $5,000+ With AI",
            style=style,
            duration_s=9.0,
        )
        assert len(beats) == 3
        assert beats[0]["start_s"] == 0.0
        assert beats[-1]["end_s"] == 9.0
        assert len({b["scene_bg"] for b in beats}) >= 2

        html = animation_reels.build_animation_html(beats, 9.0, style=style, speech_envelope=env)
        assert "window.DURATION" in html
        assert "window.seek" in html
        assert "ikNatural" in html
        assert "speechAmp" in html
        assert 'width="1080" height="1920"' in html

    sfx_wav = tmp_path / "sfx.wav"
    animation_sfx.render_storyboard_sfx_wav(beats, 9.0, sfx_wav)
    assert sfx_wav.is_file()
    with wave.open(str(sfx_wav), "rb") as wf:
        assert wf.getframerate() == 44100
        assert wf.getnframes() > 44100 * 8


def test_faceless_reel_renders_new_styles_with_sfx_and_floor_captions(tmp_path, monkeypatch):
    monkeypatch.setattr(creator_store.settings, "CREATOR_DB_PATH", str(tmp_path / "anim7.db"))
    creator_store.init()
    monkeypatch.setattr(shorts, "MEDIA_ROOT", tmp_path / "media")
    monkeypatch.setattr(shorts, "SHORTS_ROOT", tmp_path / "media" / "shorts")
    monkeypatch.setattr(animation_reels, "call_llm", lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("offline")))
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
            "cache_key": "anim_key_7",
            "cache_hit": False,
        }

    with patch("backend.services.voicefinder.synthesize_speech", side_effect=_fake_tts), \
         patch("backend.services.shorts._transcribe", return_value=[]):
        for style in ("ember_brief_host", "ember_brief", "flat_vector", "corkboard_pin", "dark_bento_chibi", "paper_doodle", "cozy_dialogue", "brick_world"):
            clip = shorts.render_faceless_reel_from_script(
                "[friendly] Stop wasting time. Build real projects using $0 tools today.",
                title="Build Real Projects",
                background_mode=style,
                anim_sfx=True,
                page_handle="@lazycodex_media",
            )
            assert clip["meta"]["background_mode"] == style
            # Default 67 shifts cleanly to 81 (or 83 for Ember modes) on floor band
            expected_y = 83 if style in {"ember_brief_host", "ember_brief"} else 81
            assert clip["meta"]["caption_y_pct"] == expected_y
            out_mp4 = shorts.MEDIA_ROOT / clip["path"]
            assert out_mp4.is_file()
            assert shorts._has_audio_stream(out_mp4)


def test_faceless_reel_endpoint_accepts_all_7_animation_modes(tmp_path, monkeypatch):
    monkeypatch.setattr(creator_store.settings, "CREATOR_DB_PATH", str(tmp_path / "api_anim7.db"))
    creator_store.init()

    client = TestClient(app)
    headers = {"x-session-id": "guest@kiln.local"}

    with patch("backend.api.creator._run_faceless_reel_job") as mock_bg:
        for style in animation_reels.ANIMATION_STYLES:
            res = client.post(
                "/api/creator/shorts/faceless-reel",
                headers=headers,
                json={
                    "script_text": "Stop wasting hours. Daily habits compound fast.",
                    "title": "Habits Compound",
                    "background_mode": style,
                    "anim_sfx": True,
                },
            )
            assert res.status_code == 200
            assert res.json()["data"]["job_id"]
            assert mock_bg.call_args.args[1]["background_mode"] == style
            assert mock_bg.call_args.args[1]["anim_sfx"] is True
