"""Script-driven, voice-synced 2D Cartoon animation engine across 7 visual styles."""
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
    "flat_vector": {
        "id": "flat_vector",
        "name": "Flat Vector Room",
        "description": "Multi-scene illustrated rooms, walking hero, voice lip-sync & dynamic props",
    },
    "stick_figure": {
        "id": "stick_figure",
        "name": "Stick Figure Cartoon",
        "description": "Dynamic cartoon scenes, striding stick hero, proof board & comic bubbles",
    },
    "corkboard_pin": {
        "id": "corkboard_pin",
        "name": "Corkboard Detective",
        "description": "Pinned evidence cards, red string links, sweeping magnifying glass & creator avatar",
    },
    "dark_bento_chibi": {
        "id": "dark_bento_chibi",
        "name": "Dark Bento Glow",
        "description": "Moody obsidian bento UI cards, ember highlights & glowing chibi character",
    },
    "paper_doodle": {
        "id": "paper_doodle",
        "name": "Editorial Paper Doodle",
        "description": "Stippled cream paper, bold editorial KPI pills & inked beanie explainer hero",
    },
    "cozy_dialogue": {
        "id": "cozy_dialogue",
        "name": "Cozy Dialogue Studio",
        "description": "Warm sunlit room with animated screen & two reactive characters conversing",
    },
    "brick_world": {
        "id": "brick_world",
        "name": "Toy Brick Office",
        "description": "Studded toy-brick diorama office with striding blocky character & charts",
    },
}

STYLE_SCENE_MAP: dict[str, tuple[str, ...]] = {
    "flat_vector": ("office_room", "tech_lab", "city_street", "home_lounge", "stage_spotlight"),
    "stick_figure": ("sky_road", "office_board", "space_night", "split_compare", "lab_bench"),
    "corkboard_pin": ("cork_evidence", "cork_blueprint", "cork_timeline"),
    "dark_bento_chibi": ("dark_ember", "dark_slate", "dark_violet"),
    "paper_doodle": ("cream_editorial", "cream_grid", "cream_warm"),
    "cozy_dialogue": ("amber_lounge", "news_studio", "evening_lamp"),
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
)
ACTIONS = ("walk_in", "point_prop", "present", "think_scratch", "shock_wince", "celebrate_aha", "type_desk")

_STAGE_TAG_RE = re.compile(r"\[[a-zA-Z0-9 _-]{2,28}\]")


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

    if any(k in low for k in ("ai", "model", "code", "api", "app", "script", "bot", "software", "agent", "data", "server", "python", "local")):
        prop_type = "laptop_code" if idx % 2 == 0 else "brain_bulb"
        metric_label = "Pipeline"
    elif any(k in low for k in ("money", "cost", "price", "dollar", "save", "free", "$", "profit", "revenue", "paid", "budget")):
        prop_type = "money_coins"
        metric_label = _extract_stat_token(beat_text) or "$0 Cost"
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
        metric_label = "Social"
    elif any(k in low for k in ("step", "first", "second", "third", "check", "rule", "list", "guide", "way", "tips")):
        prop_type = "checklist"
        metric_label = "Playbook"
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

    # Keep hero cleanly separated from prop panel (x <= 0.30 or x >= 0.70)
    x_slots = [0.27, 0.72, 0.28, 0.71, 0.27]
    target_x = x_slots[idx % len(x_slots)]
    if abs(target_x - prev_x) < 0.15:
        target_x = 0.72 if prev_x < 0.5 else 0.27
    char_x_from = 0.14 if idx == 0 else prev_x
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
                    # Keep character cleanly outside center overlap band [0.34..0.66]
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
    """Shared speech envelope, active-beat lookup, anatomical IK & dynamic prop JS."""
    return r"""
const W = 1080, H = 1920, cv = document.getElementById('c'), g = cv.getContext('2d');
const FONT = 'Inter, system-ui, sans-serif';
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
  rr(x, y, w, h, r); g.fillStyle = fill; g.fill(); g.strokeStyle = stroke; g.lineWidth = lw; g.stroke();
}
function poly(p, col, rw = 0) {
  g.beginPath(); g.moveTo(p[0][0], p[0][1]);
  for (let i = 1; i < p.length; i++) g.lineTo(p[i][0], p[i][1]);
  g.closePath(); g.fillStyle = col; g.fill();
  if (rw) { g.strokeStyle = col; g.lineWidth = rw; g.lineJoin = 'round'; g.stroke(); }
}
function circ(x, y, r, col) { g.beginPath(); g.arc(x, y, r, 0, Math.PI * 2); g.fillStyle = col; g.fill(); }
function seg(a, b, w, col) {
  g.strokeStyle = col; g.lineWidth = w; g.lineCap = 'round'; g.lineJoin = 'round';
  g.beginPath(); g.moveTo(a[0], a[1]); g.lineTo(b[0], b[1]); g.stroke();
}
// Anatomically natural IK: chooses the elbow candidate that bends downward (larger y)
// so forearms never invert upside-down over shoulders or clip props.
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
function drawDynamicProp(propType, px, py, pw, ph, t, p, label, outlined) {
  g.save();
  if (outlined) {
    boxStroke(px, py, pw, ph, 22, '#ffffff', '#16171c', 8);
  } else {
    box(px + 8, py + 10, pw, ph, 22, 'rgba(20,38,27,0.16)');
    box(px, py, pw, ph, 22, '#fbf3e4');
  }
  const ink = outlined ? '#16171c' : '#14261b';
  g.fillStyle = ink; g.font = `900 26px ${FONT}`; g.textAlign = 'left'; g.textBaseline = 'alphabetic';
  g.fillText(label || 'SIGNAL', px + 24, py + 44);
  const x0 = px + 28, y0 = py + 68, cw = pw - 56, ch = ph - 96;
  const animP = ease(clamp(p / 0.72));

  if (propType === 'bar_compare' || propType === 'split_vs') {
    seg([x0, y0 + ch], [x0 + cw, y0 + ch], 5, ink);
    const cols = ['#ef4444', '#f59e0b', '#10b981', '#2563eb'];
    const heights = [0.35, 0.55, 0.78, 0.96];
    const bw = (cw - 54) / 4;
    for (let i = 0; i < 4; i++) {
      const bh = ch * 0.85 * heights[i] * clamp((animP - i * 0.1) / 0.45);
      if (bh > 4) box(x0 + 14 + i * (bw + 12), y0 + ch - bh, bw, bh, 8, cols[i]);
    }
  } else if (propType === 'clock_timer') {
    const cx = px + pw / 2, cy = y0 + ch / 2, r = Math.min(cw, ch) * 0.44;
    circ(cx, cy, r, outlined ? '#e0f2fe' : '#2f5a3b');
    circ(cx, cy, r * 0.84, '#ffffff');
    for (let i = 0; i < 12; i++) {
      const a = i / 12 * Math.PI * 2;
      seg([cx + Math.cos(a) * r * 0.65, cy + Math.sin(a) * r * 0.65], [cx + Math.cos(a) * r * 0.76, cy + Math.sin(a) * r * 0.76], 4, ink);
    }
    const a1 = -1.57 + p * Math.PI * 1.4, a2 = -1.57 + t * 2.4;
    seg([cx, cy], [cx + Math.cos(a1) * r * 0.48, cy + Math.sin(a1) * r * 0.48], 8, ink);
    seg([cx, cy], [cx + Math.cos(a2) * r * 0.70, cy + Math.sin(a2) * r * 0.70], 5, '#ef7d1a');
    circ(cx, cy, 8, '#ef7d1a');
  } else if (propType === 'laptop_code') {
    box(x0, y0, cw, ch, 14, '#1e293b');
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
    box(phoneX + 18, popY, phoneW - 36, 52, 10, '#ff5b22');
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
      if (done) seg([x0 + 16, ry + 18], [x0 + 24, ry + 25], 5, '#ffffff'), seg([x0 + 24, ry + 25], [x0 + 36, ry + 10], 5, '#ffffff');
      box(x0 + 56, ry + 10, cw - 72, 14, 7, done ? ink : '#94a3b8');
    }
  } else {
    seg([x0, y0], [x0, y0 + ch], 5, ink);
    seg([x0, y0 + ch], [x0 + cw, y0 + ch], 5, ink);
    g.strokeStyle = '#2a9a8f'; g.lineWidth = 8; g.lineCap = 'round'; g.beginPath();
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
function drawBeatHeader(beat, idx, total, localT, p, darkBg, outlinedPill) {
  const headline = beat.headline || 'KEY INSIGHT';
  const sub = beat.sub_label || '';
  const pillAlpha = sstep(0.08, 0.28, localT);
  const slideUp = (1 - sstep(0.0, 0.28, localT)) * 20;

  const dotW = Math.min(72, Math.floor(680 / Math.max(1, total)) - 10);
  const startX = W / 2 - ((dotW + 10) * total - 10) / 2;
  for (let i = 0; i < total; i++) {
    const emptyCol = darkBg ? 'rgba(255,255,255,0.28)' : 'rgba(22,23,28,0.18)';
    const fill = i < idx ? '#ff5b22' : (i === idx ? '#ffffff' : emptyCol);
    box(startX + i * (dotW + 10), 258, dotW, 10, 5, fill);
    if (i === idx) box(startX + i * (dotW + 10), 258, Math.max(8, dotW * p), 10, 5, '#ff5b22');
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
    if (outlinedPill) { rr(W / 2 - pw / 2, py - 30, pw, 60, 30); g.strokeStyle = darkBg ? '#fb923c' : '#16171c'; g.lineWidth = 4; g.stroke(); }
    g.fillStyle = darkBg ? '#fde68a' : '#2f5a3b';
    g.textBaseline = 'middle';
    g.fillText(sub, W / 2, py + 2);
  }
  g.restore();
}
"""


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


