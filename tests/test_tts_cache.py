"""Unit tests for VoiceFinder TTS disk cache and LRU pruning."""
from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import patch

from backend.services import creator_store, tts_cache, voicefinder
from backend.utils.subprocess_utils import windows_no_window_kwargs


def _make_mp3(path: Path, freq: int = 440, duration: float = 1.0) -> bytes:
    subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-nostdin",
            "-f", "lavfi", "-i", f"sine=frequency={freq}:duration={duration}",
            "-c:a", "libmp3lame", str(path),
        ],
        check=True, capture_output=True, timeout=20, **windows_no_window_kwargs(),
    )
    return path.read_bytes()


def test_tts_cache_hit_miss_and_lru_prune(tmp_path, monkeypatch):
    monkeypatch.setattr(creator_store.settings, "CREATOR_DB_PATH", str(tmp_path / "cache.db"))
    creator_store.init()
    monkeypatch.setattr(tts_cache, "TTS_CACHE_ROOT", tmp_path / "tts_cache")
    monkeypatch.setattr(voicefinder, "MEDIA_ROOT", tmp_path / "media")
    monkeypatch.setattr(voicefinder, "VOICEOVER_ROOT", tmp_path / "media" / "voiceovers")
    monkeypatch.setattr(voicefinder.settings, "VOICEFINDER_API_KEY", "vf_test_key")

    mp3_bytes = _make_mp3(tmp_path / "sample.mp3")

    class _FakeResp:
        status_code = 200
        headers = {"content-type": "audio/mpeg"}
        content = mp3_bytes

    with patch("backend.services.voicefinder.requests.post", return_value=_FakeResp()) as mock_post:
        first = voicefinder.synthesize_speech("[friendly] Hello creators", voice_id="bernard", speed=1.0)
        second = voicefinder.synthesize_speech("[friendly] Hello creators", voice_id="bernard", speed=1.0)
        third = voicefinder.synthesize_speech("[dramatic] Hello creators", voice_id="bernard", speed=1.0)

    assert first["cache_hit"] is False
    assert second["cache_hit"] is True
    assert third["cache_hit"] is False
    # Second identical call reused cache so POST ran only twice (friendly + dramatic)
    assert mock_post.call_count == 2
    assert Path(second["abs_path"]).is_file()

    # Test LRU pruning with tight budget (max_mb=0 evicts everything, small limit evicts oldest)
    k1 = tts_cache.make_cache_key("one", "bernard")
    k2 = tts_cache.make_cache_key("two", "bernard")
    k3 = tts_cache.make_cache_key("three", "bernard")
    big_blob = b"A" * 600_000
    tts_cache.put_cached_audio(k1, "bernard", big_blob, max_mb=50)
    tts_cache.put_cached_audio(k2, "bernard", big_blob, max_mb=50)
    tts_cache.put_cached_audio(k3, "bernard", big_blob, max_mb=1)  # 1 MB cap forces oldest eviction

    assert tts_cache.get_cached_audio(k1) is None
    assert tts_cache.get_cached_audio(k3) is not None
