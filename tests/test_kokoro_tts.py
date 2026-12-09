"""Tests for Kokoro-ONNX local TTS catalog, stage-tag stripping, and automatic VoiceFinder fallback."""
from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import numpy as np

from backend.services import kokoro_tts, voicefinder


def test_kokoro_voice_resolution_and_tag_stripping():
    assert kokoro_tts.is_kokoro_voice("kokoro:bm_george") is True
    assert kokoro_tts.is_kokoro_voice("am_michael") is True
    assert kokoro_tts.is_kokoro_voice("bernard") is False

    pub_id, spk, disp = kokoro_tts.resolve_kokoro_voice("kokoro:af_heart")
    assert pub_id == "kokoro:af_heart"
    assert spk == "af_heart"
    assert "Kokoro Heart" in disp

    cleaned = kokoro_tts._strip_stage_directions("[friendly] Hello — creators [dramatic]!")
    assert "[friendly]" not in cleaned
    assert "[dramatic]" not in cleaned
    assert "—" not in cleaned


def test_voicefinder_auto_falls_back_to_kokoro_on_credit_error(tmp_path, monkeypatch):
    monkeypatch.setattr(voicefinder, "MEDIA_ROOT", tmp_path / "media")
    monkeypatch.setattr(voicefinder, "VOICEOVER_ROOT", tmp_path / "media" / "voiceovers")
    monkeypatch.setattr(voicefinder.settings, "VOICEFINDER_API_KEY", "vf_test_exhausted")
    monkeypatch.setattr(voicefinder.settings, "TTS_PROVIDER", "auto")
    monkeypatch.setattr(voicefinder, "_VOICEFINDER_COOLDOWN_UNTIL", 0.0)
    monkeypatch.setattr(voicefinder, "_VOICES_CACHE", None)

    class _QuotaResp:
        status_code = 402
        text = "Insufficient VoiceFinder credits"

        def json(self):
            return {"detail": self.text}

    class _FakeKokoroEngine:
        def create(self, text, voice="bm_george", speed=1.0, lang="en-gb"):
            assert "Hello" in text
            return np.zeros(12000, dtype=np.float32), 24000

    with patch("backend.services.voicefinder.requests.post", return_value=_QuotaResp()), \
         patch("backend.services.voicefinder.requests.get", return_value=_QuotaResp()), \
         patch("backend.services.kokoro_tts._get_engine", return_value=_FakeKokoroEngine()):
        voices = voicefinder.fetch_catalog(force_refresh=True)
        assert voices[0]["voice_id"] == "kokoro:bm_george"

        out = voicefinder.synthesize_speech("[friendly] Hello creators!", voice_id="bernard", use_cache=False)
        assert out["provider"] == "kokoro"
        assert out["fallback"] is True
        assert out["voice_id"] == "kokoro:bm_george"
        assert Path(out["abs_path"]).is_file()