def build_flat_vector_html(
    spec_or_beats: dict[str, str] | list[dict[str, Any]],
    duration_s: float,
    *,
    speech_envelope: list[int] | None = None,
) -> str:
    """Flat-vector multi-scene explainer with anatomically grounded downward IK & floor caption band."""
    dur = max(2.0, round(float(duration_s), 2))
    beats = _normalize_beats(spec_or_beats, dur, "flat_vector")
    cfg_json = json.dumps({"duration": dur, "beats": beats, "envelope": speech_envelope or [], "envHz": 20}, ensure_ascii=False)
    body_js = r"""
const C = {
  wall: '#8fab7c', skirt: '#e6c6a2', floor: '#f6dcc0', ink: '#14261b', green: '#2f5a3b', green2: '#3f6b47',
  wood: '#c97a35', woodT: '#dc8f45', woodD: '#a85c24', cream: '#fbf3e4', skin: '#f6b585', skinD: '#e79f6c', hair: '#3a2318',
  shirt: '#fbe8d0', shirtD: '#ecd2b4', tie: '#b81d24', pants: '#1f2639', leaf: '#3d7a3a', leaf2: '#5c9a45', pot: '#e07b45'
};
const FY = 1360; // Keeps floor at 1360 so y=1440..1680 captions never cross character/props!
function leaf(x, y, len, wd, rot, c1, c2) {
  g.save(); g.translate(x, y); g.rotate(rot);
  g.beginPath(); g.moveTo(0, 0); g.bezierCurveTo(wd, -len * .3, wd * .8, -len * .8, 0, -len);
  g.bezierCurveTo(-wd * .8, -len * .8, -wd, -len * .3, 0, 0); g.fillStyle = c1; g.fill();
  g.beginPath(); g.moveTo(0, 0); g.bezierCurveTo(wd, -len * .3, wd * .8, -len * .8, 0, -len); g.closePath(); g.fillStyle = c2; g.fill();
  g.restore();
}
function drawFlatSceneBg(sceneBg, t, p) {
  if (sceneBg === 'tech_lab') {
    g.fillStyle = '#1e2f38'; g.fillRect(0, 0, W, FY);
    g.fillStyle = '#2d4450'; g.fillRect(0, FY, W, H - FY);
    g.fillStyle = '#3c5a68'; g.fillRect(0, FY, W, 14);
    box(76, 620, 180, 560, 14, '#132028');
    for (let i = 0; i < 5; i++) {
      box(96, 650 + i * 102, 140, 68, 8, '#1e323d');
      circ(120, 684 + i * 102, 8, Math.sin(t * 4 + i * 1.3) > 0 ? '#4ade80' : '#38bdf8');
      circ(146, 684 + i * 102, 8, '#facc15');
    }
    for (let x = 0; x < W; x += 90) seg([x, 0], [x, FY], 2, 'rgba(56,189,248,0.10)');
  } else if (sceneBg === 'city_street') {
    const sg = g.createLinearGradient(0, 0, 0, FY);
    sg.addColorStop(0, '#fed7aa'); sg.addColorStop(1, '#fef3c7');
    g.fillStyle = sg; g.fillRect(0, 0, W, FY);
    circ(860, 650 + 50 * p, 58, '#fde047');
    const pan = -t * 16, bCols = ['#d4c2a8', '#c3af93', '#b39d80'];
    for (let i = 0; i < 7; i++) {
      const bx = ((i * 195 + pan) % (W + 240) + W + 240) % (W + 240) - 180;
      const bh = 280 + (i % 3) * 120;
      box(bx, FY - bh, 155, bh, 6, bCols[i % 3]);
    }
    g.fillStyle = '#9ca3af'; g.fillRect(0, FY, W, H - FY);
    g.fillStyle = '#d1d5db'; g.fillRect(0, FY, W, 20);
  } else if (sceneBg === 'home_lounge') {
    g.fillStyle = '#f5e6d3'; g.fillRect(0, 0, W, FY);
    g.fillStyle = '#d9b99b'; g.fillRect(0, FY, W, H - FY);
    g.fillStyle = '#c49b76'; g.fillRect(0, FY, W, 14);
    box(80, 620, 220, 280, 12, '#a85c24'); box(94, 634, 192, 252, 6, '#e7c9a9');
    box(104, 715, 172, 10, 4, '#8a4a1c'); box(104, 805, 172, 10, 4, '#8a4a1c');
    circ(920, 680, 80, 'rgba(253,224,71,0.25)');
    seg([920, 680], [920, FY], 14, '#5c4033');
    poly([[865, 690], [975, 690], [950, 615], [890, 615]], '#ef7d1a');
  } else if (sceneBg === 'stage_spotlight') {
    g.fillStyle = '#183a2d'; g.fillRect(0, 0, W, FY);
    g.fillStyle = '#244e3d'; g.fillRect(0, FY, W, H - FY);
    g.fillStyle = '#386f58'; g.fillRect(0, FY, W, 14);
    poly([[180, 0], [420, 0], [740, FY], [340, FY]], 'rgba(253,235,200,0.08)');
    poly([[700, 0], [940, 0], [840, FY], [440, FY]], 'rgba(253,235,200,0.06)');
  } else {
    g.fillStyle = C.wall; g.fillRect(0, 0, W, FY);
    g.fillStyle = C.floor; g.fillRect(0, FY, W, H - FY);
    g.fillStyle = C.skirt; g.fillRect(0, FY, W, 14);
    const arch = (i) => { g.beginPath(); g.moveTo(85 + i, 1080); g.lineTo(85 + i, 760); g.arc(215, 760, 130 - i, Math.PI, 0); g.lineTo(345 - i, 1080); g.closePath(); };
    arch(0); g.fillStyle = C.green2; g.fill();
    arch(20); g.save(); g.clip();
    g.fillStyle = '#fde0b0'; g.fillRect(85, 600, 260, 480);
    circ(215, 700 + 90 * p, 40, '#fdebc8');
    g.restore();
    box(210, 630, 10, 450, 0, C.green2); box(105, 810, 220, 10, 0, C.green2);
    for (const [r, l] of [[-0.5, 145], [-0.15, 180], [0.25, 160]]) leaf(125, 1260, l, 38, r + 0.04 * Math.sin(t * 1.6 + r * 3), C.leaf2, C.leaf);
    poly([[88, 1250], [162, 1250], [150, 1340], [100, 1340]], C.pot, 10);
  }
}
function arm(S, H, E) {
  const f = [E[0] + (H[0] - E[0]) * .45, E[1] + (H[1] - E[1]) * .45], f2 = [E[0] + (H[0] - E[0]) * .52, E[1] + (H[1] - E[1]) * .52];
  seg(E, H, 38, C.skin); seg(E, f, 50, C.shirt); seg(f, f2, 56, C.shirtD); seg(S, E, 54, C.shirt); circ(H[0], H[1], 24, C.skin);
}
function drawFlatHero(x, fy, t, beat, amp, walking, walkPhase, propX) {
  g.save(); g.translate(x, fy);
  const dir = propX >= x ? 1 : -1;
  g.beginPath(); g.ellipse(0, 6, 150, 20, 0, 0, 6.2832); g.fillStyle = 'rgba(20,38,27,0.22)'; g.fill();

  const strL = walking ? Math.sin(walkPhase) * 52 : 0;
  const strR = walking ? -Math.sin(walkPhase) * 52 : 0;
  const liftL = walking ? Math.max(0, Math.cos(walkPhase)) * 28 : 0;
  const liftR = walking ? Math.max(0, -Math.cos(walkPhase)) * 28 : 0;
  seg([-42, -260], [-48 + strL, -30 - liftL], 54, C.pants);
  seg([42, -260], [48 + strR, -30 - liftR], 54, C.pants);
  box(-84 + strL, -34 - liftL, 74, 34, 17, '#1a1a1a');
  box(10 + strR, -34 - liftR, 74, 34, 17, '#1a1a1a');

  const br = 2.5 * Math.sin(t * 2.4) + (walking ? Math.abs(Math.sin(walkPhase)) * 8 : 0) - amp * 5;
  const sw = 3 * Math.sin(t * 1.4) + dir * 3 * amp;
  g.translate(sw, br);

  // Shirt torso & red tie
  poly([[-92, -515], [92, -515], [88, -255], [-88, -255]], C.shirt, 22);
  poly([[48, -505], [92, -515], [88, -255], [58, -255]], C.shirtD, 6);
  box(-90, -274, 180, 22, 6, '#15171c'); box(-12, -272, 24, 18, 4, '#8b8f98');
  box(-22, -562, 44, 62, 12, C.skinD);
  poly([[-11, -482], [11, -482], [20, -328], [0, -306], [-20, -328]], C.tie, 4);
  poly([[-14, -512], [14, -512], [11, -480], [-11, -480]], C.tie, 4);

  // Anatomically grounded hands/arms (elbows bend cleanly downward via ikNatural)
  const Sl = [-92, -492], Sr = [92, -492], L = 126;
  let hl = [-122, -280], hr = [122, -280];
  if (walking) {
    hl = [-126 + Math.sin(walkPhase) * 38, -295];
    hr = [126 - Math.sin(walkPhase) * 38, -295];
  } else if (beat.action === 'celebrate_aha') {
    hl = [-172, -625 + 16 * Math.sin(t * 6)];
    hr = [172, -625 + 16 * Math.cos(t * 6)];
  } else if (beat.action === 'think_scratch') {
    hl = [-118, -285];
    hr = [132, -525 + 6 * Math.sin(t * 4)];
  } else if (beat.action === 'shock_wince') {
    // Open startled hands beside shoulders/cheeks — zero overlap over face!
    hl = [-156, -545 + 8 * Math.sin(t * 10)];
    hr = [156, -545 + 8 * Math.cos(t * 10)];
  } else {
    const bounce = amp * 22;
    if (dir > 0) {
      hl = [-116, -285 - bounce * 0.3];
      hr = [196, -445 - bounce];
    } else {
      hl = [-196, -445 - bounce];
      hr = [116, -285 - bounce * 0.3];
    }
  }
  arm(Sl, hl, ikNatural(Sl[0], Sl[1], hl[0], hl[1], L, -1));
  arm(Sr, hr, ikNatural(Sr[0], Sr[1], hr[0], hr[1], L, 1));

  // Head drawn AFTER arms so face is always crystal clear
  const nod = (amp * 0.07 * Math.sin(t * 8)) + (beat.expression === 'curious' ? 0.07 : 0);
  g.save(); g.translate(0, -552); g.rotate(nod);
  circ(-52, -60, 14, C.skin); circ(52, -60, 14, C.skin);
  g.beginPath(); g.ellipse(0, -64, 52, 58, 0, 0, 6.2832); g.fillStyle = C.skin; g.fill();
  for (const [hx, hy, hr2] of [[-42, -100, 25], [-14, -118, 30], [20, -120, 30], [44, -98, 25], [-52, -84, 19], [52, -84, 19]]) circ(hx, hy, hr2, C.hair);
  g.beginPath(); g.ellipse(0, -112, 50, 20, 0, 0, 6.2832); g.fillStyle = C.hair; g.fill();

  const blink = ((t + 0.9) % 2.5) < 0.12 ? 1 : 0;
  const browLift = beat.expression === 'shocked' ? -7 : (beat.expression === 'curious' ? -4 : -amp * 5);
  seg([-34, -80 + browLift], [-9, -84 + browLift], 7, C.hair);
  seg([34, -80 + browLift], [9, -84 + browLift], 7, C.hair);
  for (const ex of [-20, 20]) {
    g.beginPath(); g.ellipse(ex, -56, 7, 9, 0, 0, 6.2832); g.fillStyle = '#1b1410'; g.fill();
    if (blink) { g.fillStyle = C.skin; g.fillRect(ex - 9, -68, 18, 20); }
  }
  if (beat.expression === 'shocked' && amp < 0.15) {
    g.beginPath(); g.ellipse(0, -24, 11, 14, 0, 0, 6.2832); g.fillStyle = '#7a2a2a'; g.fill();
  } else if (amp > 0.09) {
    const mh = 5 + 15 * amp, mw = 11 + 5 * Math.abs(Math.cos(t * 14));
    g.beginPath(); g.ellipse(0, -26, mw, mh, 0, 0, 6.2832); g.fillStyle = '#7a2a2a'; g.fill();
    g.beginPath(); g.ellipse(0, -21, mw * 0.65, mh * 0.45, 0, 0, 6.2832); g.fillStyle = '#d9636b'; g.fill();
  } else {
    g.strokeStyle = C.ink; g.lineWidth = 5; g.lineCap = 'round'; g.beginPath();
    g.moveTo(-14, -28); g.quadraticCurveTo(0, -15, 14, -28); g.stroke();
  }
  g.restore();
  g.restore();
}
function drawFlatBubble(cx, cy, text, a, tx) {
  if (a <= 0 || !text) return;
  g.save(); g.globalAlpha = a; g.font = `800 38px ${FONT}`;
  const w = Math.max(160, g.measureText(text).width + 48), h = 72;
  box(cx - w / 2 + 5, cy - h / 2 + 7, w, h, 36, 'rgba(20,38,27,0.18)');
  box(cx - w / 2, cy - h / 2, w, h, 36, '#ffffff');
  poly([[cx - 12, cy + h / 2 - 4], [tx, cy + h / 2 + 22], [cx + 12, cy + h / 2 - 4]], '#ffffff', 5);
  g.fillStyle = C.ink; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(text, cx, cy + 2);
  g.restore();
}
window.seek = function (t) {
  g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, W, H);
  const stInfo = activeBeat(t);
  const { beat, idx, total, localT, p } = stInfo;
  const amp = speechAmp(t);

  const camScale = 1.0 + 0.022 * Math.sin(p * Math.PI);
  g.save();
  g.translate(W / 2, H / 2); g.scale(camScale, camScale); g.translate(-W / 2, -H / 2);

  drawFlatSceneBg(beat.scene_bg, t, p);

  const moveDur = Math.min(0.85, stInfo.dur * 0.42);
  const moveK = ease(clamp(localT / Math.max(0.25, moveDur)));
  const charX = lerp((beat.char_x_from || 0.27) * W, (beat.char_x_to || 0.29) * W, moveK);
  const walking = moveK < 0.96 && Math.abs((beat.char_x_to || 0.29) - (beat.char_x_from || 0.27)) > 0.05;

  const propOnRight = charX <= W * 0.50;
  const propW = 395, propH = 320;
  const propX = propOnRight ? 595 : 90;
  const propY = 670 + Math.sin(t * 2.1) * 5;
  drawDynamicProp(beat.prop_type, propX, propY, propW, propH, t, p, beat.metric_label, false);

  drawFlatHero(charX, FY + 24, t, beat, amp, walking, localT * 11.5, propX + propW / 2);

  const sway = Math.sin(t * 1.4) * 0.035;
  leaf(-12, 1935, 250, 74, 0.5 + sway, C.leaf, '#2f6a34');
  leaf(1092, 1935, 260, 74, -0.52 - sway, C.leaf, '#2f6a34');

  const bubA = sstep(0.22, 0.36, p) * (1 - sstep(0.76, 0.90, p));
  drawFlatBubble(clamp(charX, 200, 880), 595, beat.bubble_text, bubA, charX);
  g.restore();

  const darkBg = beat.scene_bg === 'tech_lab' || beat.scene_bg === 'stage_spotlight';
  drawBeatHeader(beat, idx, total, localT, p, darkBg, false);
  if (idx > 0 && localT < 0.20) {
    g.fillStyle = `rgba(255,255,255,${0.25 * (1 - localT / 0.20)})`;
    g.fillRect(0, 0, W, H);
  }
};
"""
    return _wrap_html_doc("#16231b", cfg_json, body_js)


