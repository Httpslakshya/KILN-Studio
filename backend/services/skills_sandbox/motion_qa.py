"""Anti-slideshow and subtitle safe-zone storyboard QA gate.

Inspired by MIT-licensed QA checks in alchaincyf/huashu-art-motion (qa.py / film_gate.py / subzone_gate.py).
"""
from __future__ import annotations

from typing import Any


def check_storyboard_qa(
    beats: list[dict[str, Any]],
    *,
    caption_y_pct: int = 81,
) -> dict[str, Any]:
    """Verify multi-beat animated storyboards have visual variety, motion, and safe caption zones."""
    if not beats:
        return {"passed": False, "warnings": ["Empty storyboard (0 beats)."], "metrics": {}}

    scenes = [b.get("scene_bg") for b in beats]
    props = [b.get("prop_type") for b in beats]
    actions = [b.get("action") for b in beats]

    consecutive_same_scene = sum(1 for i in range(1, len(scenes)) if scenes[i] == scenes[i - 1])
    consecutive_same_prop = sum(1 for i in range(1, len(props)) if props[i] == props[i - 1])
    moving_beats = sum(
        1
        for b in beats
        if abs(float(b.get("char_x_to", 0.3)) - float(b.get("char_x_from", 0.27))) >= 0.02
        or b.get("action") in {"walk_in", "point_prop", "celebrate_aha", "shock_wince", "think_scratch"}
    )

    warnings: list[str] = []
    if len(beats) >= 2 and consecutive_same_scene == len(beats) - 1:
        warnings.append("Static backdrop across all beats; varying scene_bg improves watch-time retention.")
    if len(beats) >= 2 and consecutive_same_prop == len(beats) - 1:
        warnings.append("Static prop across all beats; prop variety avoids slideshow feel.")
    if caption_y_pct < 76:
        warnings.append(f"caption_y_pct={caption_y_pct}% overlaps animated hero torso/props; recommend >=78% floor zone.")

    motion_ratio = round(moving_beats / max(1, len(beats)), 2)
    passed = motion_ratio >= 0.75 and (len(beats) < 2 or len(set(props)) > 1 or len(set(scenes)) > 1)
    return {
        "passed": passed,
        "warnings": warnings,
        "metrics": {
            "beat_count": len(beats),
            "unique_scenes": len(set(scenes)),
            "unique_props": len(set(props)),
            "unique_actions": len(set(actions)),
            "motion_ratio": motion_ratio,
        },
    }
