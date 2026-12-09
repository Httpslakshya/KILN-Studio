"""Script-driven, voice-synced 2D Cartoon animation engine across 7 visual themes & custom character rigs."""
from __future__ import annotations

import base64
import http.server
import json
import math
import re
import shutil
import socketserver
import struct
import subprocess
import tempfile
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from backend.services.rag import call_llm
from backend.utils.logging_config import logger
from backend.utils.subprocess_utils import windows_no_window_kwargs


ANIMATION_STYLES: dict[str, dict[str, str]] = {
    "ember_brief_host": {
        "id": "ember_brief_host",
        "name": "Kiln Original (Ember Host)",
        "description": "Ember hoodie host reacting to kinetic stat rings, bars, step cards & verified proof",
    },
    "ember_brief": {
        "id": "ember_brief",
        "name": "Ember Data Brief (No Host)",
        "description": "Full-screen kinetic typography, stat rings, animated bars & verified source cards",
    },
    "flat_vector": {
        "id": "flat_vector",
        "name": "Flat Vector Studio",
        "description": "Clean architectural rooms, crisp shadows & multi-scene dynamic storytelling",
    },
    "stick_figure": {
        "id": "stick_figure",
        "name": "Stick Ink Cartoon",
        "description": "Bold ink cartoon stages, dynamic props & snappy comic callout bubbles",
    },
    "corkboard_pin": {
        "id": "corkboard_pin",
        "name": "Corkboard Investigation",
        "description": "Textured corkboard aesthetic, red-yarn proof cards & magnifier highlights",
    },
    "dark_bento_chibi": {
        "id": "dark_bento_chibi",
        "name": "Obsidian Bento Glow",
        "description": "Moody obsidian backdrop, floating embers & frosted glowing bento prop cards",
    },
    "paper_doodle": {
        "id": "paper_doodle",
        "name": "Editorial Paper Sketch",
        "description": "Stippled cream paper look, inked outline shaders & coral editorial callouts",
    },
    "cozy_dialogue": {
        "id": "cozy_dialogue",
        "name": "Warm Storybook Studio",
        "description": "Golden-hour sunlit rooms & ink-outlined storybook vector shading",
    },
    "brick_world": {
        "id": "brick_world",
        "name": "Modular Brick Studio",
        "description": "Studded diorama baseplates, brick sets & beveled block display boards",
    },
}

CHARACTER_PRESETS: dict[str, dict[str, str]] = {
    "auto": {
        "id": "auto",
        "name": "Auto (Match Theme)",
        "description": "Pairs each visual theme with its signature hero silhouette",
    },
    "hoodie_creator": {
        "id": "hoodie_creator",
        "name": "Creator Hoodie",
        "description": "Layered streetwear hoodie creator with headphones & custom accent color",
    },
    "blazer_host": {
        "id": "blazer_host",
        "name": "Presenter Shirt & Tie",
        "description": "Crisp collar shirt & tie explainer host",
    },
    "beanie_artist": {
        "id": "beanie_artist",
        "name": "Beanie & Glasses",
        "description": "Full-body knitted beanie & glasses creator in casual overshirt",
    },
    "chibi_star": {
        "id": "chibi_star",
        "name": "Stylized Chibi",
        "description": "Expressive compact chibi proportions with animated limbs & glow rim support",
    },
    "brick_fig": {
        "id": "brick_fig",
        "name": "Toy Brick Hero",
        "description": "Articulated modular minifigure rig with hinged legs & C-clamp hands",
    },
    "stick_hero": {
        "id": "stick_hero",
        "name": "Bold Stick Character",
        "description": "Clean high-contrast animated stick hero",
    },
}

_STYLE_DEFAULT_CHARACTER: dict[str, str] = {
    "flat_vector": "blazer_host",
    "stick_figure": "stick_hero",
    "corkboard_pin": "beanie_artist",
    "dark_bento_chibi": "chibi_star",
    "paper_doodle": "hoodie_creator",
    "cozy_dialogue": "hoodie_creator",
    "brick_world": "brick_fig",
}

STYLE_SCENE_MAP: dict[str, tuple[str, ...]] = {
    "ember_brief_host": ("ember_hook", "ember_stat", "ember_bars", "ember_steps", "ember_sources", "ember_cta"),
    "ember_brief": ("ember_hook", "ember_stat", "ember_bars", "ember_steps", "ember_sources", "ember_cta"),
    "flat_vector": ("office_room", "tech_lab", "city_street", "home_lounge", "stage_spotlight"),
    "stick_figure": ("sky_road", "office_board", "space_night", "split_compare", "lab_bench"),
    "corkboard_pin": ("cork_evidence", "cork_blueprint", "cork_timeline"),
    "dark_bento_chibi": ("dark_ember", "dark_slate", "dark_violet"),
    "paper_doodle": ("cream_editorial", "cream_grid", "cream_warm"),
    "cozy_dialogue": ("amber_lounge", "warm_studio", "evening_lamp"),
    "brick_world": ("brick_office", "brick_lab", "brick_plaza"),
}

PROP_TYPES = (
    "growth_chart",
    "bar_compare",
    "clock_timer",
    "laptop_code",
    "brain_bulb",
    "rocket_launch",
    "phone_alert",
    "money_coins",
    "checklist",
    "split_vs",
    "vox_highlight",
)
ACTIONS = ("walk_in", "point_prop", "present", "think_scratch", "shock_wince", "celebrate_aha", "type_desk")

_STAGE_TAG_RE = re.compile(r"\[[a-zA-Z0-9 _-]{2,28}\]")


def resolve_character_preset(character_preset: str | None, style: str) -> str:
    """Resolve user character preset or 'auto' to a concrete articulated hero ID."""
    cand = str(character_preset or "auto").strip().lower()
    if cand in CHARACTER_PRESETS and cand != "auto":
        return cand
    return _STYLE_DEFAULT_CHARACTER.get(style, "hoodie_creator")


def _clean_accent(accent: str | None, fallback: str = "#ff5b22") -> str:
    val = str(accent or "").strip()
    return val if re.fullmatch(r"#[0-9a-fA-F]{6}", val) else fallback


def _clean_spoken(text: str) -> str:
    cleaned = _STAGE_TAG_RE.sub(" ", text or "")
    return re.sub(r"\s+", " ", cleaned).strip()


