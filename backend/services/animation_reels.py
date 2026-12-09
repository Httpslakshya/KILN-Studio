"""Script-driven, voice-synced 2D Cartoon animation engine (flat-vector & stick-figure skills)."""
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
        "name": "Flat Vector Explainer",
        "description": "Multi-scene illustrated rooms, walking hero, voice-synced mouth & dynamic props",
    },
    "stick_figure": {
        "id": "stick_figure",
        "name": "Stick Figure Cartoon",
        "description": "Dynamic cartoon scenes, striding stick hero, live proof props & comic bubbles",
    },
}

FLAT_VECTOR_SCENES = ("office_room", "tech_lab", "city_street", "home_lounge", "stage_spotlight")
STICK_FIGURE_SCENES = ("sky_road", "office_board", "space_night", "split_compare", "lab_bench")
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
        # Gentle power curve boosts subtle syllables while leaving silent pauses at 0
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
    # Sub-split very long sentences at commas/semicolons so long scripts still have dynamic cuts
    clauses: list[str] = []
    for part in raw_parts:
        words = part.split()
        if len(words) > 16:
            subs = [s.strip() for s in re.split(r"(?<=[,;:])\s+", part) if s.strip()]
            clauses.extend(subs if len(subs) > 1 else [part])
        else:
            clauses.append(part)

    # Merge tiny trailing fragments (< 4 words)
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

    # Cap at 8 beats by merging shortest adjacent pairs for very long scripts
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
            # Map proportional slice in aligned_words cleanly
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