def build_stick_figure_html(
    spec_or_beats: dict[str, str] | list[dict[str, Any]],
    duration_s: float,
    *,
    speech_envelope: list[int] | None = None,
) -> str:
    """Stick-figure multi-scene explainer with downward elbow IK & floor caption clearance."""
    dur = max(2.0, round(float(duration_s), 2))
    beats = _normalize_beats(spec_or_beats, dur, "stick_figure")
    cfg_json = json.dumps({"duration": dur, "beats": beats, "envelope": speech_envelope or [], "envHz": 20}, ensure_ascii=False)
    body_js = r"""
const INK = '#16171c', LW = 13, FY = 1360;
function line(pts, w = LW, col = INK) {
  g.strokeStyle = col; g.lineWidth = w; g.lineCap = 'round'; g.lineJoin = 'round';
  g.beginPath(); g.moveTo(pts[0][0], pts[0][1]);
  for (let i = 1; i < pts.length; i++) g.lineTo(pts[i][0], pts[i][1]);
  g.stroke();
}
function cloud(x, y, s) {
  g.save(); g.translate(x, y); g.scale(s, s);
  g.fillStyle = '#ffffff'; g.strokeStyle = INK; g.lineWidth = 7 / s * 0.9; g.lineJoin = 'round';
  g.beginPath(); g.moveTo(-78, 30); g.arc(-50, 6, 28, Math.PI * 0.62, Math.PI * 1.45);
  g.arc(-8, -14, 40, Math.PI * 1.08, Math.PI * 1.88); g.arc(46, 6, 30, Math.PI * 1.32, Math.PI * 0.42);
  g.lineTo(-58, 34); g.quadraticCurveTo(-80, 34, -78, 30); g.closePath(); g.fill(); g.stroke();
  g.restore();
}
function drawStickBg(sceneBg, t) {
  if (sceneBg === 'space_night') {
    const gr = g.createLinearGradient(0, 0, 0, FY);
    gr.addColorStop(0, '#0f172a'); gr.addColorStop(1, '#312e81');
    g.fillStyle = gr; g.fillRect(0, 0, W, FY);
    for (let i = 0; i < 22; i++) circ((i * 173 + 47) % W, 80 + (i * 197) % 1150, Math.max(1.5, 2.5 + 2 * Math.sin(t * 3 + i)), '#fef08a');
    circ(880, 610, 52, '#fde68a');
    g.fillStyle = '#475569'; g.fillRect(0, FY, W, H - FY);
    line([[0, FY], [W, FY]], 8, INK);
  } else if (sceneBg === 'office_board') {
    g.fillStyle = '#fefce8'; g.fillRect(0, 0, W, FY);
    boxStroke(85, 620, 210, 240, 16, '#bae6fd', INK, 7);
    line([[190, 620], [190, 860]], 6); line([[85, 740], [295, 740]], 6);
    g.fillStyle = '#e5e7eb'; g.fillRect(0, FY, W, H - FY);
    line([[0, FY], [W, FY]], 8, INK);
  } else if (sceneBg === 'split_compare') {
    g.fillStyle = '#fee2e2'; g.fillRect(0, 0, W / 2, FY);
    g.fillStyle = '#dcfce7'; g.fillRect(W / 2, 0, W / 2, FY);
    line([[W / 2, 520], [W / 2, FY]], 8, INK);
    g.fillStyle = '#d1d5db'; g.fillRect(0, FY, W, H - FY);
    line([[0, FY], [W, FY]], 8, INK);
  } else if (sceneBg === 'lab_bench') {
    g.fillStyle = '#e0e7ff'; g.fillRect(0, 0, W, FY);
    for (let y = 560; y < FY; y += 80) line([[0, y], [W, y]], 2, 'rgba(30,41,59,0.09)');
    g.fillStyle = '#94a3b8'; g.fillRect(0, FY, W, H - FY);
    line([[0, FY], [W, FY]], 8, INK);
  } else {
    const gr = g.createLinearGradient(0, 0, 0, FY);
    gr.addColorStop(0, '#8fcffd'); gr.addColorStop(0.55, '#b4e0fb'); gr.addColorStop(1, '#e3f5fd');
    g.fillStyle = gr; g.fillRect(0, 0, W, FY);
    for (const [cx, cy, sc, vel] of [[160, 600, 0.9, 38], [620, 640, 0.8, 28], [920, 580, 0.85, 44]]) {
      cloud(((cx + vel * t + 140) % (W + 280)) - 140, cy, sc);
    }
    g.fillStyle = '#d1d5db'; g.fillRect(0, FY, W, 24);
    line([[0, FY], [W, FY]], 8, INK); line([[0, FY + 24], [W, FY + 24]], 6, INK);
    g.fillStyle = '#6b7280'; g.fillRect(0, FY + 24, W, H - FY - 24);
    g.fillStyle = '#ffffff';
    for (let i = -1; i < 6; i++) {
      const rx = ((i * 240 - t * 90) % 1440 + 1440) % 1440 - 160;
      rr(rx, FY + 140, 110, 18, 8); g.fill();
    }
  }
}
function stickArm(S, H, sideOut) {
  const E = ikNatural(S[0], S[1], H[0], H[1], 122, sideOut);
  line([S, E, H], LW);
}
function drawStickHero(fx, t, beat, amp, walking, walkPhase, propX) {
  const sway = Math.sin(t * 2.2) * 4;
  const dir = propX >= fx ? 1 : -1;
  const bounce = walking ? Math.abs(Math.sin(walkPhase)) * 12 : amp * 7;
  const hip = [fx, FY - 230 - bounce], neck = [fx + sway, FY - 410 - bounce], headC = [fx + sway, FY - 480 - bounce];

  g.fillStyle = 'rgba(22,23,28,0.16)'; g.beginPath(); g.ellipse(fx, FY + 6, 105, 14, 0, 0, Math.PI * 2); g.fill();

  const strL = walking ? Math.sin(walkPhase) * 58 : -48;
  const strR = walking ? -Math.sin(walkPhase) * 58 : 48;
  const liftL = walking ? Math.max(0, Math.cos(walkPhase)) * 28 : 0;
  const liftR = walking ? Math.max(0, -Math.cos(walkPhase)) * 28 : 0;
  const kL = ikNatural(hip[0], hip[1], fx + strL, FY - liftL, 128, -1);
  const kR = ikNatural(hip[0], hip[1], fx + strR, FY - liftR, 128, 1);
  line([hip, kL, [fx + strL, FY - liftL]], LW);
  line([hip, kR, [fx + strR, FY - liftR]], LW);
  line([hip, neck], LW + 2);

  let lHand = [fx - 86, hip[1] + 10], rHand = [fx + 86, hip[1] + 10];
  if (walking) {
    lHand = [fx - 76 + Math.sin(walkPhase) * 44, hip[1] - 12];
    rHand = [fx + 76 - Math.sin(walkPhase) * 44, hip[1] - 12];
  } else if (beat.action === 'celebrate_aha') {
    lHand = [fx - 135, neck[1] - 140 + 16 * Math.sin(t * 7)];
    rHand = [fx + 135, neck[1] - 140 + 16 * Math.cos(t * 7)];
  } else if (beat.action === 'think_scratch') {
    lHand = [fx - 82, hip[1]];
    rHand = [headC[0] + 76, headC[1] + 24];
  } else if (beat.action === 'shock_wince') {
    lHand = [headC[0] - 108, headC[1] - 6];
    rHand = [headC[0] + 108, headC[1] - 6];
  } else {
    const pBounce = amp * 22;
    if (dir > 0) {
      lHand = [fx - 86, hip[1] + 8];
      rHand = [fx + 190, neck[1] - 18 - pBounce];
    } else {
      lHand = [fx - 190, neck[1] - 18 - pBounce];
      rHand = [fx + 86, hip[1] + 8];
    }
  }
  stickArm([neck[0], neck[1] + 20], lHand, -1);
  stickArm([neck[0], neck[1] + 20], rHand, 1);

  g.fillStyle = '#ffffff'; g.strokeStyle = INK; g.lineWidth = 9;
  g.beginPath(); g.arc(headC[0], headC[1], 62, 0, Math.PI * 2); g.fill(); g.stroke();
  g.fillStyle = '#e0393e'; g.strokeStyle = INK; g.lineWidth = 7;
  g.beginPath(); g.arc(headC[0], headC[1] - 20, 60, Math.PI, 0); g.closePath(); g.fill(); g.stroke();
  rr(dir > 0 ? headC[0] - 60 : headC[0] - 90, headC[1] - 28, 150, 14, 7); g.fill(); g.stroke();

  const blink = ((t + 0.7) % 2.8) < 0.12;
  g.fillStyle = INK;
  for (const ex of [-20, 22]) {
    if (blink) line([[headC[0] + ex - 8, headC[1] - 2], [headC[0] + ex + 8, headC[1] - 2]], 5);
    else { g.beginPath(); g.arc(headC[0] + ex, headC[1] - 2, 7, 0, Math.PI * 2); g.fill(); }
  }
  g.strokeStyle = INK; g.lineWidth = 6; g.beginPath();
  if (beat.expression === 'shocked' && amp < 0.15) {
    g.ellipse(headC[0] + 2, headC[1] + 25, 11, 14, 0, 0, Math.PI * 2); g.fill();
  } else if (amp > 0.09) {
    g.ellipse(headC[0] + 2, headC[1] + 24, 12 + 4 * Math.cos(t * 14), 5 + 14 * amp, 0, 0, Math.PI * 2); g.fill();
  } else {
    g.arc(headC[0] + 2, headC[1] + 18, 16, 0.2, Math.PI - 0.2); g.stroke();
  }
}
function drawStickBubble(cx, by, text, a) {
  if (a <= 0 || !text) return;
  g.save(); g.globalAlpha = a; g.font = `800 38px ${FONT}`;
  const tw = g.measureText(text).width, w = Math.max(160, tw + 50), h = 74;
  const x = cx - w / 2, y = by - h;
  boxStroke(x, y, w, h, h / 2, '#ffffff', INK, 7);
  g.beginPath(); g.moveTo(cx - 12, y + h - 3); g.lineTo(cx, y + h + 20); g.lineTo(cx + 12, y + h - 3);
  g.fillStyle = '#ffffff'; g.fill(); g.strokeStyle = INK; g.lineWidth = 7; g.stroke();
  g.fillStyle = '#ffffff'; g.fillRect(cx - 10, y + h - 9, 20, 8);
  g.fillStyle = INK; g.textAlign = 'center'; g.textBaseline = 'middle';
  g.fillText(text, cx, y + h / 2 + 2);
  g.restore();
}
window.seek = function (t) {
  g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, W, H);
  const stInfo = activeBeat(t);
  const { beat, idx, total, localT, p } = stInfo;
  const amp = speechAmp(t);

  const camScale = 1.0 + 0.022 * Math.sin(p * Math.PI);
  g.save();
  g.translate(W / 2, H / 2); g.scale(camScale, camScale); g.translate(-W / 2, -H / 2);

  drawStickBg(beat.scene_bg, t);

  const moveDur = Math.min(0.85, stInfo.dur * 0.42);
  const moveK = ease(clamp(localT / Math.max(0.25, moveDur)));
  const charX = lerp((beat.char_x_from || 0.27) * W, (beat.char_x_to || 0.29) * W, moveK);
  const walking = moveK < 0.96 && Math.abs((beat.char_x_to || 0.29) - (beat.char_x_from || 0.27)) > 0.05;

  const propOnRight = charX <= W * 0.50;
  const propW = 395, propH = 320;
  const propX = propOnRight ? 595 : 90;
  const propY = 670;
  drawDynamicProp(beat.prop_type, propX, propY, propW, propH, t, p, beat.metric_label, true);

  const arrowP = clamp((localT - 0.12) / 0.35);
  if (arrowP > 0 && !walking) {
    g.save(); g.strokeStyle = '#e0393e'; g.lineWidth = 7; g.setLineDash([14, 12]); g.lineCap = 'round';
    const ax0 = propOnRight ? charX + 100 : charX - 100;
    const ax1 = propOnRight ? propX - 16 : propX + propW + 16;
    g.beginPath(); g.moveTo(ax0, 905); g.quadraticCurveTo((ax0 + ax1) / 2, 835, lerp(ax0, ax1, arrowP), lerp(905, 830, arrowP)); g.stroke();
    g.restore();
  }

  drawStickHero(charX, t, beat, amp, walking, localT * 11.5, propX + propW / 2);

  const bubA = sstep(0.22, 0.36, p) * (1 - sstep(0.76, 0.90, p));
  drawStickBubble(clamp(charX, 200, 880), 750, beat.bubble_text, bubA);
  g.restore();

  const darkBg = beat.scene_bg === 'space_night';
  drawBeatHeader(beat, idx, total, localT, p, darkBg, true);
  if (idx > 0 && localT < 0.20) {
    g.fillStyle = `rgba(255,255,255,${0.25 * (1 - localT / 0.20)})`;
    g.fillRect(0, 0, W, H);
  }
};
"""
    return _wrap_html_doc("#a9dcfc", cfg_json, body_js)


