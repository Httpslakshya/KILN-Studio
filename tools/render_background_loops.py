"""Build seamless 9:16 (1080x1920) looping ambient background MP4s and PNG thumbnails.

Generates visual_assets/backgrounds/backgrounds.json plus 8 deterministic loop MP4s (<8 MB each).
Uses OpenCV + NumPy when installed (with pure FFmpeg geq fallback) for zero external browser
requirement and exact cyclic loop seams.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.utils.subprocess_utils import windows_no_window_kwargs  # noqa: E402

BG_DIR = ROOT / "visual_assets" / "backgrounds"

PRESETS = [
    {
        "id": "navy_drift",
        "name": "Dark Navy Drift",
        "mood": "Authoritative / Tech",
        "pattern": "aurora",
        "colors": ["#080D1A", "#152548", "#3B82F6"],
        "loop_seconds": 6,
    },
    {
        "id": "neon_flow",
        "name": "Neon Purple Flow",
        "mood": "Viral / AI",
        "pattern": "blobs",
        "colors": ["#0D081D", "#4C1D95", "#EC4899"],
        "loop_seconds": 6,
    },
    {
        "id": "emerald_grid",
        "name": "Emerald Terminal Grid",
        "mood": "Developer / Hacker",
        "pattern": "grid",
        "colors": ["#051410", "#064E3B", "#10B981"],
        "loop_seconds": 6,
    },
    {
        "id": "warm_sunset",
        "name": "Warm Sunset Ember",
        "mood": "Storytelling / Creator",
        "pattern": "aurora",
        "colors": ["#180A08", "#7C2D12", "#F97316"],
        "loop_seconds": 6,
    },
    {
        "id": "obsidian_pulse",
        "name": "Obsidian Gold Pulse",
        "mood": "Finance / Luxury",
        "pattern": "rings",
        "colors": ["#0A0A0D", "#292214", "#E8B923"],
        "loop_seconds": 6,
    },
    {
        "id": "cobalt_wave",
        "name": "Electric Cobalt Wave",
        "mood": "SaaS / Growth",
        "pattern": "blobs",
        "colors": ["#071230", "#1E3A8A", "#38BDF8"],
        "loop_seconds": 6,
    },
    {
        "id": "cyber_particles",
        "name": "Cyber Cyan Field",
        "mood": "Breaking / Future",
        "pattern": "particles",
        "colors": ["#060A14", "#164E63", "#22D3EE"],
        "loop_seconds": 6,
    },
    {
        "id": "mono_grain",
        "name": "Monochrome Mist",
        "mood": "Editorial / Minimal",
        "pattern": "aurora",
        "colors": ["#0B0B0E", "#1F2028", "#9CA3AF"],
        "loop_seconds": 6,
    },
]


def _hex_to_bgr(hx: str) -> tuple[int, int, int]:
    h = hx.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return b, g, r


def _render_ffmpeg_fallback(preset: dict, out_mp4: Path, out_thumb: Path) -> None:
    dur = int(preset.get("loop_seconds", 6))
    c0 = preset["colors"][0]
    c1 = preset["colors"][1]
    vf = (
        f"color=c={c0}:s=540x960:d={dur}:r=30[base];"
        f"color=c={c1}:s=540x960:d={dur}:r=30,format=rgba,"
        f"geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':a='120+80*sin(2*PI*T/{dur}+Y/240)'[ov];"
        f"[base][ov]overlay=0:0:shortest=1,scale=1080:1920:flags=bicubic,format=yuv420p"
    )
    subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-nostdin",
            "-filter_complex", vf,
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "24",
            "-movflags", "+faststart", str(out_mp4),
        ],
        check=True, capture_output=True, timeout=180, **windows_no_window_kwargs(),
    )
    subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-nostdin",
            "-ss", "1.0", "-i", str(out_mp4), "-vframes", "1", "-vf", "scale=360:640",
            str(out_thumb),
        ],
        check=True, capture_output=True, timeout=30, **windows_no_window_kwargs(),
    )


def _render_procedural_loop(preset: dict, out_mp4: Path, out_thumb: Path) -> None:
    try:
        import cv2
        import numpy as np
    except ImportError:
        _render_ffmpeg_fallback(preset, out_mp4, out_thumb)
        return

    w, h = 270, 480
    fps = 30
    duration = int(preset.get("loop_seconds", 6))
    total_frames = fps * duration
    c0 = np.array(_hex_to_bgr(preset["colors"][0]), dtype=np.float32)
    c1 = np.array(_hex_to_bgr(preset["colors"][1]), dtype=np.float32)
    c2 = np.array(_hex_to_bgr(preset["colors"][2]), dtype=np.float32)
    seed = int(hashlib.md5(preset["id"].encode("utf-8")).hexdigest()[:8], 16)
    rng = np.random.default_rng(seed)

    y_grid, x_grid = np.mgrid[0:h, 0:w].astype(np.float32)
    xn = x_grid / w
    yn = y_grid / h
    blob_phases = rng.uniform(0, 2 * math.pi, size=(6, 2))
    particle_xy = rng.uniform(0.05, 0.95, size=(28, 2))
    particle_rad = rng.uniform(2.5, 6.0, size=28)

    with tempfile.TemporaryDirectory(prefix=f"bg_{preset['id']}_") as tmp_dir:
        tmp = Path(tmp_dir)
        for frame_idx in range(total_frames):
            theta = (2.0 * math.pi * frame_idx) / total_frames
            pattern = preset["pattern"]

            if pattern in {"aurora", "blobs"}:
                cx1 = 0.5 + 0.28 * math.cos(theta + blob_phases[0, 0])
                cy1 = 0.35 + 0.22 * math.sin(theta + blob_phases[0, 1])
                cx2 = 0.5 + 0.30 * math.sin(theta + blob_phases[1, 0])
                cy2 = 0.72 + 0.18 * math.cos(theta + blob_phases[1, 1])
                d1 = np.exp(-((xn - cx1) ** 2 / 0.14 + (yn - cy1) ** 2 / 0.12))[..., None]
                d2 = np.exp(-((xn - cx2) ** 2 / 0.18 + (yn - cy2) ** 2 / 0.15))[..., None] * 0.78
                frame = np.clip(c0 + (c1 - c0) * d1 + (c2 - c0) * d2, 0, 255).astype(np.uint8)
            else:
                t_base = ((0.30 + 0.45 * np.sin(yn * math.pi)) * 0.65)[..., None]
                frame = np.clip(c0 * (1.0 - t_base) + c1 * t_base, 0, 255).astype(np.uint8)
                overlay = np.zeros_like(frame)
                accent_tuple = tuple(int(v) for v in c2)
                if pattern == "grid":
                    step = 24
                    shift_y = int((frame_idx / total_frames) * step)
                    for gx in range(0, w, step):
                        cv2.line(overlay, (gx, 0), (gx, h), accent_tuple, 1)
                    for gy in range(-step, h + step, step):
                        yy = gy + shift_y
                        cv2.line(overlay, (0, yy), (w, yy), accent_tuple, 1)
                    glow_y = int((0.5 + 0.30 * math.sin(theta)) * h)
                    cv2.circle(overlay, (w // 2, glow_y), 75, accent_tuple, -1)
                    overlay = cv2.GaussianBlur(overlay, (21, 21), 0)
                    frame = cv2.addWeighted(frame, 1.0, overlay, 0.25, 0)
                elif pattern == "rings":
                    for ring_i in range(4):
                        phase = (frame_idx / total_frames + ring_i / 4.0) % 1.0
                        rad = int(20 + phase * 180)
                        fade = max(0.08, 1.0 - phase)
                        col = tuple(int(v * fade) for v in accent_tuple)
                        cv2.circle(overlay, (w // 2, h // 2), rad, col, 2)
                    overlay = cv2.GaussianBlur(overlay, (9, 9), 0)
                    frame = cv2.addWeighted(frame, 1.0, overlay, 0.55, 0)
                else:  # particles
                    for idx_p in range(len(particle_xy)):
                        px = int(((particle_xy[idx_p, 0] + 0.08 * math.cos(theta + idx_p)) % 1.0) * w)
                        py = int(((particle_xy[idx_p, 1] - (frame_idx / total_frames)) % 1.0) * h)
                        cv2.circle(overlay, (px, py), int(particle_rad[idx_p]), accent_tuple, -1)
                    overlay = cv2.GaussianBlur(overlay, (13, 13), 0)
                    frame = cv2.addWeighted(frame, 1.0, overlay, 0.55, 0)

            cv2.imwrite(str(tmp / f"frame_{frame_idx:04d}.png"), frame)
            if frame_idx == 15:
                thumb = cv2.resize(frame, (360, 640), interpolation=cv2.INTER_CUBIC)
                cv2.imwrite(str(out_thumb), thumb)

        subprocess.run(
            [
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-nostdin",
                "-framerate", str(fps),
                "-i", str(tmp / "frame_%04d.png"),
                "-vf", "scale=1080:1920:flags=bicubic,format=yuv420p",
                "-c:v", "libx264", "-preset", "medium", "-crf", "24",
                "-movflags", "+faststart", str(out_mp4),
            ],
            check=True,
            capture_output=True,
            timeout=180,
            **windows_no_window_kwargs(),
        )


def main(force: bool = False) -> list[dict]:
    BG_DIR.mkdir(parents=True, exist_ok=True)
    manifest: list[dict] = []
    for preset in PRESETS:
        mp4_name = f"{preset['id']}.mp4"
        thumb_name = f"{preset['id']}.png"
        out_mp4 = BG_DIR / mp4_name
        out_thumb = BG_DIR / thumb_name
        if force or not out_mp4.is_file() or not out_thumb.is_file():
            print(f"Rendering {preset['id']} -> {mp4_name}")
            _render_procedural_loop(preset, out_mp4, out_thumb)
        manifest.append({
            "id": preset["id"],
            "name": preset["name"],
            "mood": preset["mood"],
            "colors": preset["colors"],
            "file": mp4_name,
            "thumbnail": thumb_name,
            "loop_seconds": preset["loop_seconds"],
        })
    manifest_path = BG_DIR / "backgrounds.json"
    manifest_path.write_text(json.dumps({"backgrounds": manifest}, indent=2), encoding="utf-8")
    print(f"Saved {len(manifest)} backgrounds to {manifest_path}")
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    main(force=args.force)