def _pick_semantic_beat(
    beat_text: str,
    idx: int,
    total_beats: int,
    style: str,
    title: str,
    prev_bg: str,
    prev_x: float,
) -> dict[str, Any]:
    """Deterministically map a script beat's words to matching scene, prop, hero pose & text."""
    low = beat_text.lower()
    scenes = FLAT_VECTOR_SCENES if style == "flat_vector" else STICK_FIGURE_SCENES

    # Semantic scene + prop + expression routing
    if any(k in low for k in ("ai", "model", "code", "api", "app", "script", "bot", "software", "agent", "data", "server", "python", "local")):
        scene_bg = "tech_lab" if style == "flat_vector" else "lab_bench"
        prop_type = "laptop_code" if idx % 2 == 0 else "brain_bulb"
        metric_label = "Pipeline"
    elif any(k in low for k in ("money", "cost", "price", "dollar", "save", "free", "$", "profit", "revenue", "paid", "budget")):
        scene_bg = "stage_spotlight" if style == "flat_vector" else "split_compare"
        prop_type = "money_coins"
        metric_label = "Savings"
    elif any(k in low for k in ("fail", "wrong", "stop", "mistake", "crash", "drop", "problem", "slow", "broken", "burn", "skip")):
        scene_bg = "home_lounge" if style == "flat_vector" else "split_compare"
        prop_type = "bar_compare" if idx % 2 == 0 else "split_vs"
        metric_label = "Old vs New"
    elif any(k in low for k in ("grow", "fast", "boost", "scale", "2x", "3x", "10x", "viral", "launch", "ship", "publish", "future")):
        scene_bg = "stage_spotlight" if style == "flat_vector" else "space_night"
        prop_type = "rocket_launch" if idx == total_beats - 1 else "growth_chart"
        metric_label = "Growth"
    elif any(k in low for k in ("time", "second", "minute", "hour", "week", "daily", "schedule", "3 pm", "morning", "clock")):
        scene_bg = "office_room" if style == "flat_vector" else "office_board"
        prop_type = "clock_timer"
        metric_label = "Timing"
    elif any(k in low for k in ("phone", "instagram", "reel", "social", "comment", "like", "dm", "follow", "notification", "feed")):
        scene_bg = "city_street" if style == "flat_vector" else "sky_road"
        prop_type = "phone_alert"
        metric_label = "Social"
    elif any(k in low for k in ("step", "first", "second", "third", "check", "rule", "list", "guide", "way", "tips")):
        scene_bg = "office_room" if style == "flat_vector" else "office_board"
        prop_type = "checklist"
        metric_label = "Playbook"
    else:
        scene_bg = scenes[idx % len(scenes)]
        prop_type = PROP_TYPES[(idx * 3) % len(PROP_TYPES)]
        metric_label = "Signal"

    # Guarantee background variety across consecutive beats
    if scene_bg == prev_bg:
        alt_idx = (scenes.index(scene_bg) + 1 + (idx % (len(scenes) - 1))) % len(scenes)
        scene_bg = scenes[alt_idx]

    # Pick character expression + action from sentiment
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

    # Vary hero horizontal position so character visibly strides between beats
    x_slots = [0.28, 0.50, 0.34, 0.66, 0.42]
    target_x = x_slots[idx % len(x_slots)]
    if abs(target_x - prev_x) < 0.08:
        target_x = 0.68 if prev_x < 0.5 else 0.30
    char_x_from = 0.14 if idx == 0 else prev_x
    char_x_to = target_x

    # Build punchy beat headline & concise sub_label from actual beat text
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
    valid_scenes = FLAT_VECTOR_SCENES if norm_style == "flat_vector" else STICK_FIGURE_SCENES
    raw_beats = _split_script_into_timed_clauses(script_text, aligned_words, duration_s)

    # First construct deterministic semantic fallback beats so every field is always valid
    choreographed: list[dict[str, Any]] = []
    prev_bg = ""
    prev_x = 0.50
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
        choreographed.append({
            **b,
            **sem,
        })

    # Upgrade visual direction via LLM when available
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
        "\"char_x_to\":float(0.28..0.68),\"headline\":str(<=26 chars UPPERCASE),"
        "\"sub_label\":str(<=44 chars),\"bubble_text\":str(<=14 chars),\"metric_label\":str(<=12 chars)}]\n"
        "Vary scene_bg and prop_type across consecutive beats so visuals never look static."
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
                    target["char_x_to"] = round(max(0.26, min(0.70, float(item["char_x_to"]))), 2)
                for key, limit in (("headline", 28), ("sub_label", 46), ("bubble_text", 16), ("metric_label", 14)):
                    val = str(item.get(key) or "").replace("—", " to ").replace("–", " to ").strip()
                    if val:
                        target[key] = val[:limit]
            # Keep char_x_from continuous from previous beat's char_x_to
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
    """Shared speech envelope, active-beat lookup, shared props & easing JS for Canvas 2D."""
    return r"""
const W = 1080, H = 1920, cv = document.getElementById('c'), g = cv.getContext('2d');
const FONT = 'Inter, system-ui, sans-serif';
const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const lerp = (a, b, k) => a + (b - a) * k;
const sstep = (a, b, x) => { const k = clamp((x - a) / Math.max(1e-5, b - a)); return k * k * (3 - 2 * k); };
const ease = (k) => (k = clamp(k), k < .5 ? 2 * k * k : 1 - Math.pow(-2 * k + 2, 2) / 2);
function rr(x, y, w, h, r) {
  r = Math.min(r, w / 2, h / 2);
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
function speechAmp(t) {
  const env = CFG.envelope || [];
  if (!env.length) return 0.5 + 0.4 * Math.sin(t * 11);
  const fIdx = clamp(t, 0, CFG.duration) * (CFG.envHz || 20);
  const i0 = Math.min(env.length - 1, Math.floor(fIdx));
  const i1 = Math.min(env.length - 1, i0 + 1);
  const base = lerp(env[i0], env[i1], fIdx - i0) / 100;
  // Blend subtle syllable flutter when voice is active so mouth articulates naturally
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
    boxStroke(px, py, pw, ph, 24, '#ffffff', '#16171c', 9);
  } else {
    box(px + 8, py + 10, pw, ph, 22, 'rgba(20,38,27,0.16)');
    box(px, py, pw, ph, 22, '#fbf3e4');
  }
  const ink = outlined ? '#16171c' : '#14261b';
  g.fillStyle = ink; g.font = `900 28px ${FONT}`; g.textAlign = 'left'; g.textBaseline = 'alphabetic';
  g.fillText(label || 'SIGNAL', px + 26, py + 48);
  const x0 = px + 32, y0 = py + 76, cw = pw - 64, ch = ph - 108;
  const animP = ease(clamp(p / 0.72));

  if (propType === 'bar_compare' || propType === 'split_vs') {
    seg([x0, y0 + ch], [x0 + cw, y0 + ch], 6, ink);
    const cols = ['#ef4444', '#f59e0b', '#10b981', '#2563eb'];
    const heights = [0.35, 0.55, 0.78, 0.96];
    const bw = (cw - 60) / 4;
    for (let i = 0; i < 4; i++) {
      const bh = ch * 0.85 * heights[i] * clamp((animP - i * 0.1) / 0.45);
      if (bh > 4) box(x0 + 18 + i * (bw + 14), y0 + ch - bh, bw, bh, 8, cols[i]);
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
    box(x0 + 14, y0 + 14, cw - 28, 18, 6, '#334155');
    const lineCols = ['#38bdf8', '#4ade80', '#facc15', '#f472b6', '#a78bfa'];
    for (let i = 0; i < 5; i++) {
      const lw = cw * (0.32 + 0.45 * Math.abs(Math.sin(i * 1.7 + animP * 2))) * clamp((animP - i * 0.08) / 0.35);
      if (lw > 8) box(x0 + 22, y0 + 48 + i * 28, lw, 14, 7, lineCols[i]);
    }
    const blink = Math.floor(t * 3) % 2 === 0;
    if (blink) box(x0 + 22, y0 + 190, 14, 24, 3, '#4ade80');
  } else if (propType === 'brain_bulb') {
    const cx = px + pw / 2, cy = y0 + ch * 0.48, glow = 0.4 + 0.6 * animP;
    circ(cx, cy, 74 * (0.85 + 0.15 * Math.sin(t * 4)), `rgba(250,204,21,${0.28 * glow})`);
    circ(cx, cy, 48, '#facc15');
    box(cx - 22, cy + 40, 44, 24, 6, '#64748b');
    for (let i = 0; i < 6; i++) {
      const a = -Math.PI + i * (Math.PI / 5);
      const r1 = 62, r2 = 76 + 10 * Math.sin(t * 5 + i);
      seg([cx + Math.cos(a) * r1, cy + Math.sin(a) * r1], [cx + Math.cos(a) * r2, cy + Math.sin(a) * r2], 6, '#f59e0b');
    }
  } else if (propType === 'rocket_launch') {
    const rx = px + pw * 0.5, ry = lerp(y0 + ch * 0.78, y0 + ch * 0.24, animP) + Math.sin(t * 14) * 3;
    // Exhaust flame
    poly([[rx - 18, ry + 40], [rx + 18, ry + 40], [rx, ry + 78 + 20 * Math.sin(t * 18)]], '#f97316');
    poly([[rx - 10, ry + 40], [rx + 10, ry + 40], [rx, ry + 62]], '#fde047');
    poly([[rx, ry - 48], [rx + 28, ry + 18], [rx + 22, ry + 42], [rx - 22, ry + 42], [rx - 28, ry + 18]], '#e11d48');
    circ(rx, ry - 2, 13, '#bae6fd');
  } else if (propType === 'phone_alert') {
    const phoneW = cw * 0.62, phoneX = px + (pw - phoneW) / 2;
    box(phoneX, y0, phoneW, ch, 20, '#0f172a');
    box(phoneX + 10, y0 + 16, phoneW - 20, ch - 32, 12, '#f8fafc');
    const popY = y0 + 38 + (1 - animP) * 16;
    box(phoneX + 20, popY, phoneW - 40, 58, 12, '#ff5b22');
    circ(phoneX + 44, popY + 29, 14, '#ffffff');
    box(phoneX + 68, popY + 18, phoneW - 100, 10, 5, '#ffffff');
    box(phoneX + 68, popY + 35, (phoneW - 110) * 0.7, 8, 4, '#fed7aa');
    box(phoneX + 20, y0 + 114, phoneW - 40, 58, 12, '#e2e8f0');
  } else if (propType === 'money_coins') {
    const stacks = [2, 4, 6];
    for (let s = 0; s < 3; s++) {
      const cx = x0 + cw * (0.24 + s * 0.26);
      const count = Math.ceil(stacks[s] * clamp((animP - s * 0.12) / 0.55));
      for (let c = 0; c < count; c++) {
        const cy = y0 + ch - 22 - c * 22;
        box(cx - 34, cy - 12, 68, 18, 9, c % 2 ? '#eab308' : '#facc15');
      }
    }
  } else if (propType === 'checklist') {
    for (let i = 0; i < 3; i++) {
      const ry = y0 + 12 + i * 62;
      const done = animP > (i * 0.25 + 0.12);
      box(x0 + 10, ry, 38, 38, 10, done ? '#16a34a' : '#cbd5e1');
      if (done) seg([x0 + 19, ry + 20], [x0 + 27, ry + 28], 6, '#ffffff'), seg([x0 + 27, ry + 28], [x0 + 40, ry + 11], 6, '#ffffff');
      box(x0 + 64, ry + 11, cw - 84, 16, 8, done ? ink : '#94a3b8');
    }
  } else {
    // growth_chart default
    seg([x0, y0], [x0, y0 + ch], 5, ink);
    seg([x0, y0 + ch], [x0 + cw, y0 + ch], 5, ink);
    g.strokeStyle = '#2a9a8f'; g.lineWidth = 9; g.lineCap = 'round'; g.beginPath();
    for (let k = 0; k <= 1.001; k += 0.05) {
      const gx = x0 + k * cw;
      const gy = y0 + ch - (0.14 + 0.72 * (k * k * 0.6 + k * 0.4)) * ch;
      k === 0 ? g.moveTo(gx, gy) : g.lineTo(gx, gy);
    }
    g.stroke();
    const dx = x0 + animP * cw;
    const dy = y0 + ch - (0.14 + 0.72 * (animP * animP * 0.6 + animP * 0.4)) * ch;
    circ(dx, dy, 18, '#ffffff'); circ(dx, dy, 12, '#ef7d1a');
  }
  g.restore();
}
function drawBeatHeader(beat, idx, total, localT, p, outlined) {
  const headline = beat.headline || 'KEY INSIGHT';
  const sub = beat.sub_label || '';
  const pillAlpha = sstep(0.08, 0.28, localT);
  const slideUp = (1 - sstep(0.0, 0.28, localT)) * 22;

  // Beat indicator pills along top safe edge
  const dotW = Math.min(72, Math.floor(680 / Math.max(1, total)) - 10);
  const startX = W / 2 - ((dotW + 10) * total - 10) / 2;
  for (let i = 0; i < total; i++) {
    const fill = i < idx ? '#ff5b22' : (i === idx ? '#ffffff' : 'rgba(255,255,255,0.35)');
    box(startX + i * (dotW + 10), 278, dotW, 10, 5, outlined && i > idx ? 'rgba(22,23,28,0.2)' : fill);
    if (i === idx) box(startX + i * (dotW + 10), 278, Math.max(8, dotW * p), 10, 5, '#ff5b22');
  }

  g.save();
  g.textAlign = 'center'; g.textBaseline = 'alphabetic';
  let fs = 70; g.font = `900 ${fs}px ${FONT}`;
  while (fs > 42 && g.measureText(headline).width > 860) { fs--; g.font = `900 ${fs}px ${FONT}`; }
  if (!outlined && (beat.scene_bg === 'tech_lab' || beat.scene_bg === 'stage_spotlight')) {
    g.fillStyle = '#ffffff';
  } else {
    g.fillStyle = outlined ? '#16171c' : '#14261b';
  }
  g.fillText(headline, W / 2, 378 + slideUp);

  if (sub && pillAlpha > 0) {
    g.globalAlpha = pillAlpha;
    let ss = 38; g.font = `700 ${ss}px ${FONT}`;
    while (ss > 24 && g.measureText(sub).width > 800) { ss--; g.font = `700 ${ss}px ${FONT}`; }
    const pw = g.measureText(sub).width + 58, py = 452 + slideUp;
    box(W / 2 - pw / 2 + 4, py - 32 + 6, pw, 64, 32, 'rgba(0,0,0,0.16)');
    box(W / 2 - pw / 2, py - 32, pw, 64, 32, outlined ? '#ffffff' : '#fbf3e4');
    if (outlined) { rr(W / 2 - pw / 2, py - 32, pw, 64, 32); g.strokeStyle = '#16171c'; g.lineWidth = 5; g.stroke(); }
    g.fillStyle = outlined ? '#1d4ed8' : '#2f5a3b';
    g.textBaseline = 'middle';
    g.fillText(sub, W / 2, py + 2);
  }
  g.restore();
}
"""


