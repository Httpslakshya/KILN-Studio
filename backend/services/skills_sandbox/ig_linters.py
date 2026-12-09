"""Zero-dependency deterministic Instagram Reel, Hook, Caption & Humanizer linters.

Adapted cleanly from MIT-licensed concepts in Jakeschincariol/instagram-agent-skill
so Kiln Studio can lint scripts, hooks, and captions locally before spending TTS/LLM credits.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any


_STAGE_TAG_RE = re.compile(r"\[[a-zA-Z0-9 _-]{2,28}\]")
_INVISIBLE_WATERMARKS_RE = re.compile(r"[\u200b\u200c\u200d\u2060\ufeff\u00ad]")
_GREETING_DEALBREAKERS = (
    re.compile(r"^(hey|hi|hello)\s+(everyone|guys|folks|friends|creators|team)\b", re.I),
    re.compile(r"^today\s+(we('re| are)|i('m| am))\s+(going\s+to|gonna)\s+(talk|discuss|cover)\b", re.I),
    re.compile(r"^welcome\s+back\s+to\b", re.I),
)
_BAIT_DEALBREAKERS = (
    re.compile(r"\bstop\s+scrolling\b", re.I),
    re.compile(r"\bwait\s+till\s+the\s+end\b", re.I),
    re.compile(r"\bwatch\s+until\s+the\s+end\b", re.I),
    re.compile(r"\byou\s+won't\s+believe\b", re.I),
)
_SLOP_PHRASES = (
    "in today's fast-paced world",
    "in today's digital landscape",
    "it's not just about",
    "it is not just about",
    "game changer",
    "game-changer",
    "unlock the power of",
    "delve into",
    "testament to",
    "tapestry of",
    "let's dive in",
    "at the end of the day",
    "revolutionize",
    "elevate your",
    "synergy",
    "harness the power",
    "unleash",
)


def _strip_tags(text: str) -> str:
    return re.sub(r"\s+", " ", _STAGE_TAG_RE.sub(" ", text or "")).strip()


def score_reel_hook(hook_text: str) -> dict[str, Any]:
    """Deterministically score a 3-second Reel opening line (0-100) with dealbreaker flags."""
    clean = _strip_tags(hook_text)
    if not clean:
        return {
            "score": 0,
            "grade": "WEAK",
            "words": 0,
            "est_seconds": 0.0,
            "dealbreakers": ["Empty hook line."],
            "weakest": "FRONTLOAD",
            "suggestions": ["Open directly with tension, a concrete number, or a contrarian truth in <=12 words."],
        }

    words = clean.split()
    n_words = len(words)
    est_s = round(n_words / (165.0 / 60.0), 2)

    dealbreakers: list[str] = []
    for rx in _GREETING_DEALBREAKERS:
        if rx.search(clean):
            dealbreakers.append("Opens with a greeting/warm-up. Start mid-tension on frame 0.")
            break
    for rx in _BAIT_DEALBREAKERS:
        if rx.search(clean):
            dealbreakers.append("Uses engagement-bait ('stop scrolling' / 'watch until the end'). Prove stakes instead.")
            break

    # 4 scored dimensions (0..100 each)
    frontload = 92 if n_words <= 10 else (78 if n_words <= 14 else max(25, 90 - (n_words - 12) * 6))
    if est_s > 3.2:
        frontload = max(20, frontload - 22)

    has_number_or_noun = bool(re.search(r"(\d+|%|\$|₹|hours?|days?|minutes?|mistakes?|steps?)", clean, re.I))
    specificity = 88 if has_number_or_noun else (68 if n_words >= 5 else 48)

    has_stakes = bool(
        re.search(
            r"\b(stop|never|lost|cost|mistake|broken|fail|nobody|secret|exact|without|killed|cut|doubled|fixed|why)\b",
            clean,
            re.I,
        )
    )
    stakes = 90 if has_stakes else 58

    has_direct_address = bool(re.search(r"\b(you|your|you're|i|my|most\s+people|founders|creators)\b", clean, re.I))
    address = 88 if has_direct_address else 62

    dims = {
        "FRONTLOAD": frontload,
        "SPECIFICITY": specificity,
        "STAKES": stakes,
        "ADDRESS": address,
    }
    raw_avg = (frontload * 0.30 + specificity * 0.25 + stakes * 0.30 + address * 0.15)
    penalty = 34 * len(dealbreakers)
    score = round(max(5.0, min(98.0, raw_avg - penalty)), 1)
    grade = "STRONG" if score >= 75 else ("OK" if score >= 52 else "WEAK")
    weakest = min(dims, key=lambda k: dims[k])

    suggestions: list[str] = []
    if n_words > 12:
        suggestions.append(f"Trim hook from {n_words} words to <=12 words (~{est_s}s currently; target <=3.0s).")
    if not has_number_or_noun:
        suggestions.append("Add a concrete number, timeframe, or specific outcome (e.g. '3 fixes', '$0', 'in 60s').")
    if not has_stakes:
        suggestions.append("Sharpen stakes or tension ('stop doing X', 'why Y fails', 'what nobody shows').")

    return {
        "hook": clean,
        "score": score,
        "grade": grade,
        "words": n_words,
        "est_seconds": est_s,
        "dimensions": dims,
        "weakest": weakest,
        "dealbreakers": dealbreakers,
        "suggestions": suggestions,
    }


def lint_reel_beats(
    script_text: str,
    *,
    target_seconds: float = 30.0,
    wpm: int = 165,
) -> dict[str, Any]:
    """Generate a timed beat sheet (at 165 WPM default) and flag pacing/retention risks."""
    clean = _strip_tags(script_text)
    if not clean:
        return {
            "words": 0,
            "est_seconds": 0.0,
            "target_seconds": target_seconds,
            "wpm": wpm,
            "beats": [],
            "warnings": ["Enter a script to analyze beat timing."],
            "hook_score": score_reel_hook(""),
            "loops_to_open": False,
        }

    # Split cleanly into spoken beats on sentence/line boundaries
    raw_lines = [ln.strip() for ln in re.split(r"(?<=[.!?।])\s+|\n+", clean) if ln.strip()]
    if not raw_lines:
        raw_lines = [clean]

    wps = max(1.5, float(wpm) / 60.0)
    beats: list[dict[str, Any]] = []
    warnings: list[str] = []
    t_cursor = 0.0
    consec_short_filler = 0

    for idx, line in enumerate(raw_lines):
        wc = max(1, len(line.split()))
        dur = round(wc / wps, 2)
        role = "HOOK" if idx == 0 else ("CTA" if idx == len(raw_lines) - 1 and len(raw_lines) > 1 else "BEAT")
        flag = ""
        if idx == 0 and dur > 3.3:
            flag = "hook_too_long"
            warnings.append(f"Hook takes ~{dur:.1f}s (>3.3s). Tighten opening to grab attention in the first 3 seconds.")
        elif dur > 4.2:
            flag = "static_beat_risk"
            warnings.append(f"Beat {idx + 1} runs ~{dur:.1f}s (>4.0s). Split it or switch visual scene mid-sentence.")

        if not re.search(r"(\d+|%|\$|₹|http|[A-Z][a-z]{3,})", line):
            consec_short_filler += 1
        else:
            consec_short_filler = 0
        if consec_short_filler >= 3:
            flag = flag or "abstract_run"
            warnings.append(f"Beats {idx - 1}–{idx + 1} lack concrete numbers or proper nouns; anchor with an example.")
            consec_short_filler = 0

        beats.append({
            "index": idx + 1,
            "role": role,
            "start_s": round(t_cursor, 2),
            "dur_s": dur,
            "words": wc,
            "text": line,
            "flag": flag,
        })
        t_cursor += dur

    total_words = sum(b["words"] for b in beats)
    total_s = round(t_cursor, 2)

    # Check if closing beat echoes opening anchor words for seamless loop
    first_tokens = {w.lower().strip(".,!?") for w in raw_lines[0].split() if len(w) > 3}
    last_tokens = {w.lower().strip(".,!?") for w in raw_lines[-1].split() if len(w) > 3}
    loops_to_open = len(raw_lines) > 2 and bool(first_tokens & last_tokens)
    if len(raw_lines) > 2 and not loops_to_open:
        warnings.append("Closing line doesn't echo an anchor word from the hook — consider adding a seamless loop phrase.")

    delta = round(total_s - float(target_seconds), 1)
    if abs(delta) > 8.0:
        direction = "over" if delta > 0 else "under"
        warnings.append(f"Estimated {total_s:.1f}s ({abs(delta):.1f}s {direction} your {target_seconds:.0f}s target).")

    return {
        "words": total_words,
        "est_seconds": total_s,
        "target_seconds": float(target_seconds),
        "wpm": wpm,
        "beats": beats,
        "warnings": list(dict.fromkeys(warnings)),
        "hook_score": score_reel_hook(raw_lines[0]),
        "loops_to_open": loops_to_open,
    }


def lint_ig_caption(caption_text: str) -> dict[str, Any]:
    """Preview the exact 125-char Instagram feed truncation fold and check hashtag/CTA placement."""
    raw = (caption_text or "").strip()
    fold = 125
    visible_before_more = raw[:fold]
    truncated = len(raw) > fold
    hashtags = re.findall(r"#[A-Za-z0-9_]+", raw)
    issues: list[str] = []
    if not raw:
        issues.append("Caption is empty.")
    elif "#" in visible_before_more:
        issues.append("Hashtag appears inside the first 125 characters before '... more'. Move hashtags below the fold or to comments.")
    if len(hashtags) > 10:
        issues.append(f"{len(hashtags)} hashtags detected; keep 3–8 focused hashtags so caption stays clean.")
    if len(raw) > 2200:
        issues.append(f"Caption is {len(raw)} chars (Instagram max is 2,200).")
    return {
        "length": len(raw),
        "fold_limit": fold,
        "visible_before_more": visible_before_more,
        "truncated": truncated,
        "hashtag_count": len(hashtags),
        "issues": issues,
    }


def audit_slop_text(text: str) -> dict[str, Any]:
    """Run a 5-check AI-slop audit (watermarks, em-dashes, slop phrases, contrast crutch, triads)."""
    src = text or ""
    watermarks = len(_INVISIBLE_WATERMARKS_RE.findall(src))
    em_dashes = src.count("—")
    slop_hits = [p for p in _SLOP_PHRASES if p in src.lower()]
    contrast_crutch = len(re.findall(r"\bnot\s+[a-z0-9' -]{2,25},\s+(just|it's|but)\b", src, re.I))
    tricolons = len(re.findall(r"\b[a-z]+,\s+[a-z]+,\s+and\s+[a-z]+\b", src, re.I))

    flags: list[str] = []
    if watermarks:
        flags.append(f"{watermarks} invisible Unicode watermark char(s)")
    if em_dashes >= 2:
        flags.append(f"{em_dashes} em-dashes (reads AI-generated)")
    if slop_hits:
        flags.append(f"AI stock phrases: {', '.join(slop_hits[:4])}")
    if contrast_crutch >= 2:
        flags.append(f"{contrast_crutch} 'not X, but Y' contrast crutches")
    if tricolons >= 3:
        flags.append(f"{tricolons} symmetrical rule-of-three triads")

    clean_score = max(0, 100 - watermarks * 25 - max(0, em_dashes - 1) * 8 - len(slop_hits) * 14 - max(0, contrast_crutch - 1) * 10)
    return {
        "human_score": clean_score,
        "flags": flags,
        "slop_hits": slop_hits,
        "em_dash_count": em_dashes,
        "watermark_count": watermarks,
    }


def humanize_strict(text: str) -> dict[str, Any]:
    """Strip invisible watermarks, em-dash spam, and cliché phrases cleanly without changing intent."""
    cleaned = _INVISIBLE_WATERMARKS_RE.sub("", text or "")
    cleaned = re.sub(r"\s*—\s*", ", ", cleaned)
    for phrase in _SLOP_PHRASES:
        cleaned = re.sub(rf"\b{re.escape(phrase)}\b[,:\s]*", "", cleaned, flags=re.I)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    audit_after = audit_slop_text(cleaned)
    return {"text": cleaned, **audit_after}
