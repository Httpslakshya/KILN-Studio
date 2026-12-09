"""Procedural royalty-free transition whooshes, UI pops, ticks, and chimes for animated Reels."""
from __future__ import annotations

import math
import random
import struct
import wave
from pathlib import Path
from typing import Any


SAMPLE_RATE = 44100


def _clamp16(val: float) -> int:
    return max(-32767, min(32767, int(round(val * 32767.0))))


def _mix_into(buf: list[float], start_s: float, clip: list[float], gain: float = 1.0) -> None:
    idx0 = max(0, int(round(start_s * SAMPLE_RATE)))
    for i, s in enumerate(clip):
        j = idx0 + i
        if j >= len(buf):
            break
        buf[j] += s * gain


def _gen_whoosh(duration_s: float = 0.30, seed: int = 11) -> list[float]:
    """Soft airy sweep for scene transitions."""
    rng = random.Random(seed)
    n = max(1, int(duration_s * SAMPLE_RATE))
    out: list[float] = []
    lp = 0.0
    prev_lp = 0.0
    for i in range(n):
        u = i / n
        env = math.sin(math.pi * u) ** 1.4
        # Sweep low-pass cutoff up then down cleanly
        cutoff = 0.03 + 0.16 * math.sin(math.pi * u)
        noise = rng.uniform(-1.0, 1.0)
        lp += cutoff * (noise - lp)
        # Subtle warm low body
        body = math.sin(2 * math.pi * (95 + 140 * math.sin(math.pi * u)) * (i / SAMPLE_RATE)) * 0.22
        hp_diff = lp - prev_lp * 0.88
        prev_lp = lp
        out.append((hp_diff * 0.9 + body) * env)
    return out


def _gen_pop(duration_s: float = 0.095) -> list[float]:
    """Crisp UI bubble / card pop-in sound."""
    n = max(1, int(duration_s * SAMPLE_RATE))
    out: list[float] = []
    phase = 0.0
    for i in range(n):
        u = i / n
        freq = 360.0 + 480.0 * (u ** 0.55)
        phase += 2 * math.pi * freq / SAMPLE_RATE
        env = math.exp(-u * 6.5) * math.sin(min(1.0, u * 6.0) * math.pi * 0.5)
        out.append(math.sin(phase) * env * 0.75)
    return out


def _gen_tick(duration_s: float = 0.045) -> list[float]:
    """Subtle mechanical UI click for checklists, clocks & code steps."""
    n = max(1, int(duration_s * SAMPLE_RATE))
    out: list[float] = []
    for i in range(n):
        u = i / n
        t = i / SAMPLE_RATE
        env = math.exp(-u * 14.0)
        tone = math.sin(2 * math.pi * 1350.0 * t) + 0.5 * math.sin(2 * math.pi * 2400.0 * t)
        out.append(tone * env * 0.35)
    return out


def _gen_chime(duration_s: float = 0.42) -> list[float]:
    """Warm subtle harmonic payoff ding for final beat."""
    n = max(1, int(duration_s * SAMPLE_RATE))
    out: list[float] = []
    for i in range(n):
        u = i / n
        t = i / SAMPLE_RATE
        attack = min(1.0, u * 18.0)
        decay = math.exp(-u * 4.2)
        s = (
            0.55 * math.sin(2 * math.pi * 880.0 * t)
            + 0.35 * math.sin(2 * math.pi * 1318.5 * t)
            + 0.18 * math.sin(2 * math.pi * 1760.0 * t)
        )
        out.append(s * attack * decay * 0.55)
    return out


def _mix_music_bed(buf: list[float], total_dur: float, *, gain: float = 0.055) -> None:
    """Blend a gentle procedural warm chord bed (zero external samples) underneath narration."""
    chords = (
        (220.0, 261.63, 329.63),  # Am
        (174.61, 220.0, 261.63),  # F
        (196.0, 246.94, 293.66),  # G
        (164.81, 246.94, 329.63), # Em
    )
    bar_s = 2.0
    fade_s = min(0.6, total_dur * 0.15)
    n = len(buf)
    for i in range(n):
        t = i / SAMPLE_RATE
        chord = chords[int(t // bar_s) % len(chords)]
        bar_u = (t % bar_s) / bar_s
        pulse = 0.72 + 0.28 * math.sin(math.pi * bar_u)
        edge = min(1.0, t / max(0.05, fade_s), max(0.0, (total_dur - t) / max(0.05, fade_s)))
        pad = sum(math.sin(2 * math.pi * f * t) for f in chord) / 3.0
        sub = 0.35 * math.sin(2 * math.pi * (chord[0] * 0.5) * t)
        buf[i] += (pad + sub) * pulse * edge * gain


def render_storyboard_sfx_wav(
    beats: list[dict[str, Any]],
    total_dur: float,
    out_wav: Path,
    *,
    include_sfx: bool = True,
    include_music_bed: bool = False,
) -> Path:
    """Render a full-duration WAV track of subtle whooshes, UI pops, ticks, chime & optional chord bed."""
    dur = max(1.0, float(total_dur))
    total_samples = int(math.ceil(dur * SAMPLE_RATE))
    buf = [0.0] * total_samples

    if include_sfx:
        whoosh = _gen_whoosh()
        pop = _gen_pop()
        tick = _gen_tick()
        chime = _gen_chime()

        for idx, beat in enumerate(beats):
            t0 = float(beat.get("start_s", 0.0))
            t1 = float(beat.get("end_s", dur))
            b_dur = max(0.4, t1 - t0)

            _mix_into(buf, 0.04 if idx == 0 else max(0.0, t0 - 0.10), whoosh, gain=0.22 if idx == 0 else 0.34)
            if beat.get("bubble_text"):
                _mix_into(buf, t0 + b_dur * 0.24, pop, gain=0.28)
            if beat.get("prop_type") in {"checklist", "laptop_code", "clock_timer"}:
                _mix_into(buf, t0 + b_dur * 0.42, tick, gain=0.20)
                _mix_into(buf, t0 + b_dur * 0.64, tick, gain=0.18)
            if idx == len(beats) - 1 or beat.get("action") == "celebrate_aha":
                _mix_into(buf, t0 + min(0.55, b_dur * 0.32), chime, gain=0.24)

    if include_music_bed:
        _mix_music_bed(buf, dur, gain=0.055)

    # Soft limiter to keep headroom clean
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        frames = bytearray()
        for sample in buf:
            limited = math.tanh(sample)
            frames.extend(struct.pack("<h", _clamp16(limited)))
        wf.writeframes(bytes(frames))
    return out_wav