def build_flat_vector_html(
    spec_or_beats: dict[str, str] | list[dict[str, Any]],
    duration_s: float,
    *,
    speech_envelope: list[int] | None = None,
) -> str:
    """Build multi-scene, voice-synced 1080x1920 flat-vector Canvas 2D animation."""
    dur = max(2.0, round(float(duration_s), 2))
    if isinstance(spec_or_beats, list):
        beats = spec_or_beats
    else:
        beats = [{
            "index": 0,
            "start_s": 0.0,
            "end_s": dur,
            "scene_bg": "office_room",
            "prop_type": spec_or_beats.get("prop_mode") or "growth_chart",
            "action": "point_prop",
            "expression": "happy",
            "char_x_from": 0.30,
            "char_x_to": 0.48,
            "headline": f"{spec_or_beats.get('line1', '')} {spec_or_beats.get('line2', '')}".strip(),
            "sub_label": spec_or_beats.get("answer_pill") or "",
            "bubble_text": spec_or_beats.get("bubble_text") or "Aha!",
            "metric_label": spec_or_beats.get("metric_label") or "Signal",
        }]
    cfg_json = json.dumps(
        {"duration": dur, "beats": beats, "envelope": speech_envelope or [], "envHz": 20},
        ensure_ascii=False,
    )
    runtime_js = _shared_canvas_runtime_js()
    return f"""<!doctype html>
<html><head><meta charset="utf-8">
<style>
html,body{{margin:0;width:1080px;height:1920px;background:#16231b;overflow:hidden}}
canvas{{width:1080px;height:1920px;display:block}}
</style></head><body>
<canvas id="c" width="1080" height="1920"></canvas>
<script>
const CFG = {cfg_json};
window.DURATION = CFG.duration;
{runtime_js}
const C = {{
  wall: '#8fab7c', skirt: '#e6c6a2', floor: '#f6dcc0', ink: '#14261b', green: '#2f5a3b', green2: '#3f6b47',
  wood: '#c97a35', woodT: '#dc8f45', woodD: '#a85c24', cream: '#fbf3e4', skin: '#f6b585', skinD: '#e79f6c', hair: '#3a2318',
  shirt: '#fbe8d0', shirtD: '#ecd2b4', tie: '#b81d24', tieD: '#8f1219', pants: '#1f2639', pantsD: '#2c3550',
  teal: '#2a9a8f', orange: '#ef7d1a', leaf: '#3d7a3a', leaf2: '#5c9a45', pot: '#e07b45', shadow: '#c29a77'
}};
const FY = 1480;
function leaf(x, y, len, wd, rot, c1, c2) {{
  g.save(); g.translate(x, y); g.rotate(rot);
  g.beginPath(); g.moveTo(0, 0); g.bezierCurveTo(wd, -len * .3, wd * .8, -len * .8, 0, -len);
  g.bezierCurveTo(-wd * .8, -len * .8, -wd, -len * .3, 0, 0); g.fillStyle = c1; g.fill();
  g.beginPath(); g.moveTo(0, 0); g.bezierCurveTo(wd, -len * .3, wd * .8, -len * .8, 0, -len); g.closePath(); g.fillStyle = c2; g.fill();
  g.restore();
}}
function drawFlatSceneBg(sceneBg, t, p) {{
  if (sceneBg === 'tech_lab') {{
    g.fillStyle = '#1e2f38'; g.fillRect(0, 0, W, FY);
    g.fillStyle = '#2d4450'; g.fillRect(0, FY, W, H - FY);
    g.fillStyle = '#3c5a68'; g.fillRect(0, FY, W, 14);
    // Server rack / terminal wall
    box(80, 650, 210, 620, 14, '#132028');
    for (let i = 0; i < 6; i++) {{
      box(104, 690 + i * 92, 162, 62, 8, '#1e323d');
      const pulse = Math.sin(t * 4 + i * 1.3) > 0 ? '#4ade80' : '#38bdf8';
      circ(128, 721 + i * 92, 8, pulse);
      circ(154, 721 + i * 92, 8, '#facc15');
    }}
    // Floating grid lines on lab wall
    g.strokeStyle = 'rgba(56,189,248,0.12)'; g.lineWidth = 3;
    for (let x = 0; x < W; x += 90) seg([x, 0], [x, FY], 2, 'rgba(56,189,248,0.1)');
  }} else if (sceneBg === 'city_street') {{
    const sg = g.createLinearGradient(0, 0, 0, FY);
    sg.addColorStop(0, '#fed7aa'); sg.addColorStop(1, '#fef3c7');
    g.fillStyle = sg; g.fillRect(0, 0, W, FY);
    circ(860, 690 + 60 * p, 64, '#fde047');
    // Parallax city blocks
    const pan = -t * 16;
    const bCols = ['#d4c2a8', '#c3af93', '#b39d80'];
    for (let i = 0; i < 7; i++) {{
      const bx = ((i * 195 + pan) % (W + 240) + W + 240) % (W + 240) - 180;
      const bh = 320 + (i % 3) * 140;
      box(bx, FY - bh, 155, bh, 6, bCols[i % 3]);
    }}
    g.fillStyle = '#9ca3af'; g.fillRect(0, FY, W, H - FY);
    g.fillStyle = '#d1d5db'; g.fillRect(0, FY, W, 22);
  }} else if (sceneBg === 'home_lounge') {{
    g.fillStyle = '#f5e6d3'; g.fillRect(0, 0, W, FY);
    g.fillStyle = '#d9b99b'; g.fillRect(0, FY, W, H - FY);
    g.fillStyle = '#c49b76'; g.fillRect(0, FY, W, 14);
    // Warm window + bookshelf + sofa
    box(90, 680, 260, 320, 12, '#a85c24'); box(106, 696, 228, 288, 6, '#e7c9a9');
    box(114, 780, 212, 12, 4, '#8a4a1c'); box(114, 880, 212, 12, 4, '#8a4a1c');
    box(126, 725, 28, 55, 4, '#2a9a8f'); box(160, 718, 32, 62, 4, '#ef7d1a'); box(200, 732, 26, 48, 4, '#b81d24');
    // Floor lamp glow
    circ(920, 740, 90, 'rgba(253,224,71,0.25)');
    seg([920, 740], [920, FY], 14, '#5c4033');
    poly([[860, 750], [980, 750], [955, 670], [885, 670]], '#ef7d1a');
  }} else if (sceneBg === 'stage_spotlight') {{
    g.fillStyle = '#183a2d'; g.fillRect(0, 0, W, FY);
    g.fillStyle = '#244e3d'; g.fillRect(0, FY, W, H - FY);
    g.fillStyle = '#386f58'; g.fillRect(0, FY, W, 14);
    // Diagonal spotlight beams
    poly([[180, 0], [420, 0], [740, FY], [340, FY]], 'rgba(253,235,200,0.08)');
    poly([[700, 0], [940, 0], [840, FY], [440, FY]], 'rgba(253,235,200,0.06)');
  }} else {{
    // Classic cosy sage office_room
    g.fillStyle = C.wall; g.fillRect(0, 0, W, FY);
    g.fillStyle = C.floor; g.fillRect(0, FY, W, H - FY);
    g.fillStyle = C.skirt; g.fillRect(0, FY, W, 14);
    // Arched window
    const arch = (i) => {{ g.beginPath(); g.moveTo(90 + i, 1180); g.lineTo(90 + i, 820); g.arc(240, 820, 150 - i, Math.PI, 0); g.lineTo(390 - i, 1180); g.closePath(); }};
    arch(0); g.fillStyle = C.green2; g.fill();
    arch(24); g.save(); g.clip();
    g.fillStyle = '#fde0b0'; g.fillRect(90, 650, 300, 540);
    circ(240, 760 + 110 * p, 44, '#fdebc8');
    g.restore();
    box(234, 670, 12, 510, 0, C.green2); box(114, 860, 252, 12, 0, C.green2);
    // Plant on floor left
    for (const [r, l] of [[-0.5, 160], [-0.15, 200], [0.25, 175]]) leaf(135, 1360, l, 42, r + 0.04 * Math.sin(t * 1.6 + r * 3), C.leaf2, C.leaf);
    poly([[95, 1350], [175, 1350], [163, 1440], [107, 1440]], C.pot, 10);
  }}
}}
function ik(sx, sy, hx, hy, L, dir) {{
  const dx = hx - sx, dy = hy - sy, d0 = Math.hypot(dx, dy) || 1, d = Math.min(d0, 2 * L - 1);
  const a = d / 2, hh = Math.sqrt(Math.max(0, L * L - a * a)), ux = dx / d0, uy = dy / d0;
  return [sx + ux * a - uy * hh * dir, sy + uy * a + ux * hh * dir];
}}
function arm(S, H, E) {{
  const f = [E[0] + (H[0] - E[0]) * .45, E[1] + (H[1] - E[1]) * .45], f2 = [E[0] + (H[0] - E[0]) * .52, E[1] + (H[1] - E[1]) * .52];
  seg(E, H, 42, C.skin); seg(E, f, 58, C.shirt); seg(f, f2, 64, C.shirtD); seg(S, E, 62, C.shirt); circ(H[0], H[1], 27, C.skin);
}}
function drawFlatHero(x, fy, t, localT, beat, amp, walking, walkPhase, propX) {{
  g.save();
  g.translate(x, fy);
  const dir = propX >= x ? 1 : -1;
  g.beginPath(); g.ellipse(0, 6, 165, 22, 0, 0, 6.2832); g.fillStyle = 'rgba(20,38,27,0.22)'; g.fill();

  // Legs with real stride cycle when moving across beats
  const strL = walking ? Math.sin(walkPhase) * 58 : 0;
  const strR = walking ? -Math.sin(walkPhase) * 58 : 0;
  const liftL = walking ? Math.max(0, Math.cos(walkPhase)) * 34 : 0;
  const liftR = walking ? Math.max(0, -Math.cos(walkPhase)) * 34 : 0;
  seg([-48, -305], [-56 + strL, -34 - liftL], 62, C.pants);
  seg([48, -305], [56 + strR, -34 - liftR], 62, C.pants);
  box(-98 + strL, -38 - liftL, 84, 38, 19, '#1a1a1a');
  box(14 + strR, -38 - liftR, 84, 38, 19, '#1a1a1a');

  const br = 2.5 * Math.sin(t * 2.4) + (walking ? Math.abs(Math.sin(walkPhase)) * 10 : 0) - amp * 6;
  const sw = 3 * Math.sin(t * 1.4) + dir * 4 * amp;
  g.translate(sw, br);

  // Shirt torso & belt & red tie
  poly([[-104, -590], [104, -590], [98, -295], [-98, -295]], C.shirt, 24);
  poly([[54, -580], [104, -590], [98, -295], [64, -295]], C.shirtD, 6);
  box(-100, -315, 200, 24, 6, '#15171c'); box(-14, -313, 28, 20, 4, '#8b8f98');
  box(-24, -640, 48, 70, 14, C.skinD);
  poly([[-12, -552], [12, -552], [22, -380], [0, -356], [-22, -380]], C.tie, 4);
  poly([[-16, -584], [16, -584], [12, -550], [-12, -550]], C.tie, 4);

  // Head + dynamic mouth synced to `amp` + expression
  const nod = (amp * 0.08 * Math.sin(t * 8)) + (beat.expression === 'curious' ? 0.08 : 0);
  g.save(); g.translate(0, -630); g.rotate(nod);
  circ(-58, -68, 15, C.skin); circ(58, -68, 15, C.skin);
  g.beginPath(); g.ellipse(0, -72, 58, 66, 0, 0, 6.2832); g.fillStyle = C.skin; g.fill();
  for (const [hx, hy, hr] of [[-46, -114, 28], [-16, -134, 34], [22, -136, 34], [50, -112, 28], [-58, -96, 21], [58, -96, 21]]) circ(hx, hy, hr, C.hair);
  g.beginPath(); g.ellipse(0, -126, 56, 22, 0, 0, 6.2832); g.fillStyle = C.hair; g.fill();

  const blink = ((t + 0.9) % 2.5) < 0.12 ? 1 : 0;
  const browLift = beat.expression === 'shocked' ? -8 : (beat.expression === 'curious' ? -5 : -amp * 6);
  seg([-38, -90 + browLift], [-10, -94 + browLift], 8, C.hair);
  seg([38, -90 + browLift], [10, -94 + browLift], 8, C.hair);
  for (const ex of [-22, 22]) {{
    g.beginPath(); g.ellipse(ex, -64, 7.5, 9.5, 0, 0, 6.2832); g.fillStyle = '#1b1410'; g.fill();
    if (blink) {{ g.fillStyle = C.skin; g.fillRect(ex - 10, -78, 20, 22); }}
  }}
  // Mouth driven directly by real VoiceFinder RMS envelope `amp`
  if (beat.expression === 'shocked' && amp < 0.15) {{
    g.beginPath(); g.ellipse(0, -28, 12, 16, 0, 0, 6.2832); g.fillStyle = '#7a2a2a'; g.fill();
  }} else if (amp > 0.09) {{
    const mh = 6 + 18 * amp, mw = 13 + 6 * Math.abs(Math.cos(t * 14));
    g.beginPath(); g.ellipse(0, -30, mw, mh, 0, 0, 6.2832); g.fillStyle = '#7a2a2a'; g.fill();
    g.beginPath(); g.ellipse(0, -24, mw * 0.65, mh * 0.45, 0, 0, 6.2832); g.fillStyle = '#d9636b'; g.fill();
  }} else {{
    g.strokeStyle = C.ink; g.lineWidth = 5; g.lineCap = 'round'; g.beginPath();
    g.moveTo(-16, -32); g.quadraticCurveTo(0, -18, 16, -32); g.stroke();
  }}
  g.restore();

  // Expressive arms driven by `action` and vocal amplitude
  const Sl = [-104, -564], Sr = [104, -564];
  let hl = [-136, -305], hr = [136, -305];
  if (walking) {{
    hl = [-142 + Math.sin(walkPhase) * 44, -325];
    hr = [142 - Math.sin(walkPhase) * 44, -325];
  }} else if (beat.action === 'celebrate_aha') {{
    hl = [-185, -730 + 18 * Math.sin(t * 6)];
    hr = [185, -730 + 18 * Math.cos(t * 6)];
  }} else if (beat.action === 'think_scratch') {{
    hl = [-128, -320];
    hr = [42, -650 + 6 * Math.sin(t * 4)];
  }} else if (beat.action === 'shock_wince') {{
    hl = [-95, -595 + 8 * Math.sin(t * 12)];
    hr = [95, -595 + 8 * Math.cos(t * 12)];
  }} else {{
    // point_prop or present: foreground arm points toward prop & pulses with vocal emphasis!
    const bounce = amp * 26;
    if (dir > 0) {{
      hl = [-132, -325 - bounce * 0.4];
      hr = [215, -505 - bounce];
    }} else {{
      hl = [-215, -505 - bounce];
      hr = [132, -325 - bounce * 0.4];
    }}
  }}
  arm(Sl, hl, ik(Sl[0], Sl[1], hl[0], hl[1], 138, 1));
  arm(Sr, hr, ik(Sr[0], Sr[1], hr[0], hr[1], 138, -1));
  g.restore();
}}
function drawFlatBubble(cx, cy, text, a, tx) {{
  if (a <= 0 || !text) return;
  g.save(); g.globalAlpha = a; g.font = `800 42px ${{FONT}}`;
  const w = Math.max(170, g.measureText(text).width + 54), h = 78;
  box(cx - w / 2 + 5, cy - h / 2 + 7, w, h, 39, 'rgba(20,38,27,0.18)');
  box(cx - w / 2, cy - h / 2, w, h, 39, '#ffffff');
  poly([[cx - 14, cy + h / 2 - 4], [tx, cy + h / 2 + 24], [cx + 14, cy + h / 2 - 4]], '#ffffff', 5);
  g.fillStyle = C.ink; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(text, cx, cy + 2);
  g.restore();
}}
window.seek = function (t) {{
  g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, W, H);
  const stInfo = activeBeat(t);
  const {{ beat, idx, total, localT, p }} = stInfo;
  const amp = speechAmp(t);

  // Gentle camera breath + subtle pan on every beat
  const camScale = 1.0 + 0.025 * Math.sin(p * Math.PI);
  g.save();
  g.translate(W / 2, H / 2); g.scale(camScale, camScale); g.translate(-W / 2, -H / 2);

  drawFlatSceneBg(beat.scene_bg, t, p);

  // Move character smoothly from char_x_from -> char_x_to during initial 0.85s stride
  const moveDur = Math.min(0.9, stInfo.dur * 0.45);
  const moveK = ease(clamp(localT / Math.max(0.25, moveDur)));
  const charX = lerp((beat.char_x_from || 0.3) * W, (beat.char_x_to || 0.45) * W, moveK);
  const walking = moveK < 0.96 && Math.abs((beat.char_x_to || 0.45) - (beat.char_x_from || 0.3)) > 0.04;
  const walkPhase = localT * 11.5;

  // Position interactive proof prop opposite the character
  const propOnRight = charX <= W * 0.50;
  const propW = 410, propH = 340;
  const propX = propOnRight ? 570 : 100;
  const propY = 740 + Math.sin(t * 2.1) * 6;
  drawDynamicProp(beat.prop_type, propX, propY, propW, propH, t, p, beat.metric_label, false);

  drawFlatHero(charX, FY + 65, t, localT, beat, amp, walking, walkPhase, propX + propW / 2);

  // Corner leaves frame depth gently
  const sway = Math.sin(t * 1.4) * 0.035;
  leaf(-12, 1935, 290, 82, 0.5 + sway, C.leaf, '#2f6a34');
  leaf(1092, 1935, 300, 82, -0.52 - sway, C.leaf, '#2f6a34');

  const bubA = sstep(0.22, 0.36, p) * (1 - sstep(0.76, 0.90, p));
  drawFlatBubble(clamp(charX, 220, 860), 695, beat.bubble_text, bubA, charX);

  g.restore();

  // Top safe headline + sub pill (never distorted by camera zoom)
  drawBeatHeader(beat, idx, total, localT, p, false);

  // Smooth beat cross-flash vignette on transitions
  if (idx > 0 && localT < 0.22) {{
    g.fillStyle = `rgba(255,255,255,${{0.28 * (1 - localT / 0.22)}})`;
    g.fillRect(0, 0, W, H);
  }}
}};
window.seek(0);
</script></body></html>"""


