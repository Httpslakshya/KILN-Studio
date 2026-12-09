"""Regression tests for sandboxed skills (IG linters, motion QA) and decoupled animation styles."""
from __future__ import annotations

import wave

from fastapi.testclient import TestClient

from backend.main import app
from backend.services import animation_reels, animation_sfx
from backend.services.skills_sandbox.ig_linters import (
    audit_slop_text,
    humanize_strict,
    lint_ig_caption,
    lint_reel_beats,
    score_reel_hook,
)
from backend.services.skills_sandbox.motion_qa import check_storyboard_qa


def test_ig_hook_scorer_and_beat_pacing_linter():
    weak = score_reel_hook("Hey guys today we are going to talk about AI tools")
    assert weak["grade"] == "WEAK"
    assert weak["dealbreakers"]

    strong = score_reel_hook("I lost $18,000 because one client invoice missed this line.")
    assert strong["score"] >= 75
    assert strong["grade"] == "STRONG"

    script = (
        "I lost $18,000 because one clause was missing. "
        "Every contract had net-30 terms without a milestone fee lock. "
        "Add late fee escalation today so you never lose $18,000 again."
    )
    pacing = lint_reel_beats(script, target_seconds=15.0, wpm=165)
    assert len(pacing["beats"]) == 3
    assert pacing["beats"][0]["role"] == "HOOK"
    assert pacing["loops_to_open"] is True


def test_ig_caption_fold_and_slop_humanizer():
    cap = lint_ig_caption("#viral #ai Here is a full breakdown of how to save 10 hours a week with smart workflows. " + "x" * 90)
    assert cap["fold_limit"] == 125
    assert cap["truncated"] is True
    assert any("125" in i for i in cap["issues"])

    sloppy = "In today's fast-paced world —\u200b let's dive in — this is a game-changer!"
    audit = audit_slop_text(sloppy)
    assert audit["watermark_count"] == 1
    assert audit["em_dash_count"] == 2
    assert audit["human_score"] < 75

    cleaned = humanize_strict(sloppy)
    assert cleaned["watermark_count"] == 0
    assert "\u200b" not in cleaned["text"]
    assert "—" not in cleaned["text"]


def test_decoupled_character_styles_vox_prop_and_music_bed(tmp_path, monkeypatch):
    monkeypatch.setattr(animation_reels, "call_llm", lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("offline")))
    script = (
        "This verified research report shows creators grew 3x faster. "
        "Use a custom hoodie host inside any visual aesthetic. "
        "Launch your next Reel cleanly."
    )
    beats = animation_reels.extract_animation_storyboard(script, title="Verified Growth", style="cozy_dialogue", duration_s=9.0)
    assert any(b["prop_type"] == "vox_highlight" for b in beats)

    qa = check_storyboard_qa(beats, caption_y_pct=81)
    assert qa["passed"] is True

    # Verify cozy_dialogue is single articulated hero (not hardcoded 2-character clone)
    html = animation_reels.build_animation_html(
        beats,
        9.0,
        style="cozy_dialogue",
        character_preset="hoodie_creator",
        character_accent="#38bdf8",
    )
    assert '"character": "hoodie_creator"' in html
    assert '"accent": "#38bdf8"' in html
    assert "drawDialogueChar" not in html
    assert "drawArticulatedHero" in html

    wav = tmp_path / "sfx_plus_bed.wav"
    animation_sfx.render_storyboard_sfx_wav(beats, 9.0, wav, include_sfx=True, include_music_bed=True)
    with wave.open(str(wav), "rb") as wf:
        assert wf.getnframes() > 44100 * 8


def test_sandbox_skills_endpoints():
    client = TestClient(app)
    headers = {"x-session-id": "guest@kiln.local"}
    r_bg = client.get("/api/creator/shorts/backgrounds", headers=headers)
    assert r_bg.status_code == 200
    data_bg = r_bg.json()["data"]
    assert len(data_bg["animation_styles"]) == 9
    assert len(data_bg["character_presets"]) >= 6

    r_lint = client.post("/api/creator/skills/lint-reel", headers=headers, json={"script_text": "Stop losing viewers in 3 seconds. Show tension on frame zero."})
    assert r_lint.status_code == 200
    assert r_lint.json()["data"]["pacing"]["hook_score"]["score"] > 50

    r_cap = client.post("/api/creator/skills/lint-caption", headers=headers, json={"caption_text": "Save this checklist for later.\n\n#creator #aitools"})
    assert r_cap.status_code == 200
    assert r_cap.json()["data"]["caption"]["fold_limit"] == 125