def build_corkboard_pin_html(
    spec_or_beats: dict[str, str] | list[dict[str, Any]],
    duration_s: float,
    *,
    speech_envelope: list[int] | None = None,
) -> str:
    """Reference Images 4 & 9: Pinned polaroid evidence corkboard + red string + magnifying glass + beanie creator."""
    dur = max(2.0, round(float(duration_s), 2))
    beats = _normalize_beats(spec_or_beats, dur, "corkboard_pin")
    cfg_json = json.dumps({"duration": dur, "beats": beats, "envelope": speech_envelope or [], "envHz": 20}, ensure_ascii=False)
    body_js = r"""
const PIN_SLOTS = [
  { x: 115, y: 525, rot: -0.07, pin: '#cbd5e1', tag: 'Signal 01' },
  { x: 405, y: 500, rot: 0.04, pin: '#dc2626', tag: 'Evidence' },
  { x: 695, y: 530, rot: 0.08, pin: '#f59e0b', tag: 'Proof' },
  { x: 105, y: 920, rot: -0.04, pin: '#2563eb', tag: 'Data' },
  { x: 695, y: 890, rot: 0.05, pin: '#dc2626', tag: 'Result' },
];
function drawCorkBg(sceneBg) {
  const base = sceneBg === 'cork_blueprint' ? '#6d4c31' : (sceneBg === 'cork_timeline' ? '#845934' : '#785130');
  g.fillStyle = base; g.fillRect(0, 0, W, H);
  // Seeded cork texture speckles (deterministic, zero Math.random)
  for (let i = 0; i < 240; i++) {
    const sx = (i * 197 + 31) % W, sy = (i * 313 + 79) % H;
    circ(sx, sy, (i % 3) + 1.5, i % 2 ? 'rgba(255,228,196,0.09)' : 'rgba(30,16,6,0.12)');
  }
}
function drawYarnAndPins(beats, activeIdx) {
  // Connect active card to center exhibit + neighbors with red yarn
  g.save();
  g.strokeStyle = '#b91c1c'; g.lineWidth = 4.5;
  for (let i = 0; i < PIN_SLOTS.length - 1; i++) {
    const a = PIN_SLOTS[i], b = PIN_SLOTS[i + 1];
    seg([a.x + 130, a.y + 12], [b.x + 130, b.y + 12], 4, 'rgba(185,28,28,0.75)');
  }
  g.restore();
}
function drawPolaroid(slot, idx, beatText, active, t, p, propType) {
  g.save();
  const sc = active ? 1.07 : 0.94;
  g.translate(slot.x + 130, slot.y + 150);
  g.rotate(slot.rot + (active ? 0.02 * Math.sin(t * 3) : 0));
  g.scale(sc, sc);
  box(-130 + 8, -150 + 12, 260, 300, 6, 'rgba(0,0,0,0.34)');
  box(-130, -150, 260, 300, 6, '#f8fafc');
  if (active) { rr(-130, -150, 260, 300, 6); g.strokeStyle = '#f97316'; g.lineWidth = 6; g.stroke(); }
  box(-112, -132, 224, 196, 4, '#1e293b');
  // Mini chart/visual inside polaroid
  drawDynamicProp(propType, -112, -132, 224, 196, t, active ? p : 0.8, slot.tag, false);
  g.fillStyle = '#1e1b2e'; g.font = `italic 700 26px ${FONT}`; g.textAlign = 'center'; g.textBaseline = 'middle';
  g.fillText((beatText || slot.tag).slice(0, 16), 0, 112);
  // Pushpin at top center
  circ(0, -136, 13, 'rgba(0,0,0,0.35)');
  circ(0, -140, 12, slot.pin);
  circ(-3, -144, 4, 'rgba(255,255,255,0.65)');
  g.restore();
}
function drawExhibitCard(beat, localT, p) {
  const cx = 530, cy = 910, cw = 440, ch = 220;
  const pop = sstep(0.0, 0.25, localT);
  g.save();
  g.translate(cx, cy); g.rotate(-0.02); g.scale(0.92 + 0.08 * pop, 0.92 + 0.08 * pop);
  box(-cw / 2 + 10, -ch / 2 + 12, cw, ch, 8, 'rgba(0,0,0,0.38)');
  box(-cw / 2, -ch / 2, cw, ch, 8, '#fdfbf7');
  g.strokeStyle = '#cbd5e1'; g.lineWidth = 2;
  for (let y = -40; y < ch / 2 - 15; y += 34) line_p(-cw / 2 + 24, y, cw / 2 - 24, y);
  g.fillStyle = '#475569'; g.font = `700 20px monospace`; g.textAlign = 'left';
  g.fillText('EXHIBIT ' + String.fromCharCode(65 + (beat.index % 6)), -cw / 2 + 28, -ch / 2 + 34);
  g.textAlign = 'right'; g.fillText('N° 00' + (beat.index + 1), cw / 2 - 28, -ch / 2 + 34);
  g.fillStyle = '#141122'; g.font = `900 44px ${FONT}`; g.textAlign = 'center';
  const lbl = (beat.stat_token || beat.metric_label || 'PROOF').slice(0, 18);
  g.fillText(lbl, 0, 18);
  seg([-cw / 2 + 44, 42], [cw / 2 - 44, 42], 6, '#dc2626');
  circ(-cw / 2 + 18, -ch / 2 + 18, 10, '#dc2626');
  circ(cw / 2 - 18, ch / 2 - 18, 10, '#dc2626');
  g.restore();
}
function line_p(x1, y1, x2, y2) { seg([x1, y1], [x2, y2], 2, '#cbd5e1'); }
function drawMagnifyingGlass(targetSlot, t) {
  const gx = targetSlot.x + 150 + Math.sin(t * 2.2) * 26;
  const gy = targetSlot.y + 130 + Math.cos(t * 2.0) * 18;
  g.save(); g.translate(gx, gy);
  // Handle
  g.strokeStyle = '#18181b'; g.lineWidth = 26; g.lineCap = 'round';
  g.beginPath(); g.moveTo(64, 64); g.lineTo(148, 148); g.stroke();
  circ(0, 0, 96, 'rgba(255,255,255,0.22)');
  g.strokeStyle = '#ca8a04'; g.lineWidth = 14; g.beginPath(); g.arc(0, 0, 96, 0, Math.PI * 2); g.stroke();
  g.strokeStyle = '#fef08a'; g.lineWidth = 5; g.beginPath(); g.arc(0, 0, 88, 0.4, 2.2); g.stroke();
  g.restore();
}
function drawBeanieCreator(t, beat, amp) {
  const bx = 790, by = 1445;
  g.save(); g.translate(bx, by);
  const bob = Math.sin(t * 2.5) * 4 - amp * 6;
  g.translate(0, bob);
  // Jacket shoulders
  poly([[-185, 0], [-145, -185], [145, -185], [185, 0]], '#57534e');
  poly([[-75, -185], [75, -185], [55, 0], [-55, 0]], '#e7e5e4');
  // Pointing hand cleanly beside body (never crossing face!)
  const pBounce = amp * 20;
  const Sl = [-145, -155], Hl = [-225, -245 - pBounce];
  const El = ikNatural(Sl[0], Sl[1], Hl[0], Hl[1], 115, -1);
  seg(Sl, El, 42, '#57534e'); seg(El, Hl, 40, '#57534e');
  circ(Hl[0], Hl[1], 24, '#f6b585');
  // Neck + rounded bearded head + glasses + beanie (Image 4/9 style!)
  box(-28, -225, 56, 48, 14, '#e79f6c');
  g.beginPath(); g.ellipse(0, -290, 94, 102, 0, 0, Math.PI * 2); g.fillStyle = '#f6b585'; g.fill();
  circ(-94, -290, 18, '#f6b585'); circ(94, -290, 18, '#f6b585');
  // Beard
  g.beginPath(); g.arc(0, -268, 92, 0.05, Math.PI - 0.05); g.closePath(); g.fillStyle = '#292524'; g.fill();
  // Beanie
  g.beginPath(); g.arc(0, -338, 94, Math.PI, 0); g.closePath(); g.fillStyle = '#27272a'; g.fill();
  box(-98, -352, 196, 36, 16, '#18181b');
  // Glasses + blinking eyes
  const blink = ((t + 0.5) % 2.7) < 0.12;
  for (const ex of [-34, 34]) {
    g.strokeStyle = '#18181b'; g.lineWidth = 6; g.beginPath(); g.arc(ex, -295, 24, 0, Math.PI * 2); g.stroke();
    if (!blink) circ(ex, -295, 6, '#18181b'); else seg([ex - 10, -295], [ex + 10, -295], 5, '#18181b');
  }
  seg([-10, -295], [10, -295], 6, '#18181b');
  // Audio-synced mouth in beard
  if (amp > 0.09) {
    g.beginPath(); g.ellipse(0, -238, 18, 6 + 14 * amp, 0, 0, Math.PI * 2); g.fillStyle = '#fecdd3'; g.fill();
  } else {
    g.strokeStyle = '#fafaf9'; g.lineWidth = 5; g.beginPath(); g.arc(0, -242, 16, 0.2, Math.PI - 0.2); g.stroke();
  }
  g.restore();
}
window.seek = function (t) {
  g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, W, H);
  const { beat, idx, total, localT, p } = activeBeat(t);
  const amp = speechAmp(t);
  drawCorkBg(beat.scene_bg);
  drawYarnAndPins(CFG.beats, idx);
  for (let i = 0; i < PIN_SLOTS.length; i++) {
    const bRef = CFG.beats[i % CFG.beats.length];
    drawPolaroid(PIN_SLOTS[i], i, bRef.metric_label, i === (idx % PIN_SLOTS.length), t, p, bRef.prop_type);
  }
  drawExhibitCard(beat, localT, p);
  drawMagnifyingGlass(PIN_SLOTS[idx % PIN_SLOTS.length], t);
  drawBeanieCreator(t, beat, amp);
  drawBeatHeader(beat, idx, total, localT, p, true, true);
};
"""
    return _wrap_html_doc("#785130", cfg_json, body_js)


