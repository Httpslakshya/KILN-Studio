"""Ember Brief & Kiln Original (Ember Host) kinetic 9:16 video spec builder & HTML compiler."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from backend.services.rag import call_llm
from backend.utils.logging_config import logger


TEMPLATE_PATH = Path(__file__).parent / "ember_template.html"
SCENE_TYPES = {"hook", "stat", "bars", "steps", "sources", "cta"}
_STAGE_TAG_RE = re.compile(r"\[[a-zA-Z0-9 _-]{2,28}\]")


def _s(x: Any, n: int) -> str:
    txt = _STAGE_TAG_RE.sub(" ", str(x or ""))
    txt = txt.replace("—", " to ").replace("–", " to ")
    return re.sub(r"\s+", " ", txt).strip()[:n]


def _num(x: Any, d: float = 0.0) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return d


def normalize_spec(raw: dict[str, Any] | str) -> dict[str, Any]:
    """Repair whatever an LLM or fallback parser returned into a safe spec for ember_template.html."""
    if isinstance(raw, str):
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip(), flags=re.I)
        raw = json.loads(cleaned)

    scenes: list[dict[str, Any]] = []
    for sc in (raw.get("scenes") or [])[:8]:
        if not isinstance(sc, dict):
            continue
        t = sc.get("type") if sc.get("type") in SCENE_TYPES else "hook"
        o: dict[str, Any] = {"type": t, "dur": min(12.0, max(1.5, _num(sc.get("dur"), 3.0)))}
        if sc.get("pose") in ("open", "point", "count", "thumbs", "wave", "talk"):
            o["pose"] = sc["pose"]
        if sc.get("kicker"):
            o["kicker"] = _s(sc["kicker"], 24)

        if t == "hook":
            lines = [_s(l, 40) for l in (sc.get("lines") or [sc.get("line", "")])[:3] if l]
            o["lines"] = lines or ["Key takeaway"]
            o["sub"] = _s(sc.get("sub"), 70)
        elif t == "stat":
            o.update(
                title=_s(sc.get("title"), 50),
                value=_num(sc.get("value")),
                suffix=_s(sc.get("suffix"), 6),
                prefix=_s(sc.get("prefix"), 3),
                decimals=int(_num(sc.get("decimals"), 0)),
                label=_s(sc.get("label"), 50),
                sub=_s(sc.get("sub"), 60),
            )
            if sc.get("of"):
                o["of"] = _num(sc.get("of"))
            elif sc.get("ring") is not None:
                o["ring"] = _num(sc.get("ring"))
        elif t == "bars":
            o["title"] = _s(sc.get("title"), 50)
            o["unit"] = _s(sc.get("unit"), 6)
            o["items"] = [
                {
                    "label": _s(i.get("label"), 22),
                    "value": _num(i.get("value")),
                    **({"hl": True} if i.get("hl") else {}),
                    **({"decimals": int(_num(i["decimals"]))} if i.get("decimals") else {}),
                }
                for i in (sc.get("items") or [])[:5]
                if isinstance(i, dict)
            ] or [{"label": "Before", "value": 30}, {"label": "After", "value": 90, "hl": True}]
        elif t == "steps":
            o["title"] = _s(sc.get("title"), 50)
            o["items"] = [_s(i, 60) for i in (sc.get("items") or [])[:4] if str(i).strip()] or ["Start today"]
        elif t == "sources":
            o["items"] = [_s(i, 22) for i in (sc.get("items") or [])[:6] if str(i).strip()] or ["Verified Research"]
            if sc.get("score") is not None:
                o["score"] = max(0.0, min(100.0, _num(sc["score"])))
            if sc.get("title"):
                o["title"] = _s(sc.get("title"), 40)
        elif t == "cta":
            o["line"] = _s(sc.get("line"), 40) or "*Save* for later"
            o["handle"] = _s(sc.get("handle"), 28)
        scenes.append(o)

    if not scenes:
        raise ValueError("spec has no usable scenes")

    out: dict[str, Any] = {"kicker": _s(raw.get("kicker"), 24) or "Kiln Brief", "scenes": scenes}
    if raw.get("accent") and re.fullmatch(r"#[0-9a-fA-F]{6}", str(raw["accent"])):
        out["accent"] = raw["accent"]
    if raw.get("host"):
        out["host"] = True
    if raw.get("brand") is False:
        out["brand"] = False
    return out


def fit_durations(spec: dict[str, Any], total_duration_s: float) -> dict[str, Any]:
    """Scale scene durations proportionally so total matches voiceover length accurately."""
    scenes = spec.get("scenes") or []
    if not scenes:
        return spec
    dur_total = max(2.0, float(total_duration_s))
    raw_sum = sum(max(1.2, float(s.get("dur") or 3.0)) for s in scenes) or 1.0
    scale = dur_total / raw_sum
    acc = 0.0
    for idx, sc in enumerate(scenes):
        if idx == len(scenes) - 1:
            sc["dur"] = round(max(1.2, dur_total - acc), 2)
        else:
            d = round(max(1.2, float(sc.get("dur") or 3.0) * scale), 2)
            sc["dur"] = d
            acc += d
    return spec


def _fallback_spec(
    script_text: str,
    title: str,
    *,
    host: bool,
    page_handle: str,
    accent: str,
    duration_s: float,
) -> dict[str, Any]:
    clean = _s(script_text, 2400)
    sentences = [p.strip() for p in re.split(r"(?<=[.!?])\s+|\n+", clean) if p.strip()]
    if not sentences:
        sentences = [title or "Key creator insights"]

    # Split opening line into short highlighted hook lines
    first_words = sentences[0].split()
    hook_lines = [
        " ".join(first_words[:4]),
        f"*{' '.join(first_words[4:8])}*" if len(first_words) > 4 else f"*{first_words[-1]}*",
    ]
    hook_lines = [ln for ln in hook_lines if ln.strip("* ")]

    scenes: list[dict[str, Any]] = [
        {
            "type": "hook",
            "dur": 2.8,
            "kicker": _s(title, 22) or "Brief",
            "lines": hook_lines[:3],
            "sub": _s(sentences[1], 65) if len(sentences) > 1 else "",
        }
    ]

    # Look for real numeric metric in script for animated stat scene
    num_match = re.search(r"(\$?)(\d+(?:\.\d+)?)\s*(%|x|hrs?|hours?|days?|minutes?|mins?|k\+?)?", clean, re.I)
    if num_match:
        val = _num(num_match.group(2), 3)
        suf = (num_match.group(3) or "").strip()[:6]
        pre = num_match.group(1) or ""
        scenes.append({
            "type": "stat",
            "dur": 3.4,
            "title": "Key Benchmark",
            "value": val,
            "prefix": pre,
            "suffix": suf,
            "of": 100 if suf == "%" else (24 if "hr" in suf.lower() else 0),
            "label": _s(sentences[min(1, len(sentences) - 1)], 46),
        })

    if len(sentences) >= 3:
        step_items = [_s(" ".join(s.split()[:7]), 52) for s in sentences[1 : min(5, len(sentences) - 1)]]
        if step_items:
            scenes.append({"type": "steps", "dur": 3.8, "title": "What Works", "items": step_items})

    last_sent = sentences[-1] if len(sentences) > 1 else "Save this breakdown"
    scenes.append({
        "type": "cta",
        "dur": 2.6,
        "line": _s(" ".join(last_sent.split()[:5]), 36) or "*Save* & follow",
        "handle": page_handle or "@kilnstudio",
    })

    raw: dict[str, Any] = {"kicker": _s(title, 22) or "Kiln Brief", "scenes": scenes, "host": host}
    if accent:
        raw["accent"] = accent
    return fit_durations(normalize_spec(raw), duration_s)


def build_ember_spec_from_script(
    script_text: str,
    title: str = "",
    *,
    host: bool = True,
    page_handle: str = "",
    accent: str = "",
    duration_s: float = 10.0,
) -> dict[str, Any]:
    """Generate a normalized Ember Brief / Kiln Original JSON spec synced to `duration_s`."""
    clean = _s(script_text, 2800)
    system = (
        "You turn a narration script into a kinetic 9:16 Ember Brief video JSON spec. Output JSON ONLY.\n"
        "Use ONLY numbers and facts present in the script. Never invent numbers.\n"
        "Schema: {\"kicker\":str,\"scenes\":[{\"type\":\"hook|stat|bars|steps|sources|cta\",\"dur\":number,...}]}\n"
        "- hook: lines (1..3 lines <=4 words each, wrap key word in *asterisks*), sub, kicker\n"
        "- stat: title, value (number), prefix, suffix, of (real total or 0), label, sub\n"
        "- bars: title, unit, items ([{\"label\":str,\"value\":number,\"hl\":bool}], 2..4 items)\n"
        "- steps: title, items (2..4 short points <=7 words)\n"
        "- sources: items ([str]), score (0..100 groundedness) — include only if sources are named\n"
        "- cta: line (wrap 1 word in *asterisks*), handle\n"
        f"Target total scenes: {3 if duration_s < 12 else (5 if duration_s < 30 else 7)}."
    )
    user = f"Title: {title or 'Kiln Brief'}\nHandle: {page_handle or '@kilnstudio'}\nDuration: {duration_s:.1f}s\nScript:\n{clean}"
    try:
        raw_llm = call_llm(system, user, role="writer", phase="ember_brief_spec", use_cache=True)
        parsed = normalize_spec(raw_llm)
        if host:
            parsed["host"] = True
        else:
            parsed.pop("host", None)
        if accent and re.fullmatch(r"#[0-9a-fA-F]{6}", accent):
            parsed["accent"] = accent
        if page_handle:
            for sc in parsed["scenes"]:
                if sc.get("type") == "cta":
                    sc["handle"] = page_handle[:28]
        return fit_durations(parsed, duration_s)
    except Exception as exc:
        logger.debug("Ember Brief spec LLM fallback (%s)", type(exc).__name__)
        return _fallback_spec(clean, title, host=host, page_handle=page_handle, accent=accent, duration_s=duration_s)


def ember_spec_to_sfx_beats(spec: dict[str, Any]) -> list[dict[str, Any]]:
    """Convert Ember Brief scenes into timed beat dicts compatible with animation_sfx & motion_qa."""
    beats: list[dict[str, Any]] = []
    t = 0.0
    prop_map = {
        "hook": "brain_bulb",
        "stat": "growth_chart",
        "bars": "bar_compare",
        "steps": "checklist",
        "sources": "vox_highlight",
        "cta": "rocket_launch",
    }
    action_map = {
        "hook": "walk_in",
        "stat": "point_prop",
        "bars": "point_prop",
        "steps": "present",
        "sources": "celebrate_aha",
        "cta": "celebrate_aha",
    }
    for idx, sc in enumerate(spec.get("scenes") or []):
        dur = max(1.2, float(sc.get("dur") or 3.0))
        stype = sc.get("type", "hook")
        beats.append({
            "index": idx,
            "start_s": round(t, 3),
            "end_s": round(t + dur, 3),
            "scene_bg": f"ember_{stype}",
            "prop_type": prop_map.get(stype, "growth_chart"),
            "action": action_map.get(stype, "present"),
            "char_x_from": 0.50 if spec.get("host") else 0.45,
            "char_x_to": 0.50 if spec.get("host") else (0.55 if idx % 2 else 0.45),
            "bubble_text": sc.get("kicker") or stype.upper(),
            "headline": sc.get("title") or stype.upper(),
            "sub_label": sc.get("sub") or "",
        })
        t += dur
    return beats


def build_ember_html(
    spec: dict[str, Any],
    *,
    speech_envelope: list[int] | None = None,
) -> str:
    """Inject SPEC (+ optional speech envelope) into ember_template.html."""
    tpl = TEMPLATE_PATH.read_text(encoding="utf-8")
    payload = dict(spec)
    if speech_envelope:
        payload["envelope"] = speech_envelope
        payload["envHz"] = 20
    blob = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    html = re.sub(
        r"/\*SPEC\*/.*?/\*END\*/",
        lambda _m: "/*SPEC*/" + blob + "/*END*/",
        tpl,
        count=1,
        flags=re.S,
    )
    return html.replace("<script>", "<script>window.__RENDER__=true;", 1)
