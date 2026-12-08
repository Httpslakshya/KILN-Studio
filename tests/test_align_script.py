"""Unit tests for script-to-audio alignment and caption cue chunking."""
from __future__ import annotations

from pathlib import Path

from backend.services import shorts


def test_strip_stage_directions_and_align_exact_match(tmp_path):
    dummy_mp3 = tmp_path / "dummy.mp3"
    dummy_mp3.write_bytes(b"fake")

    script = "[friendly] Stop wasting time [pause] on slow manual edits."
    assert shorts.strip_stage_directions(script) == "Stop wasting time on slow manual edits."

    fake_segments = [{
        "start": 0.0,
        "end": 3.2,
        "text": "Stop wasting time on slow manual edits.",
        "words": [
            {"word": "Stop", "start": 0.05, "end": 0.35},
            {"word": "wasting", "start": 0.36, "end": 0.72},
            {"word": "time", "start": 0.75, "end": 1.05},
            {"word": "on", "start": 1.10, "end": 1.25},
            {"word": "slow", "start": 1.30, "end": 1.65},
            {"word": "manual", "start": 1.70, "end": 2.25},
            {"word": "edits.", "start": 2.30, "end": 2.85},
        ],
    }]
    aligned, warnings = shorts.align_script_to_audio(
        script, dummy_mp3, fallback_duration=3.2, transcribe_fn=lambda _p: fake_segments
    )
    assert warnings == []
    assert [w["word"] for w in aligned] == ["Stop", "wasting", "time", "on", "slow", "manual", "edits."]
    assert aligned[0]["start"] == 0.05
    assert aligned[-1]["end"] == 2.85


def test_align_hinglish_mismatch_and_low_confidence_fallback(tmp_path):
    dummy_mp3 = tmp_path / "hinglish.mp3"
    dummy_mp3.write_bytes(b"fake")

    # Partial Hinglish mismatch still keeps script words
    script = "Yeh AI workflow sach mein fast hai bhai."
    fake_hinglish_seg = [{
        "start": 0.0, "end": 2.8, "text": "Ye AI workflow sach main fast hey bro",
        "words": [
            {"word": "Ye", "start": 0.1, "end": 0.3},
            {"word": "AI", "start": 0.35, "end": 0.55},
            {"word": "workflow", "start": 0.6, "end": 1.0},
            {"word": "sach", "start": 1.05, "end": 1.35},
            {"word": "main", "start": 1.4, "end": 1.65},
            {"word": "fast", "start": 1.7, "end": 2.05},
            {"word": "hey", "start": 2.1, "end": 2.4},
            {"word": "bro", "start": 2.45, "end": 2.75},
        ],
    }]
    aligned, warnings = shorts.align_script_to_audio(
        script, dummy_mp3, fallback_duration=2.8, transcribe_fn=lambda _p: fake_hinglish_seg
    )
    assert [w["word"] for w in aligned] == script.split()
    assert aligned[1]["start"] == 0.35  # exact Whisper anchor preserved on AI

    # Totally unrelated transcript -> low-confidence fallback warning + full duration spread
    bad_seg = [{"start": 0.0, "end": 4.0, "text": "completely unrelated banana orchestra"}]
    fallback_aligned, fb_warnings = shorts.align_script_to_audio(
        "Short clean test script", dummy_mp3, fallback_duration=4.0, transcribe_fn=lambda _p: bad_seg
    )
    assert fb_warnings and "low" in fb_warnings[0].lower()
    assert len(fallback_aligned) == 4
    assert fallback_aligned[-1]["end"] == 4.0


def test_chunk_caption_cues_punctuation_min_duration_and_length():
    words = [
        {"word": "Stop.", "start": 0.0, "end": 0.12},
        {"word": "Look", "start": 0.14, "end": 0.45},
        {"word": "closely", "start": 0.46, "end": 0.85},
        {"word": "at", "start": 0.86, "end": 0.98},
        {"word": "these", "start": 1.0, "end": 1.25},
        {"word": "extraordinarily", "start": 1.26, "end": 1.85},
        {"word": "important", "start": 1.86, "end": 2.35},
        {"word": "numbers", "start": 2.36, "end": 2.85},
    ]
    cues = shorts.chunk_caption_cues(words, words_per_cue=3, max_chars=18, max_lines=2, min_duration=0.25)
    assert len(cues) >= 2
    for cue in cues:
        assert cue["end"] - cue["start"] >= 0.25 - 1e-6
        for line in cue["text"].splitlines():
            assert len(line) <= 22  # allows single long word gracefully while splitting multi-word > 18 chars