def build_dark_bento_chibi_html(
    spec_or_beats: dict[str, str] | list[dict[str, Any]],
    duration_s: float,
    *,
    speech_envelope: list[int] | None = None,
) -> str:
    """Reference Image 5: Moody obsidian bento cards, warm glowing amber keyword & chibi presenter."""
    dur = max(2.0, round(float(duration_s), 2))
    beats = _normalize_beats(spec_or_beats, dur, "dark_bento_chibi")
    cfg_json = json.dumps({"duration": dur, "beats": beats, "envelope": speech_envelope or [], "envHz": 20}, ensure_ascii=False)
    body_js = r"""
function drawDarkChibiBg(sceneBg, beat, t) {
  const gr = g.createRadialGradient(540, 1080, 80, 540, 1080, 1100);
  if (sceneBg === 'dark_violet') { gr.addColorStop(0, '#3b1d4a'); gr.addColorStop(1, '#09090f'); }
  else if (sceneBg === 'dark_slate') { gr.addColorStop(0, '#1e293b'); gr.addColorStop(1, '#070a10'); }
  else { gr.addColorStop(0, '#432010'); gr.addColorStop(1, '#0c0806'); }
  g.fillStyle = gr; g.fillRect(0, 0, W, H);
  // Subtle watermark background text
  g.save(); g.fillStyle = 'rgba(255,255,255,0.03)'; g.font = `900 185px ${FONT}`; g.textAlign = 'center';
  g.fillText((beat.metric_label || 'KILN').toUpperCase(), W / 2, 890);
  g.restore();
  // Floating amber embers
  for (let i = 0; i < 24; i++) {
    const ex = (i * 151 + 40) % W;
    const ey = ((1920 - ((i * 137 + t * 55) % 1920)));
    circ(ex, ey, 2 + (i % 3), 'rgba(251,146,60,0.35)');
  }
}
function drawBentoCards(beat, idx, localT, p, t) {
  const pop = sstep(0.0, 0.25, localT);
  // Ghost dashed bento placeholders (like Image 5)
  g.save(); g.setLineDash([8, 8]); g.strokeStyle = 'rgba(255,255,255,0.12)'; g.lineWidth = 3;
  rr(660, 520, 320, 190, 20); g.stroke();
  rr(120, 740, 310, 180, 20); g.stroke();
  rr(650, 750, 330, 175, 20); g.stroke();
  g.restore();

  // Main tilted active Bento Card
  g.save();
  g.translate(360, 620); g.rotate(0.05 * (1 - pop * 0.4)); g.scale(0.92 + 0.08 * pop, 0.92 + 0.08 * pop);
  box(-220 + 8, -110 + 12, 440, 220, 24, 'rgba(0,0,0,0.5)');
  boxStroke(-220, -110, 440, 220, 24, 'rgba(30,24,22,0.92)', 'rgba(251,146,60,0.55)', 3);
  g.fillStyle = '#ffffff'; g.font = `900 42px ${FONT}`; g.textAlign = 'left';
  g.fillText((beat.metric_label || 'Skill').slice(0, 16), -186, 12);
  g.fillStyle = '#94a3b8'; g.font = `600 22px monospace`;
  g.fillText(`0${idx + 1} — ${(beat.prop_type || 'engine').replace('_', '.')}`, -186, 56);
  // Mini progress spark line top-left
  seg([-186, -60], [-140, -76], 5, '#fb923c'); seg([-140, -76], [-95, -52], 5, '#fb923c');
  circ(-95, -52, 7, '#fde047');
  g.restore();

  // Secondary animated mini widget on right side
  drawDynamicProp(beat.prop_type, 625, 595, 360, 275, t, p, beat.stat_token || 'LIVE', false);
}
function drawChibiHero(cx, cy, t, beat, amp) {
  g.save(); g.translate(cx, cy + Math.sin(t * 2.5) * 6);
  // Rim aura glow behind chibi
  const rg = g.createRadialGradient(0, -140, 20, 0, -140, 220);
  rg.addColorStop(0, 'rgba(251,146,60,0.34)'); rg.addColorStop(1, 'rgba(251,146,60,0)');
  g.fillStyle = rg; circ(0, -140, 220, rg);

  // Cute chunky shoes + pants + soccer/creator jersey (Image 5)
  boxStroke(-54, -28, 46, 30, 12, '#1e293b', '#e2e8f0', 4);
  boxStroke(8, -28, 46, 30, 12, '#1e293b', '#e2e8f0', 4);
  boxStroke(-48, -110, 42, 86, 10, '#18181b', '#3f3f46', 4);
  boxStroke(6, -110, 42, 86, 10, '#18181b', '#3f3f46', 4);
  poly([[-56, -210], [56, -210], [50, -108], [-50, -108]], '#f8fafc');
  box(-54, -210, 24, 102, 8, '#991b1b'); box(30, -210, 24, 102, 8, '#1e3a8a');

  // Outlined short chibi arms pointing / waving
  const gesture = 16 * Math.sin(t * 4) * (0.4 + amp);
  const Sl = [-54, -192], Sr = [54, -192];
  const Hl = beat.action === 'celebrate_aha' ? [-115, -245 - gesture] : [-122, -165 - gesture];
  const Hr = [96, -130 + gesture * 0.4];
  seg(Sl, Hl, 24, '#f8fafc'); circ(Hl[0], Hl[1], 14, '#fde2c4');
  seg(Sr, Hr, 24, '#f8fafc'); circ(Hr[0], Hr[1], 14, '#fde2c4');

  // Big chibi head with bangs & glowing rim
  g.beginPath(); g.ellipse(0, -295, 108, 96, 0, 0, Math.PI * 2);
  g.fillStyle = '#fde2c4'; g.fill(); g.strokeStyle = '#18181b'; g.lineWidth = 7; g.stroke();
  // Hair cap
  g.beginPath(); g.arc(0, -315, 110, Math.PI * 0.94, Math.PI * 2.06);
  g.lineTo(35, -285); g.lineTo(0, -320); g.lineTo(-42, -280); g.closePath();
  g.fillStyle = '#18181b'; g.fill();

  const blink = ((t + 0.6) % 2.6) < 0.12;
  for (const ex of [-36, 36]) {
    if (blink) seg([ex - 10, -278], [ex + 10, -278], 5, '#18181b');
    else circ(ex, -278, 8, '#18181b');
  }
  if (amp > 0.10) {
    g.beginPath(); g.ellipse(0, -238, 12, 4 + 12 * amp, 0, 0, Math.PI * 2); g.fillStyle = '#9f1239'; g.fill();
  } else {
    seg([-10, -238], [10, -238], 5, '#18181b');
  }
  g.restore();
}
window.seek = function (t) {
  g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, W, H);
  const { beat, idx, total, localT, p } = activeBeat(t);
  const amp = speechAmp(t);
  drawDarkChibiBg(beat.scene_bg, beat, t);
  drawBentoCards(beat, idx, localT, p, t);
  const moveK = ease(clamp(localT / 0.65));
  const cx = lerp(0.50 * W, (beat.char_x_to < 0.5 ? 0.38 : 0.60) * W, moveK);
  drawChibiHero(cx, 1360, t, beat, amp);
  drawBeatHeader(beat, idx, total, localT, p, true, true);
};
"""
    return _wrap_html_doc("#0c0806", cfg_json, body_js)