def compute_speech_envelope(
    audio_path: Path | None,
    duration_s: float,
    *,
    hz: int = 20,
) -> list[int]:
    """Compute normalized 0..100 RMS loudness envelope at `hz` samples/sec via FFmpeg PCM."""
    n_bins = max(2, int(math.ceil(max(1.0, float(duration_s)) * hz)))
    if audio_path is None or not Path(audio_path).is_file():
        return [60 if (i % 5) < 4 else 12 for i in range(n_bins)]

    sample_rate = 4000
    samples_per_bin = max(1, sample_rate // hz)
    try:
        proc = subprocess.run(
            [
                "ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error",
                "-i", str(Path(audio_path).resolve()),
                "-ac", "1", "-ar", str(sample_rate), "-f", "s16le", "-",
            ],
            capture_output=True,
            timeout=30,
            **windows_no_window_kwargs(),
        )
        pcm = proc.stdout
        if proc.returncode != 0 or len(pcm) < 4:
            return [55 if (i % 5) < 4 else 10 for i in range(n_bins)]

        total_samples = len(pcm) // 2
        ints = struct.unpack(f"<{total_samples}h", pcm[: total_samples * 2])
        raw_rms: list[float] = []
        for idx in range(n_bins):
            s0 = idx * samples_per_bin
            if s0 >= total_samples:
                raw_rms.append(0.0)
                continue
            chunk = ints[s0 : min(total_samples, s0 + samples_per_bin)]
            rms = math.sqrt(sum(v * v for v in chunk) / max(1, len(chunk)))
            raw_rms.append(rms)

        peak = max(raw_rms) if raw_rms else 1.0
        if peak < 100.0:
            peak = 100.0
        return [min(100, int(round(((val / peak) ** 0.7) * 100))) if (val / peak) > 0.04 else 0 for val in raw_rms]
    except Exception as exc:
        logger.debug("Speech envelope probe fallback (%s)", type(exc).__name__)
        return [55 if (i % 5) < 4 else 10 for i in range(n_bins)]


def _split_script_into_timed_clauses(
    script_text: str,
    aligned_words: list[dict[str, Any]] | None,
    duration_s: float,
) -> list[dict[str, Any]]:
    """Split spoken script into 3..8 narrative beats aligned to Whisper word timestamps."""
    spoken = _clean_spoken(script_text)
    raw_parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+|\n+", spoken) if p.strip()]
    clauses: list[str] = []
    for part in raw_parts:
        words = part.split()
        if len(words) > 16:
            subs = [s.strip() for s in re.split(r"(?<=[,;:])\s+", part) if s.strip()]
            clauses.extend(subs if len(subs) > 1 else [part])
        else:
            clauses.append(part)

    merged: list[str] = []
    for cl in clauses:
        if merged and len(cl.split()) < 4:
            merged[-1] = f"{merged[-1]} {cl}".strip()
        elif merged and len(merged[-1].split()) < 4:
            merged[-1] = f"{merged[-1]} {cl}".strip()
        else:
            merged.append(cl)

    if not merged:
        merged = [spoken or "How this works step by step"]

    while len(merged) > 8:
        idx_min = min(range(len(merged) - 1), key=lambda i: len(merged[i]) + len(merged[i + 1]))
        merged[idx_min] = f"{merged[idx_min]} {merged[idx_min + 1]}".strip()
        merged.pop(idx_min + 1)

    total_words = sum(max(1, len(m.split())) for m in merged)
    words_list = list(aligned_words or [])
    dur = max(2.0, float(duration_s))

    beats: list[dict[str, Any]] = []
    word_cursor = 0
    time_cursor = 0.0
    for idx, text in enumerate(merged):
        n_w = max(1, len(text.split()))
        if words_list and len(words_list) >= total_words * 0.6:
            end_w = len(words_list) - 1 if idx == len(merged) - 1 else min(
                len(words_list) - 1,
                int(round((word_cursor + n_w) * len(words_list) / max(1, total_words))) - 1,
            )
            start_s = 0.0 if idx == 0 else time_cursor
            if idx == len(merged) - 1:
                end_s = dur
            else:
                end_s = float(words_list[max(word_cursor, end_w)].get("end") or (start_s + dur / len(merged)))
                end_s = max(start_s + 0.9, min(dur - 0.6 * (len(merged) - 1 - idx), end_s))
            word_cursor = end_w + 1
        else:
            start_s = 0.0 if idx == 0 else time_cursor
            share = dur * (n_w / max(1, total_words))
            end_s = dur if idx == len(merged) - 1 else max(start_s + 0.9, min(dur - 0.6, start_s + share))
        time_cursor = end_s
        beats.append({
            "index": idx,
            "text": text,
            "start_s": round(start_s, 3),
            "end_s": round(end_s, 3),
        })
    return beats


def _extract_stat_token(text: str) -> str:
    m = re.search(r"(\$[0-9,.]+k?\+?|\b[0-9]+(?:\.[0-9]+)?[xX%]|\b[0-9]+k\+?\b)", text)
    return m.group(1) if m else ""


def _pick_semantic_beat(
    beat_text: str,
    idx: int,
    total_beats: int,
    style: str,
    title: str,
    prev_bg: str,
    prev_x: float,
) -> dict[str, Any]:
    """Map a script beat's words to matching scene, prop, hero pose & stat callout."""
    low = beat_text.lower()
    scenes = STYLE_SCENE_MAP.get(style, STYLE_SCENE_MAP["flat_vector"])

    if any(k in low for k in ("news", "article", "study", "paper", "report", "verify", "fact", "source", "claim", "proof", "research")):
        prop_type = "vox_highlight"
        metric_label = _extract_stat_token(beat_text) or "Verified"
    elif any(k in low for k in ("ai", "model", "code", "api", "app", "script", "bot", "software", "agent", "data", "server", "python", "local")):
        prop_type = "laptop_code" if idx % 2 == 0 else "brain_bulb"
        metric_label = _extract_stat_token(beat_text) or "Workflow"
    elif any(k in low for k in ("money", "cost", "price", "dollar", "save", "free", "$", "profit", "revenue", "paid", "budget")):
        prop_type = "money_coins"
        metric_label = _extract_stat_token(beat_text) or "Value"
    elif any(k in low for k in ("fail", "wrong", "stop", "mistake", "crash", "drop", "problem", "slow", "broken", "burn", "skip")):
        prop_type = "bar_compare" if idx % 2 == 0 else "split_vs"
        metric_label = "Old vs New"
    elif any(k in low for k in ("grow", "fast", "boost", "scale", "2x", "3x", "10x", "viral", "launch", "ship", "publish", "future")):
        prop_type = "rocket_launch" if idx == total_beats - 1 else "growth_chart"
        metric_label = _extract_stat_token(beat_text) or "Growth"
    elif any(k in low for k in ("time", "second", "minute", "hour", "week", "daily", "schedule", "3 pm", "morning", "clock")):
        prop_type = "clock_timer"
        metric_label = "Timing"
    elif any(k in low for k in ("phone", "instagram", "reel", "social", "comment", "like", "dm", "follow", "notification", "feed")):
        prop_type = "phone_alert"
        metric_label = "Reach"
    elif any(k in low for k in ("step", "first", "second", "third", "check", "rule", "list", "guide", "way", "tips")):
        prop_type = "checklist"
        metric_label = "Checklist"
    else:
        prop_type = PROP_TYPES[(idx * 3) % len(PROP_TYPES)]
        metric_label = _extract_stat_token(beat_text) or "Signal"

    scene_bg = scenes[idx % len(scenes)]
    if scene_bg == prev_bg and len(scenes) > 1:
        scene_bg = scenes[(scenes.index(scene_bg) + 1) % len(scenes)]

    if any(k in low for k in ("stop", "never", "fail", "crash", "mistake", "wrong", "problem", "warning", "lose")):
        action = "shock_wince"
        expression = "shocked"
        bubble = "Watch out!"
    elif any(k in low for k in ("?", "why", "how", "secret", "nobody", "wonder", "actually")):
        action = "think_scratch"
        expression = "curious"
        bubble = "Here's why"
    elif idx == total_beats - 1 or any(k in low for k in ("boom", "win", "faster", "save", "done", "ready", "best", "free", "ship")):
        action = "celebrate_aha" if idx == total_beats - 1 else "point_prop"
        expression = "celebrating"
        bubble = "Aha!" if idx < total_beats - 1 else "Try it!"
    elif idx == 0:
        action = "walk_in"
        expression = "happy"
        bubble = "Listen up!"
    else:
        action = "point_prop" if idx % 2 == 1 else "present"
        expression = "determined"
        bubble = "Look here"

    x_slots = [0.27, 0.72, 0.28, 0.71, 0.27]
    target_x = x_slots[idx % len(x_slots)]
    if abs(target_x - prev_x) < 0.15:
        target_x = 0.72 if prev_x < 0.5 else 0.27
    char_x_from = 0.24 if idx == 0 else prev_x
    char_x_to = target_x

    clean_words = [w.strip(".,!?;:\"'()") for w in beat_text.split() if w.strip(".,!?;:\"'()")]
    if idx == 0 and title and title.lower() not in {"faceless reel", "kiln studio"}:
        headline_words = title.split()[:5]
    else:
        headline_words = clean_words[:5]
    headline = " ".join(headline_words).upper()[:28] or "KEY INSIGHT"
    sub_label = " ".join(beat_text.replace("—", " to ").split()[:9])[:46]
    if len(beat_text.split()) > 9 and len(sub_label) > 42:
        sub_label = sub_label[:43].rstrip() + "..."

    return {
        "scene_bg": scene_bg,
        "prop_type": prop_type,
        "action": action,
        "expression": expression,
        "char_x_from": round(char_x_from, 2),
        "char_x_to": round(char_x_to, 2),
        "headline": headline,
        "sub_label": sub_label,
        "bubble_text": bubble,
        "metric_label": metric_label,
        "stat_token": _extract_stat_token(beat_text) or metric_label,
    }


def extract_animation_storyboard(
    script_text: str,
    title: str = "",
    *,
    style: str = "flat_vector",
    aligned_words: list[dict[str, Any]] | None = None,
    duration_s: float = 8.0,
) -> list[dict[str, Any]]:
    """Build a multi-beat visual storyboard synced to spoken sentence timestamps."""
    norm_style = style if style in ANIMATION_STYLES else "flat_vector"
    valid_scenes = STYLE_SCENE_MAP.get(norm_style, STYLE_SCENE_MAP["flat_vector"])
    raw_beats = _split_script_into_timed_clauses(script_text, aligned_words, duration_s)

    choreographed: list[dict[str, Any]] = []
    prev_bg = ""
    prev_x = 0.27
    for b in raw_beats:
        sem = _pick_semantic_beat(
            b["text"],
            b["index"],
            len(raw_beats),
            norm_style,
            title,
            prev_bg,
            prev_x,
        )
        prev_bg = sem["scene_bg"]
        prev_x = sem["char_x_to"]
        choreographed.append({**b, **sem})

    beat_summary = "\n".join(
        f"- Beat {b['index']} [{b['start_s']:.1f}s-{b['end_s']:.1f}s]: {b['text']}"
        for b in raw_beats
    )
    system = (
        f"You are an animation director choreographing a {norm_style.replace('_', ' ')} 9:16 explainer video.\n"
        "For EACH beat, pick distinct visual settings matching what is being spoken at that moment.\n"
        f"Allowed scene_bg: {', '.join(valid_scenes)}\n"
        f"Allowed prop_type: {', '.join(PROP_TYPES)}\n"
        f"Allowed action: {', '.join(ACTIONS)}\n"
        "Allowed expression: happy, curious, shocked, determined, celebrating\n"
        "Return JSON ONLY (list matching beat count, no markdown):\n"
        "[{\"index\":int,\"scene_bg\":str,\"prop_type\":str,\"action\":str,\"expression\":str,"
        "\"char_x_to\":float(0.26..0.32 or 0.68..0.73),\"headline\":str(<=26 chars UPPERCASE),"
        "\"sub_label\":str(<=44 chars),\"bubble_text\":str(<=14 chars),\"metric_label\":str(<=12 chars)}]\n"
        "Vary scene_bg and prop_type across consecutive beats."
    )
    user = f"Overall Title: {title or 'Explainer'}\nBeats:\n{beat_summary}"
    try:
        raw = call_llm(system, user, role="writer", phase="animation_storyboard", use_cache=True)
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", (raw or "").strip(), flags=re.I)
        parsed = json.loads(cleaned)
        if isinstance(parsed, list):
            for idx, item in enumerate(parsed[: len(choreographed)]):
                if not isinstance(item, dict):
                    continue
                target = choreographed[idx]
                s_bg = str(item.get("scene_bg") or "").strip()
                if s_bg in valid_scenes:
                    target["scene_bg"] = s_bg
                p_type = str(item.get("prop_type") or "").strip()
                if p_type in PROP_TYPES:
                    target["prop_type"] = p_type
                act = str(item.get("action") or "").strip()
                if act in ACTIONS:
                    target["action"] = act
                expr = str(item.get("expression") or "").strip()
                if expr in {"happy", "curious", "shocked", "determined", "celebrating"}:
                    target["expression"] = expr
                if isinstance(item.get("char_x_to"), (int, float)):
                    cx = float(item["char_x_to"])
                    target["char_x_to"] = round(min(0.32, max(0.25, cx)) if cx < 0.5 else max(0.68, min(0.74, cx)), 2)
                for key, limit in (("headline", 28), ("sub_label", 46), ("bubble_text", 16), ("metric_label", 14)):
                    val = str(item.get(key) or "").replace("—", " to ").replace("–", " to ").strip()
                    if val:
                        target[key] = val[:limit]
            for idx in range(1, len(choreographed)):
                choreographed[idx]["char_x_from"] = choreographed[idx - 1]["char_x_to"]
    except Exception as exc:
        logger.debug("Animation storyboard LLM fallback (%s)", type(exc).__name__)

    return choreographed


def extract_animation_scene_spec(
    script_text: str,
    title: str = "",
    *,
    style: str = "flat_vector",
) -> dict[str, str]:
    """Compatibility helper returning the opening beat summary fields."""
    beats = extract_animation_storyboard(script_text, title=title, style=style, duration_s=6.0)
    b0 = beats[0]
    words = (b0.get("headline") or title or "HOW THIS WORKS").split()
    mid = max(1, len(words) // 2)
    return {
        "line1": " ".join(words[:mid]),
        "line2": " ".join(words[mid:]),
        "answer_pill": b0.get("sub_label") or "",
        "bubble_text": b0.get("bubble_text") or "Aha!",
        "metric_label": b0.get("metric_label") or "Signal",
        "prop_mode": b0.get("prop_type") or "growth_chart",
    }


def _shared_canvas_runtime_js() -> str:
    """Shared speech envelope, active-beat lookup, anatomical IK, dynamic props & themes."""
    return r"""
const W = 1080, H = 1920, cv = document.getElementById('c'), g = cv.getContext('2d');
const FONT = 'Inter, system-ui, sans-serif';
const FY = 1360;
const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const lerp = (a, b, k) => a + (b - a) * k;
const sstep = (a, b, x) => { const k = clamp((x - a) / Math.max(1e-5, b - a)); return k * k * (3 - 2 * k); };
const ease = (k) => (k = clamp(k), k < .5 ? 2 * k * k : 1 - Math.pow(-2 * k + 2, 2) / 2);

function rr(x, y, w, h, r) {
  r = Math.max(0, Math.min(r, w / 2, h / 2));
  g.beginPath(); g.moveTo(x + r, y); g.arcTo(x + w, y, x + w, y + h, r);
  g.arcTo(x + w, y + h, x, y + h, r); g.arcTo(x, y + h, x, y, r); g.arcTo(x, y, x + w, y, r); g.closePath();
}
function box(x, y, w, h, r, col) { rr(x, y, w, h, r); g.fillStyle = col; g.fill(); }
function boxStroke(x, y, w, h, r, fill, stroke, lw = 6) {
  rr(x, y, w, h, r); g.fillStyle = fill; g.fill();
  if (lw > 0 && stroke) { g.strokeStyle = stroke; g.lineWidth = lw; g.stroke(); }
}
function poly(p, col, rw = 0, strokeCol = '') {
  g.beginPath(); g.moveTo(p[0][0], p[0][1]);
  for (let i = 1; i < p.length; i++) g.lineTo(p[i][0], p[i][1]);
  g.closePath(); g.fillStyle = col; g.fill();
  if (rw) { g.strokeStyle = strokeCol || col; g.lineWidth = rw; g.lineJoin = 'round'; g.stroke(); }
}
function circ(x, y, r, col, strokeCol = '', lw = 0) {
  g.beginPath(); g.arc(x, y, r, 0, Math.PI * 2); g.fillStyle = col; g.fill();
  if (lw > 0 && strokeCol) { g.strokeStyle = strokeCol; g.lineWidth = lw; g.stroke(); }
}
function seg(a, b, w, col) {
  g.strokeStyle = col; g.lineWidth = w; g.lineCap = 'round'; g.lineJoin = 'round';
  g.beginPath(); g.moveTo(a[0], a[1]); g.lineTo(b[0], b[1]); g.stroke();
}
function ikNatural(sx, sy, hx, hy, L, sideOut = 0) {
  const dx = hx - sx, dy = hy - sy, d0 = Math.hypot(dx, dy) || 1;
  const minD = Math.max(8, L * 0.55), d = Math.max(minD, Math.min(d0, 2 * L - 2));
  const ux = dx / d0, uy = dy / d0;
  const ex_d = d < d0 ? sx + ux * d : hx;
  const ey_d = d < d0 ? sy + uy * d : hy;
  const mx = (sx + ex_d) * 0.5, my = (sy + ey_d) * 0.5;
  const a = d * 0.5, hh = Math.sqrt(Math.max(0, L * L - a * a));
  const c1 = [mx - uy * hh, my + ux * hh];
  const c2 = [mx + uy * hh, my - ux * hh];
  if (sideOut !== 0 && Math.abs(c1[1] - c2[1]) < 45) {
    return ((c1[0] - mx) * sideOut >= (c2[0] - mx) * sideOut) ? c1 : c2;
  }
  return c1[1] >= c2[1] ? c1 : c2;
}
function speechAmp(t) {
  const env = CFG.envelope || [];
  if (!env.length) return 0.5 + 0.4 * Math.sin(t * 11);
  const fIdx = clamp(t, 0, CFG.duration) * (CFG.envHz || 20);
  const i0 = Math.min(env.length - 1, Math.floor(fIdx));
  const i1 = Math.min(env.length - 1, i0 + 1);
  const base = lerp(env[i0], env[i1], fIdx - i0) / 100;
  return base > 0.08 ? clamp(base * (0.72 + 0.35 * Math.sin(t * 22))) : 0;
}
function activeBeat(t) {
  const beats = CFG.beats || [];
  for (let i = 0; i < beats.length; i++) {
    if (t <= beats[i].end_s || i === beats.length - 1) {
      const b = beats[i];
      const dur = Math.max(0.4, b.end_s - b.start_s);
      const localT = Math.max(0, t - b.start_s);
      return { beat: b, idx: i, total: beats.length, localT, p: clamp(localT / dur), dur };
    }
  }
  return { beat: beats[0], idx: 0, total: 1, localT: t, p: clamp(t / CFG.duration), dur: CFG.duration };
}

function drawDynamicProp(propType, px, py, pw, ph, t, p, label, styleId, accentCol) {
  g.save();
  const isDark = styleId === 'dark_bento_chibi' || styleId === 'corkboard_pin' || styleId === 'brick_world';
  const outlined = styleId === 'stick_figure' || styleId === 'paper_doodle' || styleId === 'cozy_dialogue' || styleId === 'brick_world';
  if (styleId === 'dark_bento_chibi') {
    box(px + 8, py + 12, pw, ph, 24, 'rgba(0,0,0,0.45)');
    boxStroke(px, py, pw, ph, 24, 'rgba(28,22,20,0.92)', accentCol || '#fb923c', 4);
  } else if (styleId === 'corkboard_pin') {
    box(px + 8, py + 12, pw, ph, 8, 'rgba(0,0,0,0.34)');
    boxStroke(px, py, pw, ph, 8, '#fdfbf7', '#e2e8f0', 4);
    circ(px + pw / 2, py + 10, 11, '#dc2626');
  } else if (styleId === 'paper_doodle') {
    box(px + 6, py + 10, pw, ph, 18, 'rgba(24,24,27,0.12)');
    boxStroke(px, py, pw, ph, 18, '#ffffff', '#18181b', 6);
  } else if (outlined) {
    boxStroke(px, py, pw, ph, 20, '#fffdf8', '#1f2937', 6);
  } else {
    box(px + 8, py + 10, pw, ph, 22, 'rgba(20,38,27,0.16)');
    box(px, py, pw, ph, 22, '#fbf3e4');
  }

  const ink = styleId === 'dark_bento_chibi' ? '#f8fafc' : '#18181b';
  g.fillStyle = ink; g.font = `900 25px ${FONT}`; g.textAlign = 'left'; g.textBaseline = 'alphabetic';
  g.fillText((label || 'SIGNAL').slice(0, 18), px + 26, py + 44);
  const x0 = px + 28, y0 = py + 66, cw = pw - 56, ch = ph - 92;
  const animP = ease(clamp(p / 0.72));

  if (propType === 'vox_highlight') {
    // Journalism / research paper highlight sweep inspired by Vox collage
    box(x0, y0, cw, ch, 10, isDark ? '#1e293b' : '#f1f5f9');
    for (let r = 0; r < 4; r++) {
      const ry = y0 + 22 + r * 38;
      const rw = cw * (r === 2 ? 0.65 : 0.84);
      if (r === 1) {
        const hw = rw * clamp(animP * 1.3);
        box(x0 + 16, ry - 6, hw, 28, 6, 'rgba(250,204,21,0.85)');
      }
      box(x0 + 16, ry, rw, 14, 5, r === 1 ? '#18181b' : '#94a3b8');
    }
    const uw = cw * 0.76 * clamp((animP - 0.15) * 1.4);
    if (uw > 8) seg([x0 + 16, y0 + 96], [x0 + 16 + uw, y0 + 96], 6, '#dc2626');
  } else if (propType === 'bar_compare' || propType === 'split_vs') {
    seg([x0, y0 + ch], [x0 + cw, y0 + ch], 5, ink);
    const cols = ['#ef4444', '#f59e0b', '#10b981', accentCol || '#2563eb'];
    const heights = [0.35, 0.55, 0.78, 0.96];
    const bw = (cw - 54) / 4;
    for (let i = 0; i < 4; i++) {
      const bh = ch * 0.85 * heights[i] * clamp((animP - i * 0.1) / 0.45);
      if (bh > 4) box(x0 + 14 + i * (bw + 12), y0 + ch - bh, bw, bh, 8, cols[i]);
    }
  } else if (propType === 'clock_timer') {
    const cx = px + pw / 2, cy = y0 + ch / 2, r = Math.min(cw, ch) * 0.44;
    circ(cx, cy, r, accentCol || '#2f5a3b');
    circ(cx, cy, r * 0.84, '#ffffff');
    for (let i = 0; i < 12; i++) {
      const a = i / 12 * Math.PI * 2;
      seg([cx + Math.cos(a) * r * 0.65, cy + Math.sin(a) * r * 0.65], [cx + Math.cos(a) * r * 0.76, cy + Math.sin(a) * r * 0.76], 4, '#18181b');
    }
    const a1 = -1.57 + p * Math.PI * 1.4, a2 = -1.57 + t * 2.4;
    seg([cx, cy], [cx + Math.cos(a1) * r * 0.48, cy + Math.sin(a1) * r * 0.48], 8, '#18181b');
    seg([cx, cy], [cx + Math.cos(a2) * r * 0.70, cy + Math.sin(a2) * r * 0.70], 5, '#ef7d1a');
    circ(cx, cy, 8, '#ef7d1a');
  } else if (propType === 'laptop_code') {
    box(x0, y0, cw, ch, 14, '#0f172a');
    box(x0 + 12, y0 + 12, cw - 24, 16, 6, '#334155');
    const lineCols = ['#38bdf8', '#4ade80', '#facc15', '#f472b6', '#a78bfa'];
    for (let i = 0; i < 5; i++) {
      const lw = cw * (0.32 + 0.45 * Math.abs(Math.sin(i * 1.7 + animP * 2))) * clamp((animP - i * 0.08) / 0.35);
      if (lw > 8) box(x0 + 20, y0 + 44 + i * 26, lw, 13, 6, lineCols[i]);
    }
    if (Math.floor(t * 3) % 2 === 0) box(x0 + 20, y0 + 178, 12, 22, 3, '#4ade80');
  } else if (propType === 'brain_bulb') {
    const cx = px + pw / 2, cy = y0 + ch * 0.48, glow = 0.4 + 0.6 * animP;
    circ(cx, cy, 68 * (0.85 + 0.15 * Math.sin(t * 4)), `rgba(250,204,21,${0.28 * glow})`);
    circ(cx, cy, 44, '#facc15');
    box(cx - 20, cy + 38, 40, 22, 6, '#64748b');
    for (let i = 0; i < 6; i++) {
      const a = -Math.PI + i * (Math.PI / 5);
      const r1 = 56, r2 = 70 + 9 * Math.sin(t * 5 + i);
      seg([cx + Math.cos(a) * r1, cy + Math.sin(a) * r1], [cx + Math.cos(a) * r2, cy + Math.sin(a) * r2], 6, '#f59e0b');
    }
  } else if (propType === 'rocket_launch') {
    const rx = px + pw * 0.5, ry = lerp(y0 + ch * 0.78, y0 + ch * 0.24, animP) + Math.sin(t * 14) * 3;
    poly([[rx - 18, ry + 38], [rx + 18, ry + 38], [rx, ry + 74 + 18 * Math.sin(t * 18)]], '#f97316');
    poly([[rx - 10, ry + 38], [rx + 10, ry + 38], [rx, ry + 58]], '#fde047');
    poly([[rx, ry - 44], [rx + 26, ry + 16], [rx + 20, ry + 38], [rx - 20, ry + 38], [rx - 26, ry + 16]], '#e11d48');
    circ(rx, ry - 2, 12, '#bae6fd');
  } else if (propType === 'phone_alert') {
    const phoneW = cw * 0.62, phoneX = px + (pw - phoneW) / 2;
    box(phoneX, y0, phoneW, ch, 18, '#0f172a');
    box(phoneX + 9, y0 + 14, phoneW - 18, ch - 28, 10, '#f8fafc');
    const popY = y0 + 34 + (1 - animP) * 14;
    box(phoneX + 18, popY, phoneW - 36, 52, 10, accentCol || '#ff5b22');
    circ(phoneX + 40, popY + 26, 12, '#ffffff');
    box(phoneX + 62, popY + 16, phoneW - 92, 9, 4, '#ffffff');
    box(phoneX + 62, popY + 32, (phoneW - 100) * 0.7, 7, 3, '#fed7aa');
  } else if (propType === 'money_coins') {
    const stacks = [2, 4, 6];
    for (let s = 0; s < 3; s++) {
      const cx = x0 + cw * (0.24 + s * 0.26);
      const count = Math.ceil(stacks[s] * clamp((animP - s * 0.12) / 0.55));
      for (let c = 0; c < count; c++) {
        const cy = y0 + ch - 20 - c * 20;
        box(cx - 32, cy - 11, 64, 16, 8, c % 2 ? '#eab308' : '#facc15');
      }
    }
  } else if (propType === 'checklist') {
    for (let i = 0; i < 3; i++) {
      const ry = y0 + 10 + i * 58;
      const done = animP > (i * 0.25 + 0.12);
      box(x0 + 8, ry, 34, 34, 9, done ? '#16a34a' : '#cbd5e1');
      if (done) { seg([x0 + 16, ry + 18], [x0 + 24, ry + 25], 5, '#ffffff'); seg([x0 + 24, ry + 25], [x0 + 36, ry + 10], 5, '#ffffff'); }
      box(x0 + 56, ry + 10, cw - 72, 14, 7, done ? ink : '#94a3b8');
    }
  } else {
    seg([x0, y0], [x0, y0 + ch], 5, ink);
    seg([x0, y0 + ch], [x0 + cw, y0 + ch], 5, ink);
    g.strokeStyle = accentCol || '#2a9a8f'; g.lineWidth = 8; g.lineCap = 'round'; g.beginPath();
    for (let k = 0; k <= 1.001; k += 0.05) {
      const gx = x0 + k * cw;
      const gy = y0 + ch - (0.14 + 0.72 * (k * k * 0.6 + k * 0.4)) * ch;
      k === 0 ? g.moveTo(gx, gy) : g.lineTo(gx, gy);
    }
    g.stroke();
    const dx = x0 + animP * cw;
    const dy = y0 + ch - (0.14 + 0.72 * (animP * animP * 0.6 + animP * 0.4)) * ch;
    circ(dx, dy, 16, '#ffffff'); circ(dx, dy, 11, '#ef7d1a');
  }
  g.restore();
}

function drawBeatHeader(beat, idx, total, localT, p, darkBg, outlinedPill, accentCol) {
  const headline = beat.headline || 'KEY INSIGHT';
  const sub = beat.sub_label || '';
  const pillAlpha = sstep(0.08, 0.28, localT);
  const slideUp = (1 - sstep(0.0, 0.28, localT)) * 20;

  const dotW = Math.min(72, Math.floor(680 / Math.max(1, total)) - 10);
  const startX = W / 2 - ((dotW + 10) * total - 10) / 2;
  for (let i = 0; i < total; i++) {
    const emptyCol = darkBg ? 'rgba(255,255,255,0.28)' : 'rgba(22,23,28,0.18)';
    const fill = i < idx ? (accentCol || '#ff5b22') : (i === idx ? '#ffffff' : emptyCol);
    box(startX + i * (dotW + 10), 258, dotW, 10, 5, fill);
    if (i === idx) box(startX + i * (dotW + 10), 258, Math.max(8, dotW * p), 10, 5, accentCol || '#ff5b22');
  }

  g.save();
  g.textAlign = 'center'; g.textBaseline = 'alphabetic';
  let fs = 68; g.font = `900 ${fs}px ${FONT}`;
  while (fs > 40 && g.measureText(headline).width > 860) { fs--; g.font = `900 ${fs}px ${FONT}`; }
  g.fillStyle = darkBg ? '#ffffff' : '#14261b';
  g.fillText(headline, W / 2, 354 + slideUp);

  if (sub && pillAlpha > 0) {
    g.globalAlpha = pillAlpha;
    let ss = 36; g.font = `700 ${ss}px ${FONT}`;
    while (ss > 23 && g.measureText(sub).width > 800) { ss--; g.font = `700 ${ss}px ${FONT}`; }
    const pw = g.measureText(sub).width + 54, py = 424 + slideUp;
    box(W / 2 - pw / 2 + 4, py - 30 + 6, pw, 60, 30, 'rgba(0,0,0,0.16)');
    box(W / 2 - pw / 2, py - 30, pw, 60, 30, darkBg ? '#1e293b' : '#fbf3e4');
    if (outlinedPill) {
      rr(W / 2 - pw / 2, py - 30, pw, 60, 30);
      g.strokeStyle = darkBg ? (accentCol || '#fb923c') : '#18181b';
      g.lineWidth = 4; g.stroke();
    }
    g.fillStyle = darkBg ? '#fde68a' : '#2f5a3b';
    g.textBaseline = 'middle';
    g.fillText(sub, W / 2, py + 2);
  }
  g.restore();
}
"""


def _theme_stage_js() -> str:
    """Decoupled artistic stage environments for all 7 inspired visual aesthetics."""
    return r"""
function drawLeaf(x, y, len, wd, rot, c1, c2) {
  g.save(); g.translate(x, y); g.rotate(rot);
  g.beginPath(); g.moveTo(0, 0); g.bezierCurveTo(wd, -len * .3, wd * .8, -len * .8, 0, -len);
  g.bezierCurveTo(-wd * .8, -len * .8, -wd, -len * .3, 0, 0); g.fillStyle = c1; g.fill();
  g.restore();
}
function isThemeDark(styleId, sceneBg) {
  if (styleId === 'dark_bento_chibi' || styleId === 'corkboard_pin' || styleId === 'brick_world') return true;
  return sceneBg === 'tech_lab' || sceneBg === 'stage_spotlight' || sceneBg === 'space_night';
}
function drawStageBackdrop(styleId, sceneBg, beat, idx, total, localT, p, t, accentCol) {
  if (styleId === 'stick_figure') {
    if (sceneBg === 'space_night') {
      g.fillStyle = '#0d1526'; g.fillRect(0, 0, W, FY);
      for (let i = 0; i < 28; i++) {
        const sx = (i * 197 + 40) % W, sy = 100 + (i * 113) % 1080;
        circ(sx, sy, 2 + (i % 3), `rgba(255,255,255,${0.4 + 0.5 * Math.sin(t * 3 + i)})`);
      }
      g.fillStyle = '#1e293b'; g.fillRect(0, FY, W, H - FY);
      seg([0, FY], [W, FY], 8, '#16171c');
    } else if (sceneBg === 'split_compare') {
      g.fillStyle = '#fee2e2'; g.fillRect(0, 0, W * 0.5, FY);
      g.fillStyle = '#dcfce7'; g.fillRect(W * 0.5, 0, W * 0.5, FY);
      g.fillStyle = '#8b7b72'; g.fillRect(0, FY, W, H - FY);
      seg([W * 0.5, 480], [W * 0.5, FY], 8, '#16171c'); seg([0, FY], [W, FY], 10, '#16171c');
    } else if (sceneBg === 'office_board' || sceneBg === 'lab_bench') {
      g.fillStyle = sceneBg === 'lab_bench' ? '#eff6ff' : '#fefce8'; g.fillRect(0, 0, W, FY);
      g.fillStyle = '#78716c'; g.fillRect(0, FY, W, H - FY);
      seg([0, FY], [W, FY], 10, '#16171c');
    } else {
      g.fillStyle = '#b4dffb'; g.fillRect(0, 0, W, FY);
      circ(880, 620, 65, '#fde047');
      g.fillStyle = '#7b6c63'; g.fillRect(0, FY, W, H - FY);
      seg([0, FY], [W, FY], 10, '#16171c');
    }
    return;
  }

  if (styleId === 'corkboard_pin') {
    const base = sceneBg === 'cork_blueprint' ? '#5e422a' : (sceneBg === 'cork_timeline' ? '#7a5230' : '#6c4829');
    g.fillStyle = base; g.fillRect(0, 0, W, FY);
    for (let i = 0; i < 200; i++) {
      const sx = (i * 197 + 31) % W, sy = (i * 313 + 79) % FY;
      circ(sx, sy, (i % 3) + 1.4, i % 2 ? 'rgba(255,228,196,0.08)' : 'rgba(24,12,4,0.12)');
    }
    // Dynamic pinned anchor nodes linked with red string behind hero + prop
    const anchors = [[140, 560], [360, 510], [640, 540], [920, 585]];
    for (let i = 0; i < anchors.length - 1; i++) {
      seg(anchors[i], anchors[i + 1], 4, 'rgba(220,38,38,0.62)');
    }
    for (const [ax, ay] of anchors) {
      boxStroke(ax - 55, ay - 28, 110, 68, 6, 'rgba(253,251,247,0.22)', 'rgba(255,255,255,0.25)', 2);
      circ(ax, ay - 18, 8, '#dc2626');
    }
    g.fillStyle = '#472c16'; g.fillRect(0, FY, W, H - FY);
    seg([0, FY], [W, FY], 8, '#29180a');
    return;
  }

  if (styleId === 'dark_bento_chibi') {
    const gr = g.createRadialGradient(540, 1020, 80, 540, 1020, 1120);
    if (sceneBg === 'dark_violet') { gr.addColorStop(0, '#3b1d4a'); gr.addColorStop(1, '#08080e'); }
    else if (sceneBg === 'dark_slate') { gr.addColorStop(0, '#1e293b'); gr.addColorStop(1, '#070a10'); }
    else { gr.addColorStop(0, '#3e1e0f'); gr.addColorStop(1, '#0b0706'); }
    g.fillStyle = gr; g.fillRect(0, 0, W, FY);
    g.save(); g.setLineDash([8, 8]); g.strokeStyle = 'rgba(255,255,255,0.10)'; g.lineWidth = 3;
    rr(88, 520, 290, 145, 20); g.stroke();
    rr(680, 535, 310, 140, 20); g.stroke();
    g.restore();
    for (let i = 0; i < 22; i++) {
      const ex = (i * 151 + 40) % W, ey = ((FY - ((i * 137 + t * 55) % FY)));
      circ(ex, ey, 2 + (i % 3), 'rgba(251,146,60,0.34)');
    }
    g.fillStyle = '#09090d'; g.fillRect(0, FY, W, H - FY);
    seg([0, FY], [W, FY], 4, accentCol || '#fb923c');
    return;
  }

  if (styleId === 'paper_doodle') {
    g.fillStyle = sceneBg === 'cream_warm' ? '#f7ede2' : '#f4efe8';
    g.fillRect(0, 0, W, H);
    if (sceneBg === 'cream_grid') {
      for (let x = 0; x < W; x += 64) seg([x, 0], [x, FY], 1.5, 'rgba(20,20,30,0.06)');
      for (let y = 0; y < FY; y += 64) seg([0, y], [W, y], 1.5, 'rgba(20,20,30,0.06)');
    } else {
      for (let i = 0; i < 160; i++) {
        circ((i * 179 + 29) % W, (i * 263 + 53) % FY, 1.5, 'rgba(24,24,27,0.07)');
      }
    }
    g.fillStyle = '#e7dfd4'; g.fillRect(0, FY, W, H - FY);
    seg([0, FY], [W, FY], 6, '#18181b');
    return;
  }

  if (styleId === 'cozy_dialogue') {
    // Golden-hour warm storybook aesthetic (single-hero room, never hardcoded 2-character copy)
    const wg = g.createLinearGradient(0, 0, 0, FY);
    if (sceneBg === 'warm_studio') { wg.addColorStop(0, '#c27c38'); wg.addColorStop(1, '#ecc182'); }
    else if (sceneBg === 'evening_lamp') { wg.addColorStop(0, '#9a5b25'); wg.addColorStop(1, '#d99b52'); }
    else { wg.addColorStop(0, '#cf893e'); wg.addColorStop(1, '#f3ca8c'); }
    g.fillStyle = wg; g.fillRect(0, 0, W, FY);
    // Warm window glow accent cleanly placed behind stage
    boxStroke(92, 520, 260, 220, 12, '#fde68a', '#451a03', 5);
    seg([222, 520], [222, 740], 4, '#451a03'); seg([92, 630], [352, 630], 4, '#451a03');
    const fg = g.createLinearGradient(0, FY, 0, H);
    fg.addColorStop(0, '#8d4d20'); fg.addColorStop(1, '#542c11');
    g.fillStyle = fg; g.fillRect(0, FY, W, H - FY);
    seg([0, FY], [W, FY], 6, '#3f1e09');
    return;
  }

  if (styleId === 'brick_world') {
    const wallTop = sceneBg === 'brick_lab' ? '#0f766e' : (sceneBg === 'brick_plaza' ? '#1d4ed8' : '#1e40af');
    const bandCol = sceneBg === 'brick_lab' ? '#38bdf8' : '#facc15';
    g.fillStyle = wallTop; g.fillRect(0, 0, W, 560);
    g.fillStyle = bandCol; g.fillRect(0, 560, W, 150);
    g.fillStyle = '#fffbeb'; g.fillRect(0, 710, W, FY - 710);
    for (let y = 80; y < 710; y += 80) seg([0, y], [W, y], 3, 'rgba(0,0,0,0.16)');
    g.fillStyle = '#15803d'; g.fillRect(0, FY, W, H - FY);
    for (let row = 0; row < 5; row++) {
      const sy = FY + 34 + row * 72;
      for (let col = 0; col < 11; col++) {
        const sx = 54 + col * 98;
        box(sx - 24, sy - 6, 48, 16, 7, '#14532d');
        box(sx - 24, sy - 11, 48, 14, 7, '#22c55e');
      }
    }
    return;
  }

  // Default: flat_vector rooms
  if (sceneBg === 'tech_lab') {
    g.fillStyle = '#1e2f38'; g.fillRect(0, 0, W, FY);
    g.fillStyle = '#2d4450'; g.fillRect(0, FY, W, H - FY);
    g.fillStyle = '#3c5a68'; g.fillRect(0, FY, W, 14);
    box(76, 620, 175, 520, 14, '#132028');
    for (let i = 0; i < 4; i++) {
      box(94, 650 + i * 116, 138, 76, 8, '#1e323d');
      circ(120, 688 + i * 116, 8, Math.sin(t * 4 + i * 1.3) > 0 ? '#4ade80' : '#38bdf8');
    }
  } else if (sceneBg === 'city_street') {
    const sg = g.createLinearGradient(0, 0, 0, FY);
    sg.addColorStop(0, '#fed7aa'); sg.addColorStop(1, '#fef3c7');
    g.fillStyle = sg; g.fillRect(0, 0, W, FY);
    circ(860, 640 + 40 * p, 56, '#fde047');
    const pan = -t * 16, bCols = ['#d4c2a8', '#c3af93', '#b39d80'];
    for (let i = 0; i < 6; i++) {
      const bx = ((i * 210 + pan) % (W + 240) + W + 240) % (W + 240) - 180;
      box(bx, FY - (260 + (i % 3) * 110), 155, 260 + (i % 3) * 110, 6, bCols[i % 3]);
    }
    g.fillStyle = '#9ca3af'; g.fillRect(0, FY, W, H - FY);
  } else if (sceneBg === 'stage_spotlight') {
    g.fillStyle = '#183a2d'; g.fillRect(0, 0, W, FY);
    g.fillStyle = '#244e3d'; g.fillRect(0, FY, W, H - FY);
    poly([[180, 0], [420, 0], [740, FY], [340, FY]], 'rgba(253,235,200,0.08)');
  } else {
    g.fillStyle = '#8fab7c'; g.fillRect(0, 0, W, FY);
    g.fillStyle = '#f6dcc0'; g.fillRect(0, FY, W, H - FY);
    g.fillStyle = '#e6c6a2'; g.fillRect(0, FY, W, 14);
    drawLeaf(115, 1340, 155, 38, -0.35 + 0.04 * Math.sin(t * 1.6), '#5c9a45', '#3d7a3a');
    drawLeaf(965, 1340, 150, 36, 0.35 - 0.04 * Math.sin(t * 1.6), '#5c9a45', '#3d7a3a');
  }
}
"""


def _character_rig_js() -> str:
    """Unified custom character rig renderer supporting any preset inside any theme."""
    return r"""
function drawArticulatedHero(charPreset, styleId, x, fy, t, beat, amp, walking, walkPhase, propX, accentCol) {
  g.save();
  g.translate(x, fy);
  const dir = propX >= x ? 1 : -1;
  const inkOutline = (styleId === 'paper_doodle' || styleId === 'cozy_dialogue' || styleId === 'stick_figure') ? 5 : 0;
  const inkCol = '#18181b';
  const skin = styleId === 'paper_doodle' ? '#fafafa' : '#f6b585';
  const skinD = styleId === 'paper_doodle' ? '#e5e7eb' : '#e79f6c';
  const accent = accentCol || '#ff5b22';

  g.beginPath(); g.ellipse(0, 6, 136, 18, 0, 0, Math.PI * 2);
  g.fillStyle = 'rgba(0,0,0,0.24)'; g.fill();

  if (styleId === 'dark_bento_chibi') {
    const rg = g.createRadialGradient(0, -240, 30, 0, -240, 260);
    rg.addColorStop(0, 'rgba(251,146,60,0.28)'); rg.addColorStop(1, 'rgba(251,146,60,0)');
    g.fillStyle = rg; circ(0, -240, 260, rg);
  }

  if (charPreset === 'stick_hero') {
    const LW = 13;
    const strL = walking ? Math.sin(walkPhase) * 46 : -34;
    const strR = walking ? -Math.sin(walkPhase) * 46 : 34;
    const col = styleId === 'dark_bento_chibi' ? '#f8fafc' : '#16171c';
    const bounce = walking ? Math.abs(Math.sin(walkPhase)) * 12 : amp * 5;
    seg([0, -260 - bounce], [strL, -4], LW, col);
    seg([0, -260 - bounce], [strR, -4], LW, col);
    seg([0, -525 - bounce], [0, -260 - bounce], LW, col);
    const Sl = [-6, -478 - bounce], Sr = [6, -478 - bounce], L = 128;
    let hl = [-90, -320 - bounce], hr = [90, -320 - bounce];
    if (walking) { hl = [-92 + Math.sin(walkPhase) * 40, -335]; hr = [92 - Math.sin(walkPhase) * 40, -335]; }
    else if (beat.action === 'celebrate_aha') { hl = [-145, -625]; hr = [145, -625]; }
    else if (beat.action === 'shock_wince') { hl = [-148, -540]; hr = [148, -540]; }
    else if (dir > 0) { hl = [-95, -310]; hr = [185, -450 - amp * 20]; }
    else { hl = [-185, -450 - amp * 20]; hr = [95, -310]; }
    const El = ikNatural(Sl[0], Sl[1], hl[0], hl[1], L, -1);
    const Er = ikNatural(Sr[0], Sr[1], hr[0], hr[1], L, 1);
    seg(Sl, El, LW, col); seg(El, hl, LW, col); circ(hl[0], hl[1], 14, col);
    seg(Sr, Er, LW, col); seg(Er, hr, LW, col); circ(hr[0], hr[1], 14, col);
    circ(0, -610 - bounce, 74, '#ffffff', col, 8);
    for (const ex of [-22, 22]) circ(ex, -618 - bounce, 7, '#16171c');
    if (amp > 0.09) circ(0, -578 - bounce, 7 + 10 * amp, '#991b1b');
    else seg([-18, -580 - bounce], [18, -580 - bounce], 6, '#16171c');
    g.restore();
    return;
  }

  if (charPreset === 'brick_fig') {
    const str = walking ? Math.sin(walkPhase) * 42 : 24;
    const bounce = walking ? Math.abs(Math.sin(walkPhase)) * 10 : amp * 5;
    boxStroke(-58 + str, -206, 62, 174, 8, '#1e3a8a', '#0f172a', 5);
    boxStroke(-4 - str, -206, 62, 174, 8, '#1e40af', '#0f172a', 5);
    boxStroke(-60 + str, -36, 80, 36, 6, '#18181b', '#09090b', 4);
    boxStroke(-6 - str, -36, 80, 36, 6, '#27272a', '#09090b', 4);
    g.translate(0, -bounce);
    poly([[-66, -422], [66, -422], [82, -206], [-82, -206]], accent, 5, '#0f172a');
    const aL = walking ? -Math.sin(walkPhase) * 0.45 : (beat.action === 'celebrate_aha' ? -2.2 : -0.3);
    const aR = walking ? Math.sin(walkPhase) * 0.45 : (dir > 0 ? -0.8 - amp * 0.3 : 0.25);
    for (const [sx, ang] of [[-62, aL], [62, aR]]) {
      g.save(); g.translate(sx, -398); g.rotate(ang);
      boxStroke(-17, 0, 34, 128, 12, accent, '#0f172a', 4);
      g.strokeStyle = '#facc15'; g.lineWidth = 13; g.beginPath(); g.arc(0, 142, 20, -0.6, Math.PI + 0.6); g.stroke();
      g.restore();
    }
    boxStroke(-46, -545, 92, 108, 22, '#fde047', '#ca8a04', 5);
    boxStroke(-48, -576, 96, 44, 16, '#78350f', '#451a03', 4);
    for (const ex of [-16, 18]) circ(ex, -496, 6, '#18181b');
    if (amp > 0.09) { g.beginPath(); g.ellipse(2, -464, 12, 4 + 10 * amp, 0, 0, Math.PI * 2); g.fillStyle = '#991b1b'; g.fill(); }
    else { seg([-10, -468], [14, -468], 4, '#18181b'); }
    g.restore();
    return;
  }

  // Unified full-body articulated skeleton for blazer_host, hoodie_creator, beanie_artist & chibi_star
  const isChibi = charPreset === 'chibi_star';
  const scaleRig = isChibi ? 0.92 : 1.0;
  g.scale(scaleRig, scaleRig);

  const strL = walking ? Math.sin(walkPhase) * 50 : 0;
  const strR = walking ? -Math.sin(walkPhase) * 50 : 0;
  const liftL = walking ? Math.max(0, Math.cos(walkPhase)) * 26 : 0;
  const liftR = walking ? Math.max(0, -Math.cos(walkPhase)) * 26 : 0;
  seg([-40, -250], [-46 + strL, -28 - liftL], 50, '#1f2937');
  seg([40, -250], [46 + strR, -28 - liftR], 50, '#1f2937');
  boxStroke(-80 + strL, -34 - liftL, 70, 34, 17, '#111827', inkCol, inkOutline ? 4 : 0);
  boxStroke(10 + strR, -34 - liftR, 70, 34, 17, '#111827', inkCol, inkOutline ? 4 : 0);

  const br = 2.5 * Math.sin(t * 2.4) + (walking ? Math.abs(Math.sin(walkPhase)) * 8 : 0) - amp * 5;
  const sw = 3 * Math.sin(t * 1.4) + dir * 3 * amp;
  g.translate(sw, br);

  const torsoCol = charPreset === 'hoodie_creator' ? accent : (charPreset === 'beanie_artist' ? '#e5e7eb' : (charPreset === 'chibi_star' ? '#f8fafc' : '#fbe8d0'));
  boxStroke(-92, -512, 184, 260, 34, torsoCol, inkCol, inkOutline);
  if (charPreset === 'blazer_host') {
    poly([[-12, -482], [12, -482], [20, -328], [0, -306], [-20, -328]], '#b81d24');
  } else if (charPreset === 'hoodie_creator') {
    boxStroke(-54, -365, 108, 76, 18, 'rgba(0,0,0,0.16)', inkCol, inkOutline ? 3 : 0);
    seg([-20, -502], [-20, -440], 6, '#ffffff'); seg([20, -502], [20, -440], 6, '#ffffff');
  } else if (charPreset === 'beanie_artist') {
    circ(48, -420, 12, accent);
  }
  box(-22, -560, 44, 58, 12, skinD);

  // Arms with natural downward IK
  const Sl = [-92, -490], Sr = [92, -490], L = 126;
  let hl = [-122, -280], hr = [122, -280];
  if (walking) {
    hl = [-126 + Math.sin(walkPhase) * 38, -295]; hr = [126 - Math.sin(walkPhase) * 38, -295];
  } else if (beat.action === 'celebrate_aha') {
    hl = [-172, -622 + 14 * Math.sin(t * 6)]; hr = [172, -622 + 14 * Math.cos(t * 6)];
  } else if (beat.action === 'think_scratch') {
    hl = [-118, -285]; hr = [134, -525 + 6 * Math.sin(t * 4)];
  } else if (beat.action === 'shock_wince') {
    hl = [-158, -545 + 8 * Math.sin(t * 10)]; hr = [158, -545 + 8 * Math.cos(t * 10)];
  } else {
    const bounce = amp * 22;
    if (dir > 0) { hl = [-116, -285 - bounce * 0.3]; hr = [196, -445 - bounce]; }
    else { hl = [-196, -445 - bounce]; hr = [116, -285 - bounce * 0.3]; }
  }
  const El = ikNatural(Sl[0], Sl[1], hl[0], hl[1], L, -1);
  const Er = ikNatural(Sr[0], Sr[1], hr[0], hr[1], L, 1);
  for (const [S, E, H] of [[Sl, El, hl], [Sr, Er, hr]]) {
    if (inkOutline) { seg(S, E, 56, inkCol); seg(E, H, 46, inkCol); }
    seg(S, E, 48, torsoCol); seg(E, H, 38, skin);
    circ(H[0], H[1], 23, skin, inkCol, inkOutline ? 4 : 0);
  }

  // Head drawn AFTER arms
  const headR = isChibi ? 82 : 56;
  const headCy = isChibi ? -638 : -618;
  const nod = (amp * 0.07 * Math.sin(t * 8)) + (beat.expression === 'curious' ? 0.07 : 0);
  g.save(); g.translate(0, -552); g.rotate(nod);
  const hy = headCy + 552;
  circ(-headR, hy + 4, 14, skin, inkCol, inkOutline ? 4 : 0);
  circ(headR, hy + 4, 14, skin, inkCol, inkOutline ? 4 : 0);
  g.beginPath(); g.ellipse(0, hy, headR, headR + 4, 0, 0, Math.PI * 2);
  g.fillStyle = skin; g.fill();
  if (inkOutline) { g.strokeStyle = inkCol; g.lineWidth = inkOutline; g.stroke(); }

  // Hair or Beanie
  if (charPreset === 'beanie_artist') {
    g.beginPath(); g.arc(0, hy - headR * 0.45, headR + 2, Math.PI, 0); g.closePath();
    g.fillStyle = accent; g.fill();
    if (inkOutline) { g.strokeStyle = inkCol; g.lineWidth = inkOutline; g.stroke(); }
    boxStroke(-headR - 6, hy - headR * 0.56, (headR + 6) * 2, 26, 12, accent, inkCol, inkOutline);
    for (const ex of [-22, 22]) { g.strokeStyle = '#18181b'; g.lineWidth = 4; g.beginPath(); g.arc(ex, hy + 4, 16, 0, Math.PI * 2); g.stroke(); }
  } else {
    g.beginPath(); g.arc(0, hy - headR * 0.48, headR + 2, Math.PI * 0.96, Math.PI * 2.04); g.closePath();
    g.fillStyle = '#271a14'; g.fill();
  }

  const blink = ((t + 0.8) % 2.6) < 0.12;
  const browLift = beat.expression === 'shocked' ? -7 : (beat.expression === 'curious' ? -4 : -amp * 5);
  seg([-32, hy - 18 + browLift], [-10, hy - 21 + browLift], 6, '#271a14');
  seg([32, hy - 18 + browLift], [10, hy - 21 + browLift], 6, '#271a14');
  for (const ex of [-20, 20]) {
    if (blink) seg([ex - 8, hy + 4], [ex + 8, hy + 4], 4, '#1b1410');
    else circ(ex, hy + 4, 7, '#1b1410');
  }
  if (amp > 0.09) {
    g.beginPath(); g.ellipse(0, hy + 30, 12, 4 + 13 * amp, 0, 0, Math.PI * 2); g.fillStyle = '#7a2a2a'; g.fill();
  } else {
    g.strokeStyle = '#1b1410'; g.lineWidth = 5; g.beginPath(); g.arc(0, hy + 26, 13, 0.2, Math.PI - 0.2); g.stroke();
  }
  g.restore();
  g.restore();
}
"""


def build_animation_html(
    beats_or_spec: dict[str, str] | list[dict[str, Any]],
    duration_s: float,
    *,
    style: str = "flat_vector",
    character_preset: str = "auto",
    character_accent: str = "",
    speech_envelope: list[int] | None = None,
) -> str:
    """Build decoupled theme + custom-character multi-beat 1080x1920 Canvas HTML."""
    norm_style = style if style in ANIMATION_STYLES else "flat_vector"
    eff_char = resolve_character_preset(character_preset, norm_style)
    eff_accent = _clean_accent(character_accent, "#ff5b22")
    dur = max(2.0, round(float(duration_s), 2))
    beats = _normalize_beats(beats_or_spec, dur, norm_style)

    cfg_json = json.dumps(
        {
            "duration": dur,
            "style": norm_style,
            "character": eff_char,
            "accent": eff_accent,
            "beats": beats,
            "envelope": speech_envelope or [],
            "envHz": 20,
        },
        ensure_ascii=False,
    )

    body_js = _theme_stage_js() + _character_rig_js() + r"""
function drawSpeechBubble(cx, cy, text, a, tx) {
  if (a <= 0 || !text) return;
  g.save(); g.globalAlpha = a; g.font = `800 36px ${FONT}`;
  const w = Math.max(155, g.measureText(text).width + 44), h = 68;
  box(cx - w / 2 + 5, cy - h / 2 + 7, w, h, 34, 'rgba(0,0,0,0.18)');
  boxStroke(cx - w / 2, cy - h / 2, w, h, 34, '#ffffff', '#18181b', 4);
  g.fillStyle = '#18181b'; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(text, cx, cy + 2);
  g.restore();
}
window.seek = function (t) {
  g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, W, H);
  const stInfo = activeBeat(t);
  const { beat, idx, total, localT, p } = stInfo;
  const amp = speechAmp(t);
  const styleId = CFG.style || 'flat_vector';
  const charId = CFG.character || 'hoodie_creator';
  const accentCol = CFG.accent || '#ff5b22';

  const camScale = 1.0 + 0.020 * Math.sin(p * Math.PI);
  g.save();
  g.translate(W / 2, H / 2); g.scale(camScale, camScale); g.translate(-W / 2, -H / 2);

  drawStageBackdrop(styleId, beat.scene_bg, beat, idx, total, localT, p, t, accentCol);

  const moveDur = Math.min(0.85, stInfo.dur * 0.42);
  const moveK = ease(clamp(localT / Math.max(0.25, moveDur)));
  const charX = clamp(lerp((beat.char_x_from || 0.27) * W, (beat.char_x_to || 0.29) * W, moveK), 220, W - 220);
  const walking = moveK < 0.96 && Math.abs((beat.char_x_to || 0.29) - (beat.char_x_from || 0.27)) > 0.05;

  const propOnRight = charX <= W * 0.50;
  const propW = 400, propH = 325;
  const propX = propOnRight ? 592 : 88;
  const propY = 670 + Math.sin(t * 2.1) * 5;
  drawDynamicProp(beat.prop_type, propX, propY, propW, propH, t, p, beat.metric_label, styleId, accentCol);

  drawArticulatedHero(charId, styleId, charX, FY + 22, t, beat, amp, walking, localT * 11.5, propX + propW / 2, accentCol);

  const bubA = sstep(0.22, 0.36, p) * (1 - sstep(0.76, 0.90, p));
  drawSpeechBubble(clamp(charX, 200, 880), 590, beat.bubble_text, bubA, charX);
  g.restore();

  const darkBg = isThemeDark(styleId, beat.scene_bg);
  drawBeatHeader(beat, idx, total, localT, p, darkBg, true, accentCol);
  if (idx > 0 && localT < 0.20) {
    g.fillStyle = `rgba(255,255,255,${0.22 * (1 - localT / 0.20)})`;
    g.fillRect(0, 0, W, H);
  }
};
"""
    return _wrap_html_doc("#111318", cfg_json, body_js)


def _wrap_html_doc(bg_hex: str, cfg_json: str, body_js: str) -> str:
    runtime_js = _shared_canvas_runtime_js()
    return f"""<!doctype html>
<html><head><meta charset="utf-8">
<style>
html,body{{margin:0;width:1080px;height:1920px;background:{bg_hex};overflow:hidden}}
canvas{{width:1080px;height:1920px;display:block}}
</style></head><body>
<canvas id="c" width="1080" height="1920"></canvas>
<script>
const CFG = {cfg_json};
window.DURATION = CFG.duration;
{runtime_js}
{body_js}
window.seek(0);
</script></body></html>"""


def _normalize_beats(spec_or_beats: dict[str, str] | list[dict[str, Any]], dur: float, style: str) -> list[dict[str, Any]]:
    if isinstance(spec_or_beats, list):
        return spec_or_beats
    scenes = STYLE_SCENE_MAP.get(style, STYLE_SCENE_MAP["flat_vector"])
    return [{
        "index": 0,
        "start_s": 0.0,
        "end_s": dur,
        "scene_bg": scenes[0],
        "prop_type": spec_or_beats.get("prop_mode") or "growth_chart",
        "action": "point_prop",
        "expression": "happy",
        "char_x_from": 0.27,
        "char_x_to": 0.30,
        "headline": f"{spec_or_beats.get('line1', '')} {spec_or_beats.get('line2', '')}".strip() or "HOW THIS WORKS",
        "sub_label": spec_or_beats.get("answer_pill") or "",
        "bubble_text": spec_or_beats.get("bubble_text") or "Aha!",
        "metric_label": spec_or_beats.get("metric_label") or "Signal",
        "stat_token": spec_or_beats.get("metric_label") or "3x",
    }]


def build_flat_vector_html(s, d, *, speech_envelope=None, character_preset="auto", character_accent=""):
    return build_animation_html(s, d, style="flat_vector", character_preset=character_preset, character_accent=character_accent, speech_envelope=speech_envelope)


def build_stick_figure_html(s, d, *, speech_envelope=None, character_preset="auto", character_accent=""):
    return build_animation_html(s, d, style="stick_figure", character_preset=character_preset, character_accent=character_accent, speech_envelope=speech_envelope)


def build_corkboard_pin_html(s, d, *, speech_envelope=None, character_preset="auto", character_accent=""):
    return build_animation_html(s, d, style="corkboard_pin", character_preset=character_preset, character_accent=character_accent, speech_envelope=speech_envelope)


def build_dark_bento_chibi_html(s, d, *, speech_envelope=None, character_preset="auto", character_accent=""):
    return build_animation_html(s, d, style="dark_bento_chibi", character_preset=character_preset, character_accent=character_accent, speech_envelope=speech_envelope)


def build_paper_doodle_html(s, d, *, speech_envelope=None, character_preset="auto", character_accent=""):
    return build_animation_html(s, d, style="paper_doodle", character_preset=character_preset, character_accent=character_accent, speech_envelope=speech_envelope)


def build_cozy_dialogue_html(s, d, *, speech_envelope=None, character_preset="auto", character_accent=""):
    return build_animation_html(s, d, style="cozy_dialogue", character_preset=character_preset, character_accent=character_accent, speech_envelope=speech_envelope)


def build_brick_world_html(s, d, *, speech_envelope=None, character_preset="auto", character_accent=""):
    return build_animation_html(s, d, style="brick_world", character_preset=character_preset, character_accent=character_accent, speech_envelope=speech_envelope)


def _find_headless_browser() -> str | None:
    candidates = [
        shutil.which("chrome"),
        shutil.which("google-chrome"),
        shutil.which("msedge"),
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ]
    for cand in candidates:
        if cand and Path(cand).exists():
            return str(cand)
    return None


def _render_via_chrome_cdp(
    html_content: str,
    out_mp4: Path,
    duration_s: float,
    *,
    fps: int = 20,
) -> bool:
    browser = _find_headless_browser()
    if not browser:
        return False
    try:
        from websockets.sync.client import connect
    except Exception:
        return False

    html_bytes = html_content.encode("utf-8")

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html_bytes)))
            self.end_headers()
            self.wfile.write(html_bytes)

    class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
        daemon_threads = True

    server = Server(("127.0.0.1", 0), Handler)
    http_port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()

    profile_dir = Path(tempfile.mkdtemp(prefix="kiln_anim_chrome_"))
    chrome_proc = None
    ffmpeg_proc = None
    try:
        chrome_proc = subprocess.Popen(
            [
                browser,
                "--headless=new",
                "--disable-gpu",
                "--no-sandbox",
                "--hide-scrollbars",
                "--remote-debugging-port=0",
                "--force-device-scale-factor=1",
                "--window-size=1080,1920",
                f"--user-data-dir={profile_dir}",
                f"http://127.0.0.1:{http_port}/scene.html",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            **windows_no_window_kwargs(),
        )
        port_file = profile_dir / "DevToolsActivePort"
        deadline = time.monotonic() + 10.0
        cdp_port = 0
        while time.monotonic() < deadline:
            if port_file.is_file():
                lines = port_file.read_text(encoding="utf-8", errors="ignore").splitlines()
                if lines and lines[0].strip().isdigit():
                    cdp_port = int(lines[0].strip())
                    break
            time.sleep(0.12)
        if not cdp_port:
            return False

        ws_url = ""
        list_deadline = time.monotonic() + 8.0
        while time.monotonic() < list_deadline:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{cdp_port}/json/list", timeout=2) as resp:
                    targets = json.loads(resp.read().decode("utf-8"))
                page_target = next((t for t in targets if t.get("type") == "page" and t.get("webSocketDebuggerUrl")), None)
                if page_target:
                    ws_url = str(page_target["webSocketDebuggerUrl"])
                    break
            except Exception:
                time.sleep(0.15)
        if not ws_url:
            return False

        msg_id = 0

        def cdp_call(ws, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
            nonlocal msg_id
            msg_id += 1
            cid = msg_id
            ws.send(json.dumps({"id": cid, "method": method, "params": params or {}}))
            while True:
                raw = ws.recv()
                msg = json.loads(raw)
                if msg.get("id") == cid:
                    if "error" in msg:
                        raise RuntimeError(str(msg["error"]))
                    return msg.get("result") or {}

        with connect(ws_url, max_size=32 * 1024 * 1024) as ws:
            cdp_call(ws, "Page.enable")
            cdp_call(ws, "Runtime.enable")
            cdp_call(ws, "Emulation.setDeviceMetricsOverride", {
                "width": 1080, "height": 1920, "deviceScaleFactor": 1, "mobile": False,
            })
            ready_deadline = time.monotonic() + 8.0
            while time.monotonic() < ready_deadline:
                chk = cdp_call(ws, "Runtime.evaluate", {"expression": "typeof window.seek === 'function'"})
                if chk.get("result", {}).get("value") is True:
                    break
                time.sleep(0.1)

            ffmpeg_proc = subprocess.Popen(
                [
                    "ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-y",
                    "-f", "image2pipe", "-vcodec", "mjpeg", "-r", str(fps), "-i", "-",
                    "-vf", "fps=30,scale=1080:1920",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                    str(out_mp4),
                ],
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                **windows_no_window_kwargs(),
            )
            assert ffmpeg_proc.stdin is not None
            n_frames = max(2, int(round(duration_s * fps)))
            try:
                for idx in range(n_frames):
                    if ffmpeg_proc.poll() is not None:
                        return False
                    t = idx / fps
                    cdp_call(ws, "Runtime.evaluate", {"expression": f"window.seek({t:.4f})"})
                    shot = cdp_call(ws, "Page.captureScreenshot", {"format": "jpeg", "quality": 85})
                    ffmpeg_proc.stdin.write(base64.b64decode(shot["data"]))
                ffmpeg_proc.stdin.close()
            except BrokenPipeError:
                return False
            ffmpeg_proc.wait(timeout=300)
            return ffmpeg_proc.returncode == 0 and out_mp4.is_file() and out_mp4.stat().st_size > 2000
    except Exception as exc:
        logger.warning("Headless Chrome CDP animation render fallback (%s)", type(exc).__name__)
        return False
    finally:
        if ffmpeg_proc is not None and ffmpeg_proc.poll() is None:
            ffmpeg_proc.kill()
        if chrome_proc is not None and chrome_proc.poll() is None:
            chrome_proc.terminate()
            try:
                chrome_proc.wait(timeout=3)
            except Exception:
                chrome_proc.kill()
        server.shutdown()
        server.server_close()
        shutil.rmtree(profile_dir, ignore_errors=True)


def _render_animated_cv2_fallback(
    beats: list[dict[str, Any]],
    style: str,
    character_preset: str,
    out_mp4: Path,
    duration_s: float,
    *,
    speech_envelope: list[int] | None = None,
    fps: int = 15,
) -> Path:
    """Multi-beat deterministic OpenCV fallback covering all 7 visual styles & character presets."""
    w, h = 1080, 1920
    n_frames = max(2, int(round(duration_s * fps)))
    is_stick = resolve_character_preset(character_preset, style) == "stick_hero"
    env = speech_envelope or []

    bg_bgr_map = {
        "office_room": (124, 171, 143),
        "tech_lab": (56, 47, 30),
        "city_street": (170, 215, 254),
        "home_lounge": (211, 230, 245),
        "stage_spotlight": (45, 58, 24),
        "sky_road": (253, 223, 180),
        "office_board": (232, 252, 254),
        "space_night": (38, 21, 13),
        "split_compare": (231, 240, 220),
        "lab_bench": (255, 246, 239),
        "cork_evidence": (41, 72, 108),
        "cork_blueprint": (42, 66, 94),
        "cork_timeline": (48, 82, 122),
        "dark_ember": (10, 24, 48),
        "dark_slate": (20, 15, 12),
        "dark_violet": (42, 18, 36),
        "cream_editorial": (232, 239, 244),
        "cream_grid": (232, 239, 244),
        "cream_warm": (226, 237, 247),
        "amber_lounge": (140, 202, 243),
        "warm_studio": (130, 193, 236),
        "evening_lamp": (82, 155, 217),
        "brick_office": (175, 64, 30),
        "brick_lab": (110, 118, 15),
        "brick_plaza": (216, 78, 29),
        "ember_hook": (12, 14, 18),
        "ember_stat": (12, 14, 18),
        "ember_bars": (12, 14, 18),
        "ember_steps": (12, 14, 18),
        "ember_sources": (12, 14, 18),
        "ember_cta": (12, 14, 18),
    }

    ffmpeg_proc = subprocess.Popen(
        [
            "ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-y",
            "-f", "image2pipe", "-vcodec", "mjpeg", "-r", str(fps), "-i", "-",
            "-vf", "fps=30",
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "22", "-pix_fmt", "yuv420p",
            str(out_mp4),
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        **windows_no_window_kwargs(),
    )
    assert ffmpeg_proc.stdin is not None
    try:
        for i in range(n_frames):
            if ffmpeg_proc.poll() is not None:
                break
            t = i / fps
            beat = beats[-1]
            for b in beats:
                if t <= b["end_s"]:
                    beat = b
                    break
            dur_b = max(0.4, beat["end_s"] - beat["start_s"])
            local_t = max(0.0, t - beat["start_s"])
            p = min(1.0, local_t / dur_b)
            amp = (env[min(len(env) - 1, int(t * 20))] / 100.0) if env else (0.5 + 0.4 * math.sin(t * 10))
            move_k = min(1.0, local_t / max(0.25, min(0.85, dur_b * 0.42)))
            cx = int(w * ((1 - move_k) * beat["char_x_from"] + move_k * beat["char_x_to"]))

            bg_bgr = bg_bgr_map.get(beat["scene_bg"], (124, 171, 143))
            frame = np.full((h, w, 3), bg_bgr, dtype=np.uint8)
            cv2.rectangle(frame, (0, 1360), (w, h), (128, 114, 107) if is_stick else (192, 220, 246), -1)

            prop_x = 592 if cx <= 540 else 88
            cv2.rectangle(frame, (prop_x, 670), (prop_x + 400, 995), (255, 255, 255), -1)
            cv2.rectangle(frame, (prop_x, 670), (prop_x + 400, 995), (28, 23, 22), 6 if is_stick else 2)
            bar_h = int(40 + 160 * p)
            cv2.rectangle(frame, (prop_x + 150, 960 - bar_h), (prop_x + 230, 960), (26, 125, 239), -1)

            head_col = (255, 255, 255) if is_stick else (133, 181, 246)
            cv2.circle(frame, (cx, 835), 58, head_col, -1)
            if is_stick:
                cv2.circle(frame, (cx, 835), 58, (28, 23, 22), 8)
            mouth_r = max(4, int(5 + 13 * amp))
            cv2.circle(frame, (cx, 862), mouth_r, (42, 42, 122), -1)
            cv2.line(frame, (cx, 895), (cx, 1210), (28, 23, 22) if is_stick else (208, 232, 251), 13 if is_stick else 84)
            cv2.line(frame, (cx, 1210), (cx - 46, 1360), (28, 23, 22) if is_stick else (57, 38, 31), 13 if is_stick else 44)
            cv2.line(frame, (cx, 1210), (cx + 46, 1360), (28, 23, 22) if is_stick else (57, 38, 31), 13 if is_stick else 44)

            dark_scene = beat["scene_bg"] in {
                "tech_lab", "stage_spotlight", "space_night",
                "cork_evidence", "cork_blueprint", "cork_timeline",
                "dark_ember", "dark_slate", "dark_violet",
                "brick_office", "brick_lab", "brick_plaza",
                "ember_hook", "ember_stat", "ember_bars", "ember_steps", "ember_sources", "ember_cta",
            }
            txt_col = (255, 255, 255) if dark_scene else (27, 38, 20)
            cv2.putText(frame, beat["headline"][:26], (100, 355), cv2.FONT_HERSHEY_DUPLEX, 1.8, txt_col, 4, cv2.LINE_AA)
            cv2.putText(frame, beat["sub_label"][:44], (100, 425), cv2.FONT_HERSHEY_SIMPLEX, 0.95, txt_col, 2, cv2.LINE_AA)

            ok, enc = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
            if ok:
                try:
                    ffmpeg_proc.stdin.write(enc.tobytes())
                except BrokenPipeError:
                    break
        try:
            ffmpeg_proc.stdin.close()
        except Exception:
            pass
        ffmpeg_proc.wait(timeout=180)
    finally:
        if ffmpeg_proc.poll() is None:
            ffmpeg_proc.kill()
    return out_mp4


def render_animation_backdrop(
    script_text: str,
    title: str = "",
    *,
    style: str = "flat_vector",
    character_preset: str = "auto",
    character_accent: str = "",
    page_handle: str = "",
    duration_s: float = 6.0,
    out_mp4: Path,
    audio_path: Path | None = None,
    aligned_words: list[dict[str, Any]] | None = None,
    allow_browser: bool = True,
) -> tuple[Path, list[dict[str, Any]], bool]:
    """Render a multi-scene 1080x1920 animation backdrop MP4 across all 9 visual styles."""
    norm_style = style if style in ANIMATION_STYLES else "flat_vector"
    eff_char = resolve_character_preset(character_preset, norm_style)
    envelope = compute_speech_envelope(audio_path, duration_s, hz=20)

    if norm_style in {"ember_brief_host", "ember_brief"}:
        from backend.services.ember_brief import build_ember_html, build_ember_spec_from_script, ember_spec_to_sfx_beats

        spec = build_ember_spec_from_script(
            script_text,
            title=title,
            host=(norm_style == "ember_brief_host"),
            page_handle=page_handle,
            accent=_clean_accent(character_accent, "#ff7a1a") if character_accent else "",
            duration_s=duration_s,
        )
        beats = ember_spec_to_sfx_beats(spec)
        html = build_ember_html(spec, speech_envelope=envelope)
    else:
        beats = extract_animation_storyboard(
            script_text,
            title=title,
            style=norm_style,
            aligned_words=aligned_words,
            duration_s=duration_s,
        )
        html = build_animation_html(
            beats,
            duration_s,
            style=norm_style,
            character_preset=eff_char,
            character_accent=character_accent,
            speech_envelope=envelope,
        )

    # Cap Chrome capture fps on long >35s scripts so MJPEG pipe never chokes
    cdp_fps = 15 if duration_s > 35.0 else 20
    used_browser = False
    if allow_browser:
        used_browser = _render_via_chrome_cdp(html, out_mp4, duration_s, fps=cdp_fps)
    if not used_browser:
        _render_animated_cv2_fallback(beats, norm_style, eff_char, out_mp4, duration_s, speech_envelope=envelope, fps=12 if duration_s > 35.0 else 15)
    return out_mp4, beats, used_browser
