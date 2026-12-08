"""2D Cartoon animation background engine integrating flat-vector and stick-figure skills."""
from __future__ import annotations

import base64
import http.server
import json
import re
import shutil
import socketserver
import subprocess
import tempfile
import textwrap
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
        "description": "Cosy sage room, warm wood props, and expressive no-outline cartoon hero",
    },
    "stick_figure": {
        "id": "stick_figure",
        "name": "Stick Figure Cartoon",
        "description": "Light-blue sky, drifting clouds, bold stick figure hero & comic speech bubble",
    },
}

_STAGE_TAG_RE = re.compile(r"\[[a-zA-Z0-9 _-]{2,28}\]")


def _clean_spoken(text: str) -> str:
    cleaned = _STAGE_TAG_RE.sub(" ", text or "")
    return re.sub(r"\s+", " ", cleaned).strip()


def _split_headline(raw: str) -> tuple[str, str]:
    clean = " ".join((raw or "").split())[:52]
    if not clean:
        return ("Why Does This", "Matter Right Now?")
    words = clean.split()
    if len(words) <= 3:
        return (clean, "")
    mid = max(2, len(words) // 2)
    l1 = " ".join(words[:mid])[:26]
    l2 = " ".join(words[mid:])[:26]
    return (l1, l2)


def extract_animation_scene_spec(
    script_text: str,
    title: str = "",
    *,
    style: str = "flat_vector",
) -> dict[str, str]:
    """Extract headline, answer pill, reaction bubble, and metric label for 2D cartoon scenes."""
    spoken = _clean_spoken(script_text)
    fallback_title = " ".join((title or "").split())
    if not fallback_title or fallback_title.lower() in {"faceless reel", "kiln studio"}:
        first_sentence = re.split(r"[.!?\n]+", spoken)[0].strip() if spoken else "How This Works"
        fallback_title = " ".join(first_sentence.split()[:7])

    l1, l2 = _split_headline(fallback_title)
    sentences = [s.strip() for s in re.split(r"[.!?\n]+", spoken) if s.strip()]
    fallback_pill = sentences[1] if len(sentences) > 1 else (sentences[0] if sentences else fallback_title)
    fallback_pill = " ".join(fallback_pill.replace("—", " to ").split()[:9])[:54]
    if len(fallback_pill) > 48:
        fallback_pill = fallback_pill[:45].rstrip() + "..."

    spec: dict[str, str] = {
        "line1": l1,
        "line2": l2,
        "answer_pill": fallback_pill or "Watch how the numbers shift fast",
        "bubble_text": "Aha!" if style == "flat_vector" else "Wait!",
        "metric_label": "Impact",
        "prop_mode": "chart",
    }

    if not spoken:
        return spec

    system = (
        f"You design 9:16 {style.replace('_', ' ')} cartoon explainers.\n"
        "Return compact JSON ONLY (no markdown, no em-dashes):\n"
        "{\"line1\": str, \"line2\": str, \"answer_pill\": str, \"bubble_text\": str, \"metric_label\": str, \"prop_mode\": \"chart|clock|bars\"}\n"
        "Constraints:\n"
        "- line1 and line2: 2 to 4 words each (<= 24 chars each), forming a punchy question or hook.\n"
        "- answer_pill: 1 crisp plain sentence (<= 46 chars) explaining the core takeaway.\n"
        "- bubble_text: 1 to 2 words reaction (e.g. 'Whoa!', 'Aha!', 'Nice!', 'Uh oh').\n"
        "- metric_label: 1 to 2 words (<= 12 chars) for the chart or dial on the wall/board.\n"
        "- Use 'to' instead of long dashes."
    )
    user = f"Title: {fallback_title}\nSpoken script: {spoken[:700]}"
    try:
        raw = call_llm(system, user, role="writer", phase="animation_scene", use_cache=True)
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", (raw or "").strip(), flags=re.I)
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            for k in ("line1", "line2", "answer_pill", "bubble_text", "metric_label", "prop_mode"):
                val = str(parsed.get(k) or "").replace("—", " to ").replace("–", " to ").strip()
                if val:
                    spec[k] = val[:54] if k == "answer_pill" else val[:26]
    except Exception as exc:
        logger.debug("Animation scene spec LLM fallback (%s)", type(exc).__name__)
    return spec


def build_flat_vector_html(spec: dict[str, str], duration_s: float) -> str:
    """Build self-contained 1080x1920 flat-vector Canvas 2D animation with window.DURATION & window.seek(t)."""
    dur = max(2.0, round(float(duration_s), 2))
    cfg_json = json.dumps(
        {
            "duration": dur,
            "line1": spec.get("line1") or "Why Does This",
            "line2": spec.get("line2") or "Change Everything?",
            "answerPill": spec.get("answer_pill") or "One smart shift compounds every week",
            "bubbleText": spec.get("bubble_text") or "Aha!",
            "metricLabel": spec.get("metric_label") or "Signal",
        },
        ensure_ascii=False,
    )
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
const W = 1080, H = 1920, cv = document.getElementById('c'), g = cv.getContext('2d');
const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const lerp = (a, b, k) => a + (b - a) * k;
const sstep = (a, b, x) => {{ const k = clamp((x - a) / Math.max(1e-5, b - a)); return k * k * (3 - 2 * k); }};
const ease = (k) => (k = clamp(k), k < .5 ? 2 * k * k : 1 - Math.pow(-2 * k + 2, 2) / 2);
const FONT = 'Inter, system-ui, sans-serif';
const C = {{
  wall: '#8fab7c', skirt: '#e6c6a2', floor: '#f6dcc0', ink: '#14261b', green: '#2f5a3b', green2: '#3f6b47',
  wood: '#c97a35', woodT: '#dc8f45', woodD: '#a85c24', cream: '#fbf3e4', skin: '#f6b585', skinD: '#e79f6c', hair: '#3a2318',
  shirt: '#fbe8d0', shirtD: '#ecd2b4', tie: '#b81d24', tieD: '#8f1219', pants: '#1f2639', pantsD: '#2c3550',
  teal: '#2a9a8f', orange: '#ef7d1a', leaf: '#3d7a3a', leaf2: '#5c9a45', pot: '#e07b45', shadow: '#c29a77'
}};
function rr(x, y, w, h, r) {{ g.beginPath(); g.moveTo(x + r, y); g.arcTo(x + w, y, x + w, y + h, r); g.arcTo(x + w, y + h, x, y + h, r); g.arcTo(x, y + h, x, y, r); g.arcTo(x, y, x + w, y, r); g.closePath(); }}
function box(x, y, w, h, r, col) {{ rr(x, y, w, h, r); g.fillStyle = col; g.fill(); }}
function poly(p, col, rw = 0) {{ g.beginPath(); g.moveTo(p[0][0], p[0][1]); for (let i = 1; i < p.length; i++) g.lineTo(p[i][0], p[i][1]); g.closePath(); g.fillStyle = col; g.fill(); if (rw) {{ g.strokeStyle = col; g.lineWidth = rw; g.lineJoin = 'round'; g.stroke(); }} }}
function circ(x, y, r, col) {{ g.beginPath(); g.arc(x, y, r, 0, Math.PI * 2); g.fillStyle = col; g.fill(); }}
function seg(a, b, w, col) {{ g.strokeStyle = col; g.lineWidth = w; g.lineCap = 'round'; g.beginPath(); g.moveTo(a[0], a[1]); g.lineTo(b[0], b[1]); g.stroke(); }}
function leaf(x, y, len, wd, rot, c1, c2) {{
  g.save(); g.translate(x, y); g.rotate(rot);
  g.beginPath(); g.moveTo(0, 0); g.bezierCurveTo(wd, -len * .3, wd * .8, -len * .8, 0, -len); g.bezierCurveTo(-wd * .8, -len * .8, -wd, -len * .3, 0, 0); g.fillStyle = c1; g.fill();
  g.beginPath(); g.moveTo(0, 0); g.bezierCurveTo(wd, -len * .3, wd * .8, -len * .8, 0, -len); g.closePath(); g.fillStyle = c2; g.fill();
  g.restore();
}}
const curveY = (q) => 980 - Math.sin(q * Math.PI * 0.85) * 65 - q * 38;
const cvX = (q) => 160 + q * 170;
function windowArt(p) {{
  const arch = (i) => {{ g.beginPath(); g.moveTo(770 + i, 1250); g.lineTo(770 + i, 850); g.arc(960, 850, 190 - i, Math.PI, 0); g.lineTo(1150 - i, 1250); g.closePath(); }};
  arch(0); g.fillStyle = C.green2; g.fill();
  arch(28); g.save(); g.clip();
  g.fillStyle = '#fde0b0'; g.fillRect(760, 660, 400, 600);
  circ(885, 780 + 150 * p, 52, '#fdebc8');
  box(820, 1010, 70, 240, 0, '#cdb99a'); box(1000, 970, 80, 280, 0, '#c4ae8d'); box(900, 1060, 60, 190, 0, '#d6c4a6');
  for (let r = 0; r < 4; r++) for (let c = 0; c < 2; c++) {{ box(832 + c * 30, 1030 + r * 42, 14, 18, 2, '#e9d9ba'); box(1014 + c * 34, 990 + r * 50, 14, 18, 2, '#dcc9a6'); }}
  for (let i = 0; i < 10; i++) circ(790 + i * 40, 1200 + (i % 3) * 8, 38, '#7e9d55');
  box(790, 1215, 350, 40, 0, '#7e9d55');
  g.restore();
  box(953, 688, 14, 562, 0, C.green2); box(798, 893, 324, 14, 0, C.green2);
  box(756, 1246, 408, 18, 6, '#6f9a5d');
}}
function clock(t, p) {{
  const cx = 240, cy = 700; circ(cx, cy, 76, C.green); circ(cx, cy, 64, C.cream);
  for (let i = 0; i < 12; i++) {{ const a = i / 12 * 6.2832; seg([cx + Math.cos(a) * 49, cy + Math.sin(a) * 49], [cx + Math.cos(a) * 57, cy + Math.sin(a) * 57], 5, C.ink); }}
  const ah = p * 3.14 - 1.57, am = (t * 0.65) % 6.2832 - 1.57;
  seg([cx, cy], [cx + Math.cos(ah) * 33, cy + Math.sin(ah) * 33], 10, C.ink);
  seg([cx, cy], [cx + Math.cos(am) * 48, cy + Math.sin(am) * 48], 6, C.ink);
  circ(cx, cy, 8, C.orange);
}}
function poster(p) {{
  box(110, 790, 260, 270, 8, C.wood); box(122, 802, 236, 246, 4, C.cream);
  g.fillStyle = C.ink; g.font = `800 28px ${{FONT}}`; g.textAlign = 'left'; g.textBaseline = 'alphabetic'; g.fillText(CFG.metricLabel, 140, 838);
  g.strokeStyle = '#3b4a42'; g.lineWidth = 5; g.lineCap = 'round'; g.lineJoin = 'round';
  g.beginPath(); g.moveTo(148, 860); g.lineTo(148, 1030); g.lineTo(342, 1030); g.stroke();
  g.strokeStyle = C.teal; g.lineWidth = 9; g.beginPath();
  for (let q = 0; q <= 1.001; q += 0.05) q === 0 ? g.moveTo(cvX(q), curveY(q)) : g.lineTo(cvX(q), curveY(q));
  g.stroke();
  const dp = ease(clamp(p / 0.65));
  circ(cvX(dp), curveY(dp), 17, '#ffffff'); circ(cvX(dp), curveY(dp), 12, C.orange);
}}
function furniture(t, p) {{
  box(95, 1150, 120, 200, 44, '#3a3f45'); box(105, 1340, 150, 34, 14, '#2f343a'); box(168, 1374, 18, 66, 6, '#2f343a');
  box(110, 1436, 130, 14, 7, '#2f343a'); circ(124, 1468, 12, '#2a2d33'); circ(226, 1468, 12, '#2a2d33'); box(125, 1448, 100, 10, 5, '#2a2d33');
  box(640, 1236, 460, 26, 6, C.woodT); box(656, 1262, 430, 218, 0, C.wood); box(656, 1262, 430, 14, 0, C.woodD);
  box(662, 1440, 40, 40, 0, '#8a4a1c'); box(1040, 1440, 40, 40, 0, '#8a4a1c'); box(900, 1290, 160, 120, 10, C.woodD);
  box(940, 1218, 30, 18, 4, '#1e2024'); box(850, 1074, 210, 150, 14, '#2a2d33');
  const bars = [['#e0393e', 30 + 18 * Math.sin(t * 2)], ['#ef7d1a', 48 + 20 * p], ['#e8b830', 64 + 34 * p], ['#2a9a8f', 78 + 44 * ease(p)]];
  bars.forEach(([c, hh], i) => box(876 + i * 40, 1200 - hh, 26, hh, 3, c));
  box(760, 1190, 50, 46, 10, C.cream); g.strokeStyle = C.cream; g.lineWidth = 8; g.beginPath(); g.arc(812, 1212, 14, -1.3, 1.3); g.stroke();
  g.strokeStyle = 'rgba(255,255,255,.75)'; g.lineWidth = 6; g.lineCap = 'round';
  for (let i = 0; i < 3; i++) {{ const x = 772 + i * 14, s = Math.sin(t * 3 + i * 1.7) * 7; g.beginPath(); g.moveTo(x, 1180); g.bezierCurveTo(x + s, 1160, x - s, 1146, x + s * .6, 1128); g.stroke(); }}
  box(690, 1196, 40, 40, 8, '#f3e7d3'); seg([700, 1196], [696, 1162], 7, '#3b4a42'); seg([712, 1196], [714, 1158], 7, C.orange);
}}
function floorPlant(t) {{
  for (const [r, l] of [[-0.62, 220], [-0.25, 270], [0.1, 300], [0.45, 240]]) leaf(980, 1548, l, 56, r + 0.03 * Math.sin(t * 1.3 + r * 4), C.leaf2, C.leaf);
  poly([[930, 1540], [1030, 1540], [1015, 1640], [945, 1640]], C.pot, 14); box(924, 1530, 112, 26, 8, '#c9663a');
}}
function cornerLeaves(t) {{
  const s = Math.sin(t * 1.2) * 0.03;
  leaf(-10, 1935, 330, 90, 0.5 + s, C.leaf, '#2f6a34'); leaf(40, 1935, 250, 70, 0.1 + s, C.leaf2, C.leaf);
  leaf(1090, 1935, 340, 90, -0.55 - s, C.leaf, '#2f6a34'); leaf(1030, 1935, 240, 70, -0.15 - s, C.leaf2, C.leaf);
}}
const HX = 540, FY = 1650;
function ik(sx, sy, hx, hy, L, dir) {{
  const dx = hx - sx, dy = hy - sy, d0 = Math.hypot(dx, dy) || 1, d = Math.min(d0, 2 * L - 1);
  const a = d / 2, hh = Math.sqrt(Math.max(0, L * L - a * a)), ux = dx / d0, uy = dy / d0;
  return [sx + ux * a - uy * hh * dir, sy + uy * a + ux * hh * dir];
}}
function arm(S, H, E) {{
  const f = [E[0] + (H[0] - E[0]) * .45, E[1] + (H[1] - E[1]) * .45], f2 = [E[0] + (H[0] - E[0]) * .52, E[1] + (H[1] - E[1]) * .52];
  seg(E, H, 46, C.skin); seg(E, f, 66, C.shirt); seg(f, f2, 72, C.shirtD); seg(S, E, 70, C.shirt); circ(H[0], H[1], 30, C.skin);
}}
function head(st, t) {{
  circ(-66, -76, 17, C.skin); circ(66, -76, 17, C.skin); circ(-66, -76, 8, C.skinD); circ(66, -76, 8, C.skinD);
  g.beginPath(); g.ellipse(0, -80, 66, 74, 0, 0, 6.2832); g.fillStyle = C.skin; g.fill();
  for (const [x, y, r] of [[-52, -128, 32], [-18, -152, 40], [24, -154, 40], [56, -126, 32], [-66, -108, 24], [66, -108, 24]]) circ(x, y, r, C.hair);
  g.beginPath(); g.ellipse(0, -142, 64, 26, 0, 0, 6.2832); g.fillStyle = C.hair; g.fill();
  circ(-30, -178, 9, '#52332a'); circ(34, -184, 8, '#52332a');
  const lid = st.bl; const bd = lid * 6 - st.raise * 6;
  seg([-42, -98 + bd], [-10, -102 + bd], 9, C.hair); seg([42, -98 + bd], [10, -102 + bd], 9, C.hair);
  for (const ex of [-24, 24]) {{
    g.beginPath(); g.ellipse(ex, -70, 8, 10, 0, 0, 6.2832); g.fillStyle = '#1b1410'; g.fill();
    if (lid > 0.02) {{ g.fillStyle = C.skin; g.fillRect(ex - 11, -84, 22, 22 * clamp(lid)); }}
  }}
  g.strokeStyle = C.ink; g.lineWidth = 5; g.lineCap = 'round'; g.beginPath();
  if (st.talk > 0.25) {{
    g.ellipse(0, -34, 15, 7 + 9 * st.talk, 0, 0, 6.2832); g.fillStyle = '#7a2a2a'; g.fill();
  }} else {{
    g.moveTo(-18, -36); g.quadraticCurveTo(0, -20, 18, -36); g.stroke();
  }}
}}
function hero(t, st) {{
  g.save(); g.translate(HX, FY);
  g.beginPath(); g.ellipse(0, 4, 190, 26, 0, 0, 6.2832); g.fillStyle = C.shadow; g.fill();
  poly([[-6, -335], [-112, -335], [-100, -44], [-30, -44]], C.pants, 16); poly([[6, -335], [112, -335], [100, -44], [30, -44]], C.pants, 16);
  poly([[-104, -90], [-28, -90], [-30, -44], [-100, -44]], C.pantsD, 12); poly([[104, -90], [28, -90], [30, -44], [100, -44]], C.pantsD, 12);
  box(-132, -46, 106, 46, 22, '#1a1a1a'); box(26, -46, 106, 46, 22, '#1a1a1a');
  const br = 2.5 * Math.sin(t * 2.4), sw = 4 * Math.sin(t * 1.1);
  g.translate(sw, br);
  poly([[-118, -650], [118, -650], [112, -325], [-112, -325]], C.shirt, 28); poly([[62, -640], [118, -650], [112, -325], [72, -325]], C.shirtD, 6);
  box(-114, -347, 228, 26, 6, '#15171c'); box(-16, -345, 32, 22, 4, '#8b8f98');
  box(-28, -704, 56, 76, 16, C.skinD);
  poly([[-14, -606], [14, -606], [26, -420], [0, -392], [-26, -420]], C.tie, 4); poly([[0, -606], [14, -606], [26, -420], [0, -392]], C.tieD, 4);
  poly([[-18, -642], [18, -642], [14, -604], [-14, -604]], C.tie, 4);
  poly([[-6, -632], [-60, -676], [-64, -638], [-14, -596]], '#fff6e8', 6); poly([[6, -632], [60, -676], [64, -638], [14, -596]], '#fff6e8', 6);
  const rot = 0.04 * Math.sin(t * 1.5);
  g.save(); g.translate(0, -690); g.rotate(rot); head(st, t); g.restore();
  const Sl = [-118, -622], Sr = [118, -622];
  const hl = [-152 + 8 * Math.sin(t * 2.1), -335 - 30 * st.gest];
  const hrRest = [152 + 6 * Math.sin(t * 2.1 + 1), -335], hrUp = [210 + 14 * Math.sin(t * 3.1), -590];
  const hr = [lerp(hrRest[0], hrUp[0], st.gest), lerp(hrRest[1], hrUp[1], st.gest)];
  arm(Sl, hl, ik(Sl[0], Sl[1], hl[0], hl[1], 150, 1));
  arm(Sr, hr, ik(Sr[0], Sr[1], hr[0], hr[1], 150, -1));
  g.restore();
}}
function title(t) {{
  g.fillStyle = C.ink; g.textAlign = 'center'; g.textBaseline = 'alphabetic';
  g.save(); g.letterSpacing = '-2px'; let fs = 78; g.font = `900 ${{fs}}px ${{FONT}}`;
  while (fs > 46 && Math.max(g.measureText(CFG.line1).width, g.measureText(CFG.line2).width) > 860) {{ fs--; g.font = `900 ${{fs}}px ${{FONT}}`; }}
  g.fillText(CFG.line1, W / 2, 370);
  if (CFG.line2) g.fillText(CFG.line2, W / 2, 370 + fs * 1.15);
  g.restore();
  const a = sstep(0.4, 1.0, t);
  if (a > 0) {{
    g.save(); g.globalAlpha = a; let ss = 42; g.font = `700 ${{ss}}px ${{FONT}}`;
    while (ss > 26 && g.measureText(CFG.answerPill).width > 800) {{ ss--; g.font = `700 ${{ss}}px ${{FONT}}`; }}
    const w = g.measureText(CFG.answerPill).width + 64, y = 550 + (1 - a) * 8;
    g.fillStyle = 'rgba(20,38,27,.16)'; rr(W / 2 - w / 2 + 5, y - 38 + 7, w, 76, 38); g.fill();
    g.fillStyle = C.cream; rr(W / 2 - w / 2, y - 38, w, 76, 38); g.fill();
    g.fillStyle = C.green; g.textBaseline = 'middle'; g.fillText(CFG.answerPill, W / 2, y + 2); g.restore();
  }}
}}
function bubble(cx, cy, text, a, tx, ty) {{
  if (a <= 0) return; g.save(); g.globalAlpha = a; g.font = `800 50px ${{FONT}}`;
  const w = Math.max(180, g.measureText(text).width + 64), h = 90;
  g.fillStyle = 'rgba(20,38,27,.18)'; rr(cx - w / 2 + 6, cy - h / 2 + 8, w, h, 45); g.fill();
  g.fillStyle = '#fff'; rr(cx - w / 2, cy - h / 2, w, h, 45); g.fill();
  poly([[cx - 16, cy + h / 2 - 4], [tx, ty], [cx + 16, cy + h / 2 - 4]], '#fff', 6);
  g.fillStyle = C.ink; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(text, cx, cy + 3); g.restore();
}}
window.seek = function (t) {{
  g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, W, H);
  const p = clamp(t / CFG.duration);
  const st = {{
    bl: ((t + 0.9) % 2.6) < 0.12 ? 1 : 0,
    talk: 0.5 + 0.5 * Math.sin(t * 9.5),
    gest: sstep(0.18, 0.32, p) * (1 - sstep(0.82, 0.94, p)),
    raise: sstep(0.22, 0.35, p),
  }};
  g.fillStyle = C.wall; g.fillRect(0, 0, W, 1480); g.fillStyle = C.floor; g.fillRect(0, 1480, W, H - 1480); g.fillStyle = C.skirt; g.fillRect(0, 1480, W, 14);
  windowArt(p); clock(t, p); poster(p); furniture(t, p); floorPlant(t);
  hero(t, st);
  const bubA = sstep(0.24, 0.32, p) * (1 - sstep(0.68, 0.78, p));
  bubble(540, 690, CFG.bubbleText, bubA, HX, 764);
  cornerLeaves(t); title(t);
}};
window.seek(0);
</script></body></html>"""


def build_stick_figure_html(spec: dict[str, str], duration_s: float) -> str:
    """Build self-contained 1080x1920 stick-figure Canvas 2D animation with window.DURATION & window.seek(t)."""
    dur = max(2.0, round(float(duration_s), 2))
    cfg_json = json.dumps(
        {
            "duration": dur,
            "line1": spec.get("line1") or "How Does This",
            "line2": spec.get("line2") or "Actually Work?",
            "answerPill": spec.get("answer_pill") or "Follow the real shift step by step",
            "bubbleText": spec.get("bubble_text") or "Whoa!",
            "metricLabel": spec.get("metric_label") or "SIGNAL",
        },
        ensure_ascii=False,
    )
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
const W = 1080, H = 1920, cv = document.getElementById('c'), g = cv.getContext('2d');
const INK = '#16171c', LW = 13, FONT = 'Inter, system-ui, sans-serif';
const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const lerp = (a, b, k) => a + (b - a) * k;
const sstep = (a, b, x) => {{ const k = clamp((x - a) / Math.max(1e-5, b - a)); return k * k * (3 - 2 * k); }};
const ease = (k) => (k = clamp(k), k < .5 ? 2 * k * k : 1 - Math.pow(-2 * k + 2, 2) / 2);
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
function rr(x, y, w, h, r) {{
  g.beginPath(); g.moveTo(x + r, y); g.arcTo(x + w, y, x + w, y + h, r); g.arcTo(x + w, y + h, x, y + h, r);
  g.arcTo(x, y + h, x, y, r); g.arcTo(x, y, x + w, y, r); g.closePath();
}}
function cloud(x, y, s) {{
  g.save(); g.translate(x, y); g.scale(s, s);
  g.fillStyle = '#ffffff'; g.strokeStyle = INK; g.lineWidth = 7 / s * 0.9; g.lineJoin = 'round';
  g.beginPath(); g.moveTo(-78, 30); g.arc(-50, 6, 28, Math.PI * 0.62, Math.PI * 1.45);
  g.arc(-8, -14, 40, Math.PI * 1.08, Math.PI * 1.88); g.arc(46, 6, 30, Math.PI * 1.32, Math.PI * 0.42);
  g.lineTo(-58, 34); g.quadraticCurveTo(-80, 34, -78, 30); g.closePath(); g.fill(); g.stroke();
  g.restore();
}}
function bubble(cx, by, text, a) {{
  if (a <= 0) return;
  g.save(); g.globalAlpha = a; g.font = `700 54px ${{FONT}}`;
  const tw = g.measureText(text).width, w = Math.max(180, tw + 60), h = 92;
  const x = cx - w / 2, y = by - h;
  g.fillStyle = '#ffffff'; g.strokeStyle = INK; g.lineWidth = 7; g.lineJoin = 'round';
  rr(x, y, w, h, h / 2); g.fill(); g.stroke();
  g.beginPath(); g.moveTo(cx - 14, y + h - 3); g.lineTo(cx, y + h + 22); g.lineTo(cx + 14, y + h - 3); g.fill(); g.stroke();
  g.fillStyle = '#ffffff'; g.fillRect(cx - 12, y + h - 9, 24, 8);
  g.fillStyle = INK; g.textAlign = 'center'; g.textBaseline = 'middle';
  g.fillText(text, cx, y + h / 2 + 2);
  g.restore();
}}
function board(t, p) {{
  const bx = 560, by = 780, bw = 400, bh = 360;
  line([[bx + 90, by + bh], [bx + 55, 1460]], 12, INK);
  line([[bx + bw - 90, by + bh], [bx + bw - 55, 1460]], 12, INK);
  g.fillStyle = '#ffffff'; g.strokeStyle = INK; g.lineWidth = 10; g.lineJoin = 'round';
  rr(bx, by, bw, bh, 24); g.fill(); g.stroke();
  g.fillStyle = INK; g.font = `900 32px ${{FONT}}`; g.textAlign = 'left'; g.fillText(CFG.metricLabel, bx + 34, by + 58);
  line([[bx + 38, by + 95], [bx + 38, by + bh - 48], [bx + bw - 38, by + bh - 48]], 7, INK);
  const progress = ease(clamp(p / 0.72));
  const cols = ['#ef7d1a', '#2a9a8f', '#3d6fd1', '#e0393e'];
  for (let i = 0; i < 4; i++) {{
    const hMax = 75 + i * 44;
    const hNow = hMax * clamp((progress - i * 0.12) / 0.45);
    g.fillStyle = cols[i]; g.strokeStyle = INK; g.lineWidth = 5;
    const rx = bx + 64 + i * 76, ry = by + bh - 48 - hNow;
    if (hNow > 4) {{ rr(rx, ry, 46, hNow, 6); g.fill(); g.stroke(); }}
  }}
  // Dotted pointer arrow from hero to board
  const arrowP = clamp((p - 0.12) / 0.25);
  if (arrowP > 0) {{
    g.save(); g.strokeStyle = '#e0393e'; g.lineWidth = 8; g.setLineDash([16, 14]); g.lineCap = 'round';
    g.beginPath(); g.moveTo(410, 1020); g.quadraticCurveTo(480, 930, lerp(410, 550, arrowP), lerp(1020, 910, arrowP)); g.stroke();
    g.restore();
  }}
}}
function stickHero(t, p) {{
  const fx = 290, fy = 1460;
  const sway = Math.sin(t * 2.2) * 5;
  const hip = [fx, fy - 245], neck = [fx + sway, fy - 440], headC = [fx + sway, fy - 515];
  g.fillStyle = 'rgba(22,23,28,0.14)'; g.beginPath(); g.ellipse(fx, fy + 6, 115, 16, 0, 0, Math.PI * 2); g.fill();
  // Legs (planted)
  limb(hip[0], hip[1], fx - 54, fy, 260, -1);
  limb(hip[0], hip[1], fx + 54, fy, 260, 1);
  // Torso
  line([hip, neck], LW + 2);
  // Arms (left hip, right gesturing toward chart)
  const reach = sstep(0.15, 0.35, p) * (1 - sstep(0.85, 0.96, p));
  limb(neck[0], neck[1] + 24, fx - 95, hip[1] + 15, 220, -1);
  limb(neck[0], neck[1] + 24, lerp(fx + 95, 515, reach), lerp(hip[1] + 15, 955 + Math.sin(t * 4) * 14, reach), 255, 1);
  // Round head + thick black outline
  g.fillStyle = '#ffffff'; g.strokeStyle = INK; g.lineWidth = 10;
  g.beginPath(); g.arc(headC[0], headC[1], 68, 0, Math.PI * 2); g.fill(); g.stroke();
  // Red cap hero accent
  g.fillStyle = '#e0393e'; g.strokeStyle = INK; g.lineWidth = 8;
  g.beginPath(); g.arc(headC[0], headC[1] - 24, 66, Math.PI, 0); g.closePath(); g.fill(); g.stroke();
  rr(headC[0] - 66, headC[1] - 32, 165, 16, 8); g.fill(); g.stroke();
  // Face (blink + talking mouth)
  const blink = ((t + 0.7) % 2.8) < 0.12;
  g.fillStyle = INK;
  for (const ex of [-22, 24]) {{
    if (blink) line([[headC[0] + ex - 9, headC[1] - 2], [headC[0] + ex + 9, headC[1] - 2]], 6);
    else {{ g.beginPath(); g.arc(headC[0] + ex, headC[1] - 2, 7.5, 0, Math.PI * 2); g.fill(); }}
  }}
  const talk = 0.5 + 0.5 * Math.sin(t * 10);
  g.strokeStyle = INK; g.lineWidth = 6; g.beginPath();
  if (talk > 0.3) {{ g.ellipse(headC[0] + 4, headC[1] + 28, 13, 5 + 8 * talk, 0, 0, Math.PI * 2); g.fill(); }}
  else {{ g.arc(headC[0] + 2, headC[1] + 20, 18, 0.2, Math.PI - 0.2); g.stroke(); }}
}}
function titleAndAnswer(t) {{
  g.fillStyle = INK; g.textAlign = 'center'; g.textBaseline = 'alphabetic';
  let fs = 78; g.font = `900 ${{fs}}px ${{FONT}}`;
  while (fs > 46 && Math.max(g.measureText(CFG.line1).width, g.measureText(CFG.line2).width) > 860) {{ fs--; g.font = `900 ${{fs}}px ${{FONT}}`; }}
  g.fillText(CFG.line1, W / 2, 370);
  if (CFG.line2) g.fillText(CFG.line2, W / 2, 370 + fs * 1.15);
  const a = sstep(0.35, 0.9, t);
  if (a > 0) {{
    g.save(); g.globalAlpha = a; let ss = 42; g.font = `700 ${{ss}}px ${{FONT}}`;
    while (ss > 26 && g.measureText(CFG.answerPill).width > 820) {{ ss--; g.font = `700 ${{ss}}px ${{FONT}}`; }}
    g.fillStyle = '#1d4ed8'; g.textBaseline = 'middle';
    g.fillText(CFG.answerPill, W / 2, 540);
    g.restore();
  }}
}}
window.seek = function (t) {{
  g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, W, H);
  const p = clamp(t / CFG.duration);
  const gr = g.createLinearGradient(0, 0, 0, H);
  gr.addColorStop(0, '#8fcffd'); gr.addColorStop(0.55, '#b4e0fb'); gr.addColorStop(1, '#e3f5fd');
  g.fillStyle = gr; g.fillRect(0, 0, W, H);
  const clouds = [[160, 650, 0.95, 38], [620, 690, 0.8, 28], [920, 620, 0.9, 44]];
  for (const [cx, cy, sc, vel] of clouds) {{
    const x = ((cx + vel * t + 140) % (W + 280)) - 140;
    cloud(x, cy, sc);
  }}
  // Ground + kerb + road dashes
  const FY = 1460;
  g.fillStyle = '#d1d5db'; g.fillRect(0, FY, W, 28);
  line([[0, FY], [W, FY]], 8, INK);
  line([[0, FY + 28], [W, FY + 28]], 6, INK);
  g.fillStyle = '#6b7280'; g.fillRect(0, FY + 28, W, H - FY - 28);
  g.fillStyle = '#ffffff';
  for (let i = -1; i < 6; i++) {{
    const rx = ((i * 240 - t * 90) % 1440 + 1440) % 1440 - 160;
    rr(rx, FY + 150, 110, 20, 8); g.fill();
  }}
  board(t, p);
  stickHero(t, p);
  const bubA = sstep(0.28, 0.36, p) * (1 - sstep(0.75, 0.85, p));
  bubble(300, 820, CFG.bubbleText, bubA);
  titleAndAnswer(t);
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
            # Wait for seek() definition on page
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
                shot = cdp_call(ws, "Page.captureScreenshot", {"format": "jpeg", "quality": 90})
                jpeg_bytes = base64.b64decode(shot["data"])
                ffmpeg_proc.stdin.write(jpeg_bytes)
            ffmpeg_proc.stdin.close()
            ffmpeg_proc.wait(timeout=120)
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
    spec: dict[str, str],
    style: str,
    out_mp4: Path,
    duration_s: float,
    *,
    fps: int = 15,
) -> Path:
    """Fast deterministic OpenCV fallback matching flat-vector or stick-figure palettes."""
    w, h = 1080, 1920
    n_frames = max(2, int(round(duration_s * fps)))
    is_stick = style == "stick_figure"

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
            p = min(1.0, max(0.0, t / max(0.5, duration_s)))
            if is_stick:
                frame = np.full((h, w, 3), (253, 223, 180), dtype=np.uint8)
                cv2.rectangle(frame, (0, 1460), (w, h), (128, 114, 107), -1)
                cv2.line(frame, (0, 1460), (w, 1460), (28, 23, 22), 8)
                # Clouds + Stick figure
                cx = int((200 + t * 40) % (w + 100))
                cv2.circle(frame, (cx, 660), 48, (255, 255, 255), -1)
                cv2.circle(frame, (cx, 660), 48, (28, 23, 22), 5)
                cv2.circle(frame, (300, 945), 65, (255, 255, 255), -1)
                cv2.circle(frame, (300, 945), 65, (28, 23, 22), 9)
                cv2.line(frame, (300, 1010), (300, 1240), (28, 23, 22), 12)
                cv2.line(frame, (300, 1240), (245, 1460), (28, 23, 22), 12)
                cv2.line(frame, (300, 1240), (355, 1460), (28, 23, 22), 12)
                bar_h = int(40 + 180 * p)
                cv2.rectangle(frame, (580, 800), (960, 1180), (255, 255, 255), -1)
                cv2.rectangle(frame, (580, 800), (960, 1180), (28, 23, 22), 8)
                cv2.rectangle(frame, (680, 1140 - bar_h), (760, 1140), (62, 57, 224), -1)
            else:
                frame = np.full((h, w, 3), (124, 171, 143), dtype=np.uint8)
                cv2.rectangle(frame, (0, 1480), (w, h), (192, 220, 246), -1)
                cv2.rectangle(frame, (110, 790), (370, 1060), (228, 243, 251), -1)
                cv2.circle(frame, (int(160 + 170 * p), int(980 - 70 * p)), 14, (26, 125, 239), -1)
                cv2.circle(frame, (540, 955), 68, (133, 181, 246), -1)
                cv2.rectangle(frame, (440, 1030), (640, 1340), (208, 232, 251), -1)
                cv2.rectangle(frame, (526, 1040), (554, 1260), (36, 29, 184), -1)
                cv2.rectangle(frame, (450, 1340), (630, 1640), (57, 38, 31), -1)

            cv2.putText(frame, spec.get("line1", "")[:26], (110, 360), cv2.FONT_HERSHEY_DUPLEX, 1.9, (27, 38, 20), 4, cv2.LINE_AA)
            if spec.get("line2"):
                cv2.putText(frame, spec.get("line2", "")[:26], (110, 445), cv2.FONT_HERSHEY_DUPLEX, 1.9, (27, 38, 20), 4, cv2.LINE_AA)
            cv2.putText(frame, spec.get("answer_pill", "")[:46], (110, 540), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (59, 90, 47), 2, cv2.LINE_AA)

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
    allow_browser: bool = True,
) -> tuple[Path, dict[str, str], bool]:
    """Render an animated 1080x1920 flat-vector or stick-figure backdrop MP4 synced to duration_s."""
    norm_style = style if style in ANIMATION_STYLES else "flat_vector"
    spec = extract_animation_scene_spec(script_text, title=title, style=norm_style)
    html = build_flat_vector_html(spec, duration_s) if norm_style == "flat_vector" else build_stick_figure_html(spec, duration_s)
    used_browser = False
    if allow_browser:
        used_browser = _render_via_chrome_cdp(html, out_mp4, duration_s, fps=20)
    if not used_browser:
        _render_animated_cv2_fallback(spec, norm_style, out_mp4, duration_s, fps=15)
    return out_mp4, spec, used_browser