def build_paper_doodle_html(
    spec_or_beats: dict[str, str] | list[dict[str, Any]],
    duration_s: float,
    *,
    speech_envelope: list[int] | None = None,
) -> str:
    """Reference Image 6: Editorial cream stipple paper, bold coral KPI badge & inked beanie hero."""
    dur = max(2.0, round(float(duration_s), 2))
    beats = _normalize_beats(spec_or_beats, dur, "paper_doodle")
    cfg_json = json.dumps({"duration": dur, "beats": beats, "envelope": speech_envelope or [], "envHz": 20}, ensure_ascii=False)
    body_js = r"""
function drawPaperBg(sceneBg) {
  g.fillStyle = sceneBg === 'cream_warm' ? '#f7ede2' : '#f4efe8';
  g.fillRect(0, 0, W, H);
  if (sceneBg === 'cream_grid') {
    for (let x = 0; x < W; x += 64) seg([x, 0], [x, H], 1.5, 'rgba(20,20,30,0.05)');
    for (let y = 0; y < H; y += 64) seg([0, y], [W, y], 1.5, 'rgba(20,20,30,0.05)');
  }
}
function drawKpiHeroPill(beat, localT, p, t) {
  // Subtle ghost UI badges behind the bold KPI pill (matching Image 6)
  for (let i = 0; i < 3; i++) {
    box(250 + i * 200, 560, 155, 135, 16, 'rgba(255,255,255,0.55)');
    circ(328 + i * 200, 610, 22, 'rgba(234,88,12,0.16)');
  }
  const pop = sstep(0.0, 0.25, localT);
  g.save();
  g.translate(540, 710); g.rotate(-0.04); g.scale(0.9 + 0.1 * pop, 0.9 + 0.1 * pop);
  box(-265 + 6, -78 + 12, 530, 156, 26, 'rgba(0,0,0,0.10)');
  box(-265, -78, 530, 156, 26, '#ffffff');
  g.fillStyle = '#ea580c'; g.font = `900 76px ${FONT}`; g.textAlign = 'center'; g.textBaseline = 'middle';
  g.fillText((beat.stat_token || beat.metric_label || '$0').slice(0, 10), 0, 2);
  g.restore();
}
function drawStippleBeanieHero(cx, cy, t, beat, amp) {
  g.save(); g.translate(cx, cy + Math.sin(t * 2.1) * 4);
  const INK = '#18181b', CORAL = '#ea580c';
  // Sweatershirt torso
  boxStroke(-160, -260, 320, 265, 42, '#e5e7eb', INK, 5);
  boxStroke(-168, -22, 336, 28, 10, '#d4d4d8', INK, 4);
  circ(76, -158, 12, CORAL); // Sweater emblem

  // Expressive inked shrugging/explaining hands with natural elbows!
  const bnc = amp * 20;
  const Sl = [-158, -215], Sr = [158, -215];
  const Hl = beat.action === 'celebrate_aha' ? [-260, -320 - bnc] : [-295, -90 - bnc];
  const Hr = beat.action === 'think_scratch' ? [95, -330] : [295, -90 - bnc];
  const El = ikNatural(Sl[0], Sl[1], Hl[0], Hl[1], 145, -1);
  const Er = ikNatural(Sr[0], Sr[1], Hr[0], Hr[1], 145, 1);
  seg(Sl, El, 46, INK); seg(Sl, El, 38, '#e5e7eb'); seg(El, Hl, 44, INK); seg(El, Hl, 36, '#e5e7eb');
  seg(Sr, Er, 46, INK); seg(Sr, Er, 38, '#e5e7eb'); seg(Er, Hr, 44, INK); seg(Er, Hr, 36, '#e5e7eb');
  circ(Hl[0], Hl[1], 24, '#ffffff'); g.strokeStyle = INK; g.lineWidth = 4; g.stroke();
  circ(Hr[0], Hr[1], 24, '#ffffff'); g.stroke();

  // Neck + rounded inked face + bright coral beanie
  boxStroke(-42, -315, 84, 65, 16, '#fafafa', INK, 5);
  circ(-122, -385, 24, '#fafafa'); g.strokeStyle = INK; g.lineWidth = 5; g.stroke();
  circ(122, -385, 24, '#fafafa'); g.stroke();
  g.beginPath(); g.ellipse(0, -390, 120, 118, 0, 0, Math.PI * 2);
  g.fillStyle = '#fafafa'; g.fill(); g.strokeStyle = INK; g.lineWidth = 6; g.stroke();

  // Bright Coral Beanie
  g.beginPath(); g.arc(0, -455, 114, Math.PI, 0); g.closePath();
  g.fillStyle = CORAL; g.fill(); g.strokeStyle = INK; g.lineWidth = 6; g.stroke();
  boxStroke(-124, -465, 248, 42, 21, CORAL, INK, 6);
  circ(0, -568, 12, CORAL); g.stroke();

  const blink = ((t + 0.4) % 2.9) < 0.12;
  for (const ex of [-44, 44]) {
    seg([ex - 20, -424], [ex + 20, -424], 9, INK);
    if (!blink) circ(ex, -396, 10, INK); else seg([ex - 12, -396], [ex + 12, -396], 5, INK);
  }
  // Cute U-nose
  g.strokeStyle = INK; g.lineWidth = 5; g.beginPath(); g.arc(0, -370, 11, 0.2, Math.PI - 0.2); g.stroke();
  if (amp > 0.09) {
    g.beginPath(); g.ellipse(0, -328, 18, 6 + 15 * amp, 0, 0, Math.PI * 2); g.fillStyle = INK; g.fill();
  } else {
    g.beginPath(); g.arc(0, -334, 20, 0.15, Math.PI - 0.15); g.stroke();
  }
  g.restore();
}
window.seek = function (t) {
  g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, W, H);
  const { beat, idx, total, localT, p } = activeBeat(t);
  const amp = speechAmp(t);
  drawPaperBg(beat.scene_bg);
  drawKpiHeroPill(beat, localT, p, t);
  const moveK = ease(clamp(localT / 0.65));
  const cx = lerp(0.5 * W, (beat.char_x_to < 0.5 ? 0.46 : 0.54) * W, moveK);
  drawStippleBeanieHero(cx, 1365, t, beat, amp);
  drawBeatHeader(beat, idx, total, localT, p, false, true);
};
"""
    return _wrap_html_doc("#f4efe8", cfg_json, body_js)