def build_stick_figure_html(
    spec_or_beats: dict[str, str] | list[dict[str, Any]],
    duration_s: float,
    *,
    speech_envelope: list[int] | None = None,
) -> str:
    """Build multi-scene, voice-synced 1080x1920 stick-figure Canvas 2D animation."""
    dur = max(2.0, round(float(duration_s), 2))
    if isinstance(spec_or_beats, list):
        beats = spec_or_beats
    else:
        beats = [{
            "index": 0,
            "start_s": 0.0,
            "end_s": dur,
            "scene_bg": "sky_road",
            "prop_type": spec_or_beats.get("prop_mode") or "bar_compare",
            "action": "point_prop",
            "expression": "happy",
            "char_x_from": 0.26,
            "char_x_to": 0.34,
            "headline": f"{spec_or_beats.get('line1', '')} {spec_or_beats.get('line2', '')}".strip(),
            "sub_label": spec_or_beats.get("answer_pill") or "",
            "bubble_text": spec_or_beats.get("bubble_text") or "Whoa!",
            "metric_label": spec_or_beats.get("metric_label") or "SIGNAL",
        }]
    cfg_json = json.dumps(
        {"duration": dur, "beats": beats, "envelope": speech_envelope or [], "envHz": 20},
        ensure_ascii=False,
    )
    runtime_js = _shared_canvas_runtime_js()
    return f"""<!doctype html>
<html><head><meta charset="utf-8">
<style>
html,body{{margin:0;width:1080px;height:1920px;background:#a9dcfc;overflow:hidden}}
canvas{{width:1080px;height:1920px;display:block}}
</style></head><body>
<canvas id="c" width="1080" height="1920"></canvas>
<script>
const CFG = {cfg_json};
window.DURATION = CFG.duration;
{runtime_js}
const INK = '#16171c', LW = 13, FY = 1460;
function line(pts, w = LW, col = INK) {{
  g.strokeStyle = col; g.lineWidth = w; g.lineCap = 'round'; g.lineJoin = 'round';
  g.beginPath(); g.moveTo(pts[0][0], pts[0][1]);
  for (let i = 1; i < pts.length; i++) g.lineTo(pts[i][0], pts[i][1]);
  g.stroke();
}}
function limb(ax, ay, bx, by, L, side, w = LW) {{
  const dx = bx - ax, dy = by - ay, d = Math.hypot(dx, dy) || 1, half = L / 2;
  let kx, ky;
  if (d >= L) {{ kx = (ax + bx) / 2; ky = (ay + by) / 2; }}
  else {{
    const hgt = Math.sqrt(Math.max(0, half * half - (d / 2) * (d / 2)));
    const nx = -dy / d, ny = dx / d;
    kx = (ax + bx) / 2 + nx * hgt * side; ky = (ay + by) / 2 + ny * hgt * side;
  }}
  line([[ax, ay], [kx, ky], [bx, by]], w);
  return [kx, ky];
}}
function cloud(x, y, s) {{
  g.save(); g.translate(x, y); g.scale(s, s);
  g.fillStyle = '#ffffff'; g.strokeStyle = INK; g.lineWidth = 7 / s * 0.9; g.lineJoin = 'round';
  g.beginPath(); g.moveTo(-78, 30); g.arc(-50, 6, 28, Math.PI * 0.62, Math.PI * 1.45);
  g.arc(-8, -14, 40, Math.PI * 1.08, Math.PI * 1.88); g.arc(46, 6, 30, Math.PI * 1.32, Math.PI * 0.42);
  g.lineTo(-58, 34); g.quadraticCurveTo(-80, 34, -78, 30); g.closePath(); g.fill(); g.stroke();
  g.restore();
}}
function drawStickBg(sceneBg, t) {{
  if (sceneBg === 'space_night') {{
    const gr = g.createLinearGradient(0, 0, 0, FY);
    gr.addColorStop(0, '#0f172a'); gr.addColorStop(1, '#312e81');
    g.fillStyle = gr; g.fillRect(0, 0, W, FY);
    for (let i = 0; i < 24; i++) {{
      const sx = (i * 173 + 47) % W, sy = 80 + (i * 197) % 1200;
      const sr = 2.5 + 2 * Math.sin(t * 3 + i);
      circ(sx, sy, Math.max(1.5, sr), '#fef08a');
    }}
    circ(880, 640, 56, '#fde68a');
    g.fillStyle = '#475569'; g.fillRect(0, FY, W, H - FY);
    line([[0, FY], [W, FY]], 8, INK);
  }} else if (sceneBg === 'office_board') {{
    g.fillStyle = '#fefce8'; g.fillRect(0, 0, W, FY);
    // Framed window left
    boxStroke(90, 680, 220, 260, 16, '#bae6fd', INK, 7);
    line([[200, 680], [200, 940]], 6); line([[90, 810], [310, 810]], 6);
    g.fillStyle = '#e5e7eb'; g.fillRect(0, FY, W, H - FY);
    line([[0, FY], [W, FY]], 8, INK);
  }} else if (sceneBg === 'split_compare') {{
    g.fillStyle = '#fee2e2'; g.fillRect(0, 0, W / 2, FY);
    g.fillStyle = '#dcfce7'; g.fillRect(W / 2, 0, W / 2, FY);
    line([[W / 2, 560], [W / 2, FY]], 8, INK);
    g.fillStyle = '#d1d5db'; g.fillRect(0, FY, W, H - FY);
    line([[0, FY], [W, FY]], 8, INK);
  }} else if (sceneBg === 'lab_bench') {{
    g.fillStyle = '#e0e7ff'; g.fillRect(0, 0, W, FY);
    // Grid lines
    g.strokeStyle = 'rgba(30,41,59,0.08)'; g.lineWidth = 3;
    for (let y = 580; y < FY; y += 80) line([[0, y], [W, y]], 2, 'rgba(30,41,59,0.09)');
    g.fillStyle = '#94a3b8'; g.fillRect(0, FY, W, H - FY);
    line([[0, FY], [W, FY]], 8, INK);
  }} else {{
    // sky_road default
    const gr = g.createLinearGradient(0, 0, 0, FY);
    gr.addColorStop(0, '#8fcffd'); gr.addColorStop(0.55, '#b4e0fb'); gr.addColorStop(1, '#e3f5fd');
    g.fillStyle = gr; g.fillRect(0, 0, W, FY);
    for (const [cx, cy, sc, vel] of [[160, 640, 0.95, 38], [620, 680, 0.8, 28], [920, 610, 0.9, 44]]) {{
      const x = ((cx + vel * t + 140) % (W + 280)) - 140;
      cloud(x, cy, sc);
    }}
    g.fillStyle = '#d1d5db'; g.fillRect(0, FY, W, 28);
    line([[0, FY], [W, FY]], 8, INK);
    line([[0, FY + 28], [W, FY + 28]], 6, INK);
    g.fillStyle = '#6b7280'; g.fillRect(0, FY + 28, W, H - FY - 28);
    g.fillStyle = '#ffffff';
    for (let i = -1; i < 6; i++) {{
      const rx = ((i * 240 - t * 90) % 1440 + 1440) % 1440 - 160;
      rr(rx, FY + 150, 110, 20, 8); g.fill();
    }}
  }}
}}
function drawStickHero(fx, t, beat, amp, walking, walkPhase, propX) {{
  const sway = Math.sin(t * 2.2) * 5;
  const dir = propX >= fx ? 1 : -1;
  const bounce = walking ? Math.abs(Math.sin(walkPhase)) * 14 : amp * 8;
  const hip = [fx, FY - 245 - bounce], neck = [fx + sway, FY - 440 - bounce], headC = [fx + sway, FY - 515 - bounce];

  g.fillStyle = 'rgba(22,23,28,0.16)'; g.beginPath(); g.ellipse(fx, FY + 6, 115, 16, 0, 0, Math.PI * 2); g.fill();

  const strL = walking ? Math.sin(walkPhase) * 64 : -54;
  const strR = walking ? -Math.sin(walkPhase) * 64 : 54;
  const liftL = walking ? Math.max(0, Math.cos(walkPhase)) * 32 : 0;
  const liftR = walking ? Math.max(0, -Math.cos(walkPhase)) * 32 : 0;
  limb(hip[0], hip[1], fx + strL, FY - liftL, 260, -1);
  limb(hip[0], hip[1], fx + strR, FY - liftR, 260, 1);

  line([hip, neck], LW + 2);

  // Arms synced to action & speech energy
  let lHand = [fx - 95, hip[1] + 15], rHand = [fx + 95, hip[1] + 15];
  if (walking) {{
    lHand = [fx - 85 + Math.sin(walkPhase) * 48, hip[1] - 10];
    rHand = [fx + 85 - Math.sin(walkPhase) * 48, hip[1] - 10];
  }} else if (beat.action === 'celebrate_aha') {{
    lHand = [fx - 135, neck[1] - 150 + 18 * Math.sin(t * 7)];
    rHand = [fx + 135, neck[1] - 150 + 18 * Math.cos(t * 7)];
  }} else if (beat.action === 'think_scratch') {{
    lHand = [fx - 85, hip[1]];
    rHand = [headC[0] + 45, headC[1] + 45];
  }} else if (beat.action === 'shock_wince') {{
    lHand = [headC[0] - 85, headC[1] - 10];
    rHand = [headC[0] + 85, headC[1] - 10];
  }} else {{
    const pBounce = amp * 26;
    if (dir > 0) {{
      lHand = [fx - 92, hip[1] + 10];
      rHand = [fx + 210, neck[1] - 25 - pBounce];
    }} else {{
      lHand = [fx - 210, neck[1] - 25 - pBounce];
      rHand = [fx + 92, hip[1] + 10];
    }}
  }}
  limb(neck[0], neck[1] + 24, lHand[0], lHand[1], 225, -1);
  limb(neck[0], neck[1] + 24, rHand[0], rHand[1], 235, 1);

  // Round head + thick black outline + hero red cap
  g.fillStyle = '#ffffff'; g.strokeStyle = INK; g.lineWidth = 10;
  g.beginPath(); g.arc(headC[0], headC[1], 68, 0, Math.PI * 2); g.fill(); g.stroke();
  g.fillStyle = '#e0393e'; g.strokeStyle = INK; g.lineWidth = 8;
  g.beginPath(); g.arc(headC[0], headC[1] - 24, 66, Math.PI, 0); g.closePath(); g.fill(); g.stroke();
  rr(dir > 0 ? headC[0] - 66 : headC[0] - 99, headC[1] - 32, 165, 16, 8); g.fill(); g.stroke();

  const blink = ((t + 0.7) % 2.8) < 0.12;
  g.fillStyle = INK;
  for (const ex of [-22, 24]) {{
    if (blink) line([[headC[0] + ex - 9, headC[1] - 2], [headC[0] + ex + 9, headC[1] - 2]], 6);
    else {{ g.beginPath(); g.arc(headC[0] + ex, headC[1] - 2, 7.5, 0, Math.PI * 2); g.fill(); }}
  }}
  // Audio-envelope lip-sync mouth
  g.strokeStyle = INK; g.lineWidth = 6; g.beginPath();
  if (beat.expression === 'shocked' && amp < 0.15) {{
    g.ellipse(headC[0] + 2, headC[1] + 28, 12, 16, 0, 0, Math.PI * 2); g.fill();
  }} else if (amp > 0.09) {{
    g.ellipse(headC[0] + 3, headC[1] + 28, 13 + 5 * Math.cos(t * 14), 5 + 16 * amp, 0, 0, Math.PI * 2); g.fill();
  }} else {{
    g.arc(headC[0] + 2, headC[1] + 20, 18, 0.2, Math.PI - 0.2); g.stroke();
  }}
}}
function drawStickBubble(cx, by, text, a) {{
  if (a <= 0 || !text) return;
  g.save(); g.globalAlpha = a; g.font = `800 44px ${{FONT}}`;
  const tw = g.measureText(text).width, w = Math.max(170, tw + 56), h = 82;
  const x = cx - w / 2, y = by - h;
  boxStroke(x, y, w, h, h / 2, '#ffffff', INK, 7);
  g.beginPath(); g.moveTo(cx - 14, y + h - 3); g.lineTo(cx, y + h + 22); g.lineTo(cx + 14, y + h - 3);
  g.fillStyle = '#ffffff'; g.fill(); g.strokeStyle = INK; g.lineWidth = 7; g.stroke();
  g.fillStyle = '#ffffff'; g.fillRect(cx - 12, y + h - 9, 24, 8);
  g.fillStyle = INK; g.textAlign = 'center'; g.textBaseline = 'middle';
  g.fillText(text, cx, y + h / 2 + 2);
  g.restore();
}}
window.seek = function (t) {{
  g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, W, H);
  const stInfo = activeBeat(t);
  const {{ beat, idx, total, localT, p }} = stInfo;
  const amp = speechAmp(t);

  const camScale = 1.0 + 0.024 * Math.sin(p * Math.PI);
  g.save();
  g.translate(W / 2, H / 2); g.scale(camScale, camScale); g.translate(-W / 2, -H / 2);

  drawStickBg(beat.scene_bg, t);

  const moveDur = Math.min(0.9, stInfo.dur * 0.45);
  const moveK = ease(clamp(localT / Math.max(0.25, moveDur)));
  const charX = lerp((beat.char_x_from || 0.28) * W, (beat.char_x_to || 0.36) * W, moveK);
  const walking = moveK < 0.96 && Math.abs((beat.char_x_to || 0.36) - (beat.char_x_from || 0.28)) > 0.04;
  const walkPhase = localT * 11.5;

  const propOnRight = charX <= W * 0.50;
  const propW = 410, propH = 340;
  const propX = propOnRight ? 570 : 100;
  const propY = 740;
  drawDynamicProp(beat.prop_type, propX, propY, propW, propH, t, p, beat.metric_label, true);

  // Dotted arrow pointing from hero toward proof prop
  const arrowP = clamp((localT - 0.12) / 0.35);
  if (arrowP > 0 && !walking) {{
    g.save(); g.strokeStyle = '#e0393e'; g.lineWidth = 7; g.setLineDash([15, 13]); g.lineCap = 'round';
    const ax0 = propOnRight ? charX + 110 : charX - 110;
    const ax1 = propOnRight ? propX - 18 : propX + propW + 18;
    g.beginPath(); g.moveTo(ax0, 990); g.quadraticCurveTo((ax0 + ax1) / 2, 910, lerp(ax0, ax1, arrowP), lerp(990, 900, arrowP)); g.stroke();
    g.restore();
  }}

  drawStickHero(charX, t, beat, amp, walking, walkPhase, propX + propW / 2);

  const bubA = sstep(0.22, 0.36, p) * (1 - sstep(0.76, 0.90, p));
  drawStickBubble(clamp(charX, 220, 860), 820, beat.bubble_text, bubA);
  g.restore();

  // Keep space_night headline bright white so it reads sharply
  if (beat.scene_bg === 'space_night') {{
    drawBeatHeader({{ ...beat }}, idx, total, localT, p, false);
  }} else {{
    drawBeatHeader(beat, idx, total, localT, p, true);
  }}
  if (idx > 0 && localT < 0.22) {{
    g.fillStyle = `rgba(255,255,255,${{0.28 * (1 - localT / 0.22)}})`;
    g.fillRect(0, 0, W, H);
  }}
}};
window.seek(0);
</script></body></html>"""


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
    """Multi-beat deterministic OpenCV fallback matching flat-vector or stick-figure dynamics."""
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
            move_k = min(1.0, local_t / max(0.25, min(0.9, dur_b * 0.45)))
            cx = int(w * ((1 - move_k) * beat["char_x_from"] + move_k * beat["char_x_to"]))

            bg_bgr = bg_bgr_map.get(beat["scene_bg"], (124, 171, 143))
            frame = np.full((h, w, 3), bg_bgr, dtype=np.uint8)
            cv2.rectangle(frame, (0, 1480), (w, h), (128, 114, 107) if is_stick else (192, 220, 246), -1)

            prop_x = 580 if cx <= 540 else 100
            cv2.rectangle(frame, (prop_x, 780), (prop_x + 390, 1120), (255, 255, 255), -1)
            cv2.rectangle(frame, (prop_x, 780), (prop_x + 390, 1120), (28, 23, 22), 6 if is_stick else 2)
            bar_h = int(45 + 170 * p)
            cv2.rectangle(frame, (prop_x + 150, 1090 - bar_h), (prop_x + 230, 1090), (26, 125, 239), -1)

            head_col = (255, 255, 255) if is_stick else (133, 181, 246)
            cv2.circle(frame, (cx, 945), 65, head_col, -1)
            if is_stick:
                cv2.circle(frame, (cx, 945), 65, (28, 23, 22), 8)
            mouth_r = max(4, int(5 + 14 * amp))
            cv2.circle(frame, (cx, 975), mouth_r, (42, 42, 122), -1)
            cv2.line(frame, (cx, 1010), (cx, 1340), (28, 23, 22) if is_stick else (208, 232, 251), 14 if is_stick else 90)
            cv2.line(frame, (cx, 1340), (cx - 50, 1480), (28, 23, 22) if is_stick else (57, 38, 31), 14 if is_stick else 48)
            cv2.line(frame, (cx, 1340), (cx + 50, 1480), (28, 23, 22) if is_stick else (57, 38, 31), 14 if is_stick else 48)

            txt_col = (255, 255, 255) if beat["scene_bg"] in {"tech_lab", "stage_spotlight", "space_night"} else (27, 38, 20)
            cv2.putText(frame, beat["headline"][:26], (100, 380), cv2.FONT_HERSHEY_DUPLEX, 1.8, txt_col, 4, cv2.LINE_AA)
            cv2.putText(frame, beat["sub_label"][:44], (100, 460), cv2.FONT_HERSHEY_SIMPLEX, 0.95, txt_col, 2, cv2.LINE_AA)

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
    """Render a multi-scene 1080x1920 flat-vector or stick-figure MP4 synced to script & voiceover."""
    norm_style = style if style in ANIMATION_STYLES else "flat_vector"
    envelope = compute_speech_envelope(audio_path, duration_s, hz=20)
    beats = extract_animation_storyboard(
        script_text,
        title=title,
        style=norm_style,
        aligned_words=aligned_words,
        duration_s=duration_s,
    )
    html = (
        build_flat_vector_html(beats, duration_s, speech_envelope=envelope)
        if norm_style == "flat_vector"
        else build_stick_figure_html(beats, duration_s, speech_envelope=envelope)
    )
    used_browser = False
    if allow_browser:
        used_browser = _render_via_chrome_cdp(html, out_mp4, duration_s, fps=20)
    if not used_browser:
        _render_animated_cv2_fallback(beats, norm_style, out_mp4, duration_s, speech_envelope=envelope, fps=15)
    return out_mp4, beats, used_browser