def build_cozy_dialogue_html(
    spec_or_beats: dict[str, str] | list[dict[str, Any]],
    duration_s: float,
    *,
    speech_envelope: list[int] | None = None,
) -> str:
    """Reference Image 8: Warm sunlit room, animated screen & 2 reactive characters conversing."""
    dur = max(2.0, round(float(duration_s), 2))
    beats = _normalize_beats(spec_or_beats, dur, "cozy_dialogue")
    cfg_json = json.dumps({"duration": dur, "beats": beats, "envelope": speech_envelope or [], "envHz": 20}, ensure_ascii=False)
    body_js = r"""
const FY = 1345;
function drawAmberRoom(sceneBg, t) {
  const wg = g.createLinearGradient(0, 0, 0, FY);
  if (sceneBg === 'news_studio') { wg.addColorStop(0, '#c27c38'); wg.addColorStop(1, '#e6b16d'); }
  else if (sceneBg === 'evening_lamp') { wg.addColorStop(0, '#9a5b25'); wg.addColorStop(1, '#d99b52'); }
  else { wg.addColorStop(0, '#cf893e'); wg.addColorStop(1, '#efc27c'); }
  g.fillStyle = wg; g.fillRect(0, 0, W, FY);
  // Large sunrise window top-left
  boxStroke(80, 520, 310, 260, 12, '#fbd38d', '#451a03', 6);
  for (let i = 0; i < 4; i++) poly([[98 + i * 70, 776], [98 + i * 70, 620], [130 + i * 70, 575], [162 + i * 70, 620], [162 + i * 70, 776]], '#ea8c32');
  seg([235, 520], [235, 780], 5, '#451a03'); seg([80, 650], [390, 650], 5, '#451a03');

  // Rich wood plank floor
  const fg = g.createLinearGradient(0, FY, 0, H);
  fg.addColorStop(0, '#925224'); fg.addColorStop(1, '#542c11');
  g.fillStyle = fg; g.fillRect(0, FY, W, H - FY);
  seg([0, FY], [W, FY], 6, '#3f1e09');
  for (let x = 140; x < W; x += 210) seg([x, FY], [x - 90, H], 3, 'rgba(63,30,9,0.28)');

  // Sofa + lamp left
  boxStroke(90, 1140, 240, 110, 28, '#588157', '#2f3e2e', 5);
  boxStroke(78, 1210, 264, 58, 22, '#6b906a', '#2f3e2e', 5);
  seg([170, 880], [170, 1270], 8, '#451a03');
  poly([[115, 895], [225, 895], [205, 800], [135, 800]], '#fde68a');
}
function drawDialogueChar(cx, fy, sweaterCol, hasBun, hasGlasses, t, isSpeaking, amp) {
  g.save(); g.translate(cx, fy);
  g.beginPath(); g.ellipse(0, 8, 86, 16, 0, 0, Math.PI * 2); g.fillStyle = 'rgba(40,18,4,0.35)'; g.fill();
  const bob = isSpeaking ? amp * 6 : Math.sin(t * 2.1) * 3;
  // Thin dark legs
  seg([-22, -110], [-22, 0], 10, '#27272a'); seg([22, -110], [22, 0], 10, '#27272a');
  box(-44, -135, 88, 36, 16, '#1e293b');
  // Oval sweater torso
  boxStroke(-54, -278 - bob, 108, 160, 48, sweaterCol, '#27272a', 5);
  // Subtle speaking arm motion
  const gest = isSpeaking ? amp * 34 : 0;
  seg([-50, -240 - bob], [-68, -165 - gest], 14, '#27272a');
  seg([50, -240 - bob], [68, -165 - gest * 0.6], 14, '#27272a');

  // Round warm head
  g.save(); g.translate(0, -342 - bob);
  circ(0, 0, 62, '#f6c294'); g.strokeStyle = '#27272a'; g.lineWidth = 5; g.stroke();
  g.beginPath(); g.arc(0, -16, 62, Math.PI, 0); g.closePath(); g.fillStyle = '#27272a'; g.fill();
  if (hasBun) circ(0, -82, 22, '#27272a');
  for (const ex of [-20, 20]) {
    if (hasGlasses) { g.strokeStyle = '#27272a'; g.lineWidth = 4; g.beginPath(); g.arc(ex, -4, 15, 0, Math.PI * 2); g.stroke(); }
    circ(ex, -4, 5, '#27272a');
  }
  if (isSpeaking && amp > 0.09) {
    g.beginPath(); g.ellipse(0, 26, 10, 4 + 12 * amp, 0, 0, Math.PI * 2); g.fillStyle = '#7f1d1d'; g.fill();
  } else {
    g.strokeStyle = '#27272a'; g.lineWidth = 4; g.beginPath(); g.arc(0, 22, 12, 0.2, Math.PI - 0.2); g.stroke();
  }
  g.restore();
  g.restore();
}
window.seek = function (t) {
  g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, W, H);
  const { beat, idx, total, localT, p } = activeBeat(t);
  const amp = speechAmp(t);
  drawAmberRoom(beat.scene_bg, t);

  // TV / Wall screen displaying active beat prop cleanly behind/between speakers
  boxStroke(410, 660, 560, 340, 18, '#0f172a', '#1e293b', 10);
  drawDynamicProp(beat.prop_type, 432, 680, 516, 300, t, p, beat.metric_label, false);

  const leftSpeaks = idx % 2 === 0;
  drawDialogueChar(340, FY, '#e07a5f', true, false, t, leftSpeaks, amp);
  drawDialogueChar(780, FY, '#cbd5e1', false, true, t, !leftSpeaks, amp);

  drawBeatHeader(beat, idx, total, localT, p, false, true);
};
"""
    return _wrap_html_doc("#925224", cfg_json, body_js)


def build_brick_world_html(
    spec_or_beats: dict[str, str] | list[dict[str, Any]],
    duration_s: float,
    *,
    speech_envelope: list[int] | None = None,
) -> str:
    """Reference Image 10: Glossy studded toy-brick diorama office with walking brick hero."""
    dur = max(2.0, round(float(duration_s), 2))
    beats = _normalize_beats(spec_or_beats, dur, "brick_world")
    cfg_json = json.dumps({"duration": dur, "beats": beats, "envelope": speech_envelope or [], "envHz": 20}, ensure_ascii=False)
    body_js = r"""
const FY = 1350;
function drawBrickRoom(sceneBg, t) {
  // Primary toy-brick walls
  const wallTop = sceneBg === 'brick_lab' ? '#0f766e' : (sceneBg === 'brick_plaza' ? '#1d4ed8' : '#1e40af');
  const bandCol = sceneBg === 'brick_lab' ? '#38bdf8' : '#facc15';
  g.fillStyle = wallTop; g.fillRect(0, 0, W, 560);
  g.fillStyle = bandCol; g.fillRect(0, 560, W, 160);
  g.fillStyle = '#fffbeb'; g.fillRect(0, 720, W, FY - 720);
  // Subtle brick seam lines
  for (let y = 80; y < 720; y += 80) seg([0, y], [W, y], 3, 'rgba(0,0,0,0.16)');
  // Office window
  boxStroke(540, 590, 440, 380, 8, '#bae6fd', '#78350f', 12);
  circ(820, 790, 75, '#4ade80'); circ(750, 820, 55, '#22c55e');

  // Studded green baseplate floor
  g.fillStyle = '#15803d'; g.fillRect(0, FY, W, H - FY);
  for (let row = 0; row < 6; row++) {
    const sy = FY + 32 + row * 68;
    for (let col = 0; col < 11; col++) {
      const sx = 54 + col * 98;
      box(sx - 26, sy - 6, 52, 18, 8, '#14532d');
      box(sx - 26, sy - 12, 52, 16, 8, '#22c55e');
    }
  }
  // Toy-brick wooden desk right
  boxStroke(760, 1080, 260, 270, 6, '#b45309', '#78350f', 6);
  box(745, 1055, 290, 32, 6, '#d97706');
}
function drawBrickHero(fx, fy, t, beat, amp, walking, walkPhase) {
  g.save(); g.translate(fx, fy);
  g.beginPath(); g.ellipse(0, 8, 125, 20, 0, 0, Math.PI * 2); g.fillStyle = 'rgba(0,0,0,0.32)'; g.fill();
  const str = walking ? Math.sin(walkPhase) * 44 : 26;
  const bounce = walking ? Math.abs(Math.sin(walkPhase)) * 10 : amp * 5;
  // Blocky hinged legs + shoes
  boxStroke(-60 + str, -210, 66, 178, 8, '#1e3a8a', '#0f172a', 5);
  boxStroke(-60 + str, -38, 86, 38, 6, '#18181b', '#09090b', 5);
  boxStroke(-6 - str, -210, 66, 178, 8, '#1e40af', '#0f172a', 5);
  boxStroke(-6 - str, -38, 86, 38, 6, '#27272a', '#09090b', 5);

  g.translate(0, -bounce);
  // Tapered white shirt brick torso + red tie
  poly([[-68, -425], [68, -425], [84, -210], [-84, -210]], '#ffffff', 5);
  g.strokeStyle = '#cbd5e1'; g.lineWidth = 4; g.stroke();
  poly([[-12, -415], [12, -415], [16, -280], [0, -260], [-16, -280]], '#dc2626');

  // Blocky shoulder + C-clamp yellow hand carrying files or gesturing
  const armAng = walking ? Math.sin(walkPhase) * 0.35 : -0.45 - amp * 0.25;
  g.save(); g.translate(58, -400); g.rotate(armAng);
  boxStroke(-18, 0, 36, 130, 14, '#f8fafc', '#94a3b8', 4);
  g.strokeStyle = '#facc15'; g.lineWidth = 14; g.beginPath(); g.arc(0, 145, 22, -0.6, Math.PI + 0.6); g.stroke();
  if (beat.action === 'present' || beat.action === 'walk_in') {
    boxStroke(-10, 118, 120, 44, 4, '#f8fafc', '#94a3b8', 3);
  }
  g.restore();

  // Cylindrical yellow stud head + brown hair
  boxStroke(-46, -545, 92, 108, 22, '#fde047', '#ca8a04', 5);
  boxStroke(-48, -578, 96, 46, 18, '#78350f', '#451a03', 4);
  const blink = ((t + 0.5) % 2.6) < 0.12;
  for (const ex of [-16, 18]) {
    if (!blink) circ(ex, -496, 6, '#18181b'); else seg([ex - 6, -496], [ex + 6, -496], 4, '#18181b');
  }
  if (amp > 0.09) {
    g.beginPath(); g.ellipse(4, -464, 12, 4 + 10 * amp, 0, 0, Math.PI * 2); g.fillStyle = '#991b1b'; g.fill();
  } else {
    g.strokeStyle = '#18181b'; g.lineWidth = 4; g.beginPath(); g.arc(4, -470, 14, 0.2, Math.PI - 0.2); g.stroke();
  }
  g.restore();
}
window.seek = function (t) {
  g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, W, H);
  const stInfo = activeBeat(t);
  const { beat, idx, total, localT, p } = stInfo;
  const amp = speechAmp(t);
  drawBrickRoom(beat.scene_bg, t);

  const moveK = ease(clamp(localT / 0.85));
  const charX = lerp((beat.char_x_from || 0.27) * W, (beat.char_x_to || 0.38) * W, moveK);
  const walking = moveK < 0.96;

  // Toy-brick presentation whiteboard behind left/right
  const propX = charX <= W * 0.5 ? 585 : 85;
  drawDynamicProp(beat.prop_type, propX, 740, 410, 310, t, p, beat.metric_label, true);

  drawBrickHero(charX, FY + 14, t, beat, amp, walking, localT * 11.5);
  drawBeatHeader(beat, idx, total, localT, p, true, true);
};
"""
    return _wrap_html_doc("#1e40af", cfg_json, body_js)


def build_animation_html(
    beats_or_spec: dict[str, str] | list[dict[str, Any]],
    duration_s: float,
    *,
    style: str = "flat_vector",
    speech_envelope: list[int] | None = None,
) -> str:
    """Dispatch HTML generation across all 7 animation styles."""
    builders = {
        "flat_vector": build_flat_vector_html,
        "stick_figure": build_stick_figure_html,
        "corkboard_pin": build_corkboard_pin_html,
        "dark_bento_chibi": build_dark_bento_chibi_html,
        "paper_doodle": build_paper_doodle_html,
        "cozy_dialogue": build_cozy_dialogue_html,
        "brick_world": build_brick_world_html,
    }
    fn = builders.get(style, build_flat_vector_html)
    return fn(beats_or_spec, duration_s, speech_envelope=speech_envelope)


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
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                **windows_no_window_kwargs(),
            )
            assert ffmpeg_proc.stdin is not None
            n_frames = max(2, int(round(duration_s * fps)))
            for idx in range(n_frames):
                t = idx / fps
                cdp_call(ws, "Runtime.evaluate", {"expression": f"window.seek({t:.4f})"})
                shot = cdp_call(ws, "Page.captureScreenshot", {"format": "jpeg", "quality": 88})
                ffmpeg_proc.stdin.write(base64.b64decode(shot["data"]))
            ffmpeg_proc.stdin.close()
            ffmpeg_proc.wait(timeout=180)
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
    out_mp4: Path,
    duration_s: float,
    *,
    speech_envelope: list[int] | None = None,
    fps: int = 15,
) -> Path:
    """Multi-beat deterministic OpenCV fallback covering all 7 animation styles."""
    w, h = 1080, 1920
    n_frames = max(2, int(round(duration_s * fps)))
    is_stick = style == "stick_figure"
    env = speech_envelope or []

    bg_bgr_map = {
        "office_room": (124, 171, 143),
        "tech_lab": (56, 47, 30),
        "city_street": (170, 215, 254),
        "home_lounge": (211, 230, 245),
        "stage_spotlight": (45, 58, 24),
        "sky_road": (253, 223, 180),
        "office_board": (232, 252, 254),
        "space_night": (129, 46, 49),
        "split_compare": (231, 240, 220),
        "lab_bench": (255, 231, 224),
        "cork_evidence": (48, 81, 120),
        "cork_blueprint": (49, 76, 109),
        "cork_timeline": (52, 89, 132),
        "dark_ember": (10, 24, 48),
        "dark_slate": (20, 15, 12),
        "dark_violet": (42, 18, 36),
        "cream_editorial": (232, 239, 244),
        "cream_grid": (232, 239, 244),
        "cream_warm": (226, 237, 247),
        "amber_lounge": (82, 155, 217),
        "news_studio": (56, 124, 194),
        "evening_lamp": (37, 91, 154),
        "brick_office": (175, 64, 30),
        "brick_lab": (110, 118, 15),
        "brick_plaza": (216, 78, 29),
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
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        **windows_no_window_kwargs(),
    )
    assert ffmpeg_proc.stdin is not None
    try:
        for i in range(n_frames):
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

            prop_x = 595 if cx <= 540 else 90
            cv2.rectangle(frame, (prop_x, 670), (prop_x + 395, 990), (255, 255, 255), -1)
            cv2.rectangle(frame, (prop_x, 670), (prop_x + 395, 990), (28, 23, 22), 6 if is_stick else 2)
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

            dark_scene = beat["scene_bg"] in {"tech_lab", "stage_spotlight", "space_night", "cork_evidence", "cork_blueprint", "cork_timeline", "dark_ember", "dark_slate", "dark_violet", "brick_office", "brick_lab", "brick_plaza"}
            txt_col = (255, 255, 255) if dark_scene else (27, 38, 20)
            cv2.putText(frame, beat["headline"][:26], (100, 355), cv2.FONT_HERSHEY_DUPLEX, 1.8, txt_col, 4, cv2.LINE_AA)
            cv2.putText(frame, beat["sub_label"][:44], (100, 425), cv2.FONT_HERSHEY_SIMPLEX, 0.95, txt_col, 2, cv2.LINE_AA)

            ok, enc = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 90])
            if ok:
                ffmpeg_proc.stdin.write(enc.tobytes())
        ffmpeg_proc.stdin.close()
        ffmpeg_proc.wait(timeout=90)
    finally:
        if ffmpeg_proc.poll() is None:
            ffmpeg_proc.kill()
    return out_mp4


def render_animation_backdrop(
    script_text: str,
    title: str = "",
    *,
    style: str = "flat_vector",
    duration_s: float = 6.0,
    out_mp4: Path,
    audio_path: Path | None = None,
    aligned_words: list[dict[str, Any]] | None = None,
    allow_browser: bool = True,
) -> tuple[Path, list[dict[str, Any]], bool]:
    """Render a multi-scene 1080x1920 animation backdrop MP4 across any of the 7 styles."""
    norm_style = style if style in ANIMATION_STYLES else "flat_vector"
    envelope = compute_speech_envelope(audio_path, duration_s, hz=20)
    beats = extract_animation_storyboard(
        script_text,
        title=title,
        style=norm_style,
        aligned_words=aligned_words,
        duration_s=duration_s,
    )
    html = build_animation_html(beats, duration_s, style=norm_style, speech_envelope=envelope)
    used_browser = False
    if allow_browser:
        used_browser = _render_via_chrome_cdp(html, out_mp4, duration_s, fps=20)
    if not used_browser:
        _render_animated_cv2_fallback(beats, norm_style, out_mp4, duration_s, speech_envelope=envelope, fps=15)
    return out_mp4, beats, used_browser
