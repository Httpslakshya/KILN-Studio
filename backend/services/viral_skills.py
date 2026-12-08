"""Creator growth frameworks: 3-second viral hooks, caption structure, and AI-tell humanizer."""
from __future__ import annotations

import json
import re

from backend.services.rag import call_llm
from backend.utils.logging_config import logger


_AI_TELL_SWAPS = [
    (re.compile(r"\b(in today's (fast-paced |ever-evolving )?world|at the end of the day|let's dive in)\b[,:]?\s*", re.I), ""),
    (re.compile(r"\b(testament to|game[- ]changer|unlock the power of|tapestry of|delve into)\b", re.I), "key part of"),
]


def build_viral_hooks(
    topic: str,
    *,
    audience: str = "Tech & AI Creators",
    goal: str = "saves",
    niche: str = "AI and technology",
    transcript_excerpt: str = "",
) -> dict:
    """Generate 10 3-second hooks (under 12 words + 3-5 word on-screen text) + first-line caption."""
    clean_topic = " ".join((topic or "").split())[:240]
    if not clean_topic:
        raise ValueError("Provide a topic or excerpt to generate hooks.")

    system = (
        "You are a viral short-form hook doctor built on high-performing 100k+ Reel openings.\n"
        "Rules for first 3 seconds:\n"
        "- NO greeting or slow setup ('Hi guys', 'Today we talk about'). Land tension or payoff on frame 0.\n"
        "- Spoken hook MUST be <= 12 words, natural spoken language, concrete, zero hashtags.\n"
        "- On-screen banner MUST be 3-5 punchy words.\n"
        "- Use varied angles: Contrarian, 'If you [X], do this', Mistake/Stop doing, Number+Payoff, Curiosity gap, Result-first, Pain question.\n"
        "- Avoid AI tells (em-dashes everywhere, 'It's not X, it's Y', 'delve', 'landscape', 'pivotal', inflated hype).\n"
        "Return JSON ONLY with keys:\n"
        "{\"hooks\":[{\"angle\":str,\"spoken_hook\":str,\"on_screen_text\":str,\"top_pick\":bool,\"why\":str}],\n"
        " \"caption_first_line\":str,\"caption_body\":str,\"first_comment_hashtags\":[str],\"alt_text\":str}"
    )
    user = (
        f"Topic: {clean_topic}\nAudience: {audience}\nGoal: {goal}\nNiche: {niche}\n"
        + (f"Excerpt: {transcript_excerpt[:900]}\n" if transcript_excerpt else "")
        + "Generate 10 hooks (mark top 3 with top_pick=true) and 12 tiered hashtags."
    )
    try:
        raw = call_llm(system, user, role="writer")
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", (raw or "").strip(), flags=re.I)
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict) and isinstance(parsed.get("hooks"), list) and parsed["hooks"]:
            return {
                "topic": clean_topic,
                "hooks": parsed["hooks"][:10],
                "caption_first_line": str(parsed.get("caption_first_line") or ""),
                "caption_body": str(parsed.get("caption_body") or ""),
                "first_comment_hashtags": [str(h).lstrip("#") for h in (parsed.get("first_comment_hashtags") or [])[:15]],
                "alt_text": str(parsed.get("alt_text") or ""),
                "mode": "llm",
            }
    except Exception as exc:
        logger.warning("LLM viral hook generation fallback (%s)", type(exc).__name__)

    short = " ".join(clean_topic.split()[:6])
    fallback_hooks = [
        {"angle": "Curiosity gap", "spoken_hook": f"Nobody is showing this part of {short}.", "on_screen_text": f"HIDDEN {short.upper()}", "top_pick": True, "why": "Creates an immediate open loop."},
        {"angle": "Stop doing mistake", "spoken_hook": f"Stop wasting hours doing {short} the slow way.", "on_screen_text": "STOP DOING THIS", "top_pick": True, "why": "Calls out friction in frame 1."},
        {"angle": "Result-first", "spoken_hook": f"This cut my {short} workflow in half today.", "on_screen_text": "2X FASTER WORKFLOW", "top_pick": True, "why": "Concrete outcome upfront."},
        {"angle": "If-then", "spoken_hook": f"If you work on {short}, test this change now.", "on_screen_text": "TEST THIS CHANGE", "top_pick": False, "why": "Self-selects target viewer."},
        {"angle": "Number + payoff", "spoken_hook": f"Three shifts changing {short} this week.", "on_screen_text": "3 BIG SHIFTS", "top_pick": False, "why": "Tight numbered scope."},
        {"angle": "Contrarian", "spoken_hook": f"Most advice about {short} misses the real bottleneck.", "on_screen_text": "THE REAL BOTTLENECK", "top_pick": False, "why": "Pattern interrupt against consensus."},
        {"angle": "Pain question", "spoken_hook": f"Why does {short} break right when you scale?", "on_screen_text": "WHY IT BREAKS", "top_pick": False, "why": "Hits common frustration directly."},
    ]
    return {
        "topic": clean_topic,
        "hooks": fallback_hooks,
        "caption_first_line": f"Most people miss this step when working on {short}.",
        "caption_body": f"Save this breakdown on {clean_topic} so you can test the exact steps on your next project. Comment 'GUIDE' if you want the checklist.",
        "first_comment_hashtags": ["aibuilders", "creatorworkflow", "techreels", "aitools", "productivity"],
        "alt_text": f"Short vertical breakdown explaining {clean_topic}.",
        "mode": "local_template",
    }


def humanize_copy(text: str, *, tone: str = "conversational creator") -> str:
    """Strip AI writing tells (not-X-but-Y, forced triads, stock hype words, em-dash spam)."""
    src = (text or "").strip()
    if not src:
        raise ValueError("Provide text to humanize.")

    system = (
        "Edit the text so it reads like a sharp human writer, keeping every fact and meaning intact.\n"
        "Remove AI tells:\n"
        "1. Remove staging openers ('In today's world', 'Let's dive in', 'Here is why it matters').\n"
        "2. Cut 'not just X, it's Y' contrasts and forced groups of three.\n"
        "3. Replace stock AI words (delve, tapestry, testament, landscape, pivotal, unleash, elevate).\n"
        "4. Replace excessive em-dashes with periods or simple commas.\n"
        "5. Keep sentences uneven, direct, and grounded in concrete details. Return ONLY the edited text."
    )
    try:
        edited = call_llm(system, f"Target tone: {tone}\n\nText:\n{src[:8000]}", role="editor")
        cleaned = (edited or "").strip()
        if cleaned:
            return cleaned
    except Exception as exc:
        logger.warning("LLM humanizer fallback (%s)", type(exc).__name__)

    out = src.replace(" — ", ", ").replace("—", ", ")
    for pat, repl in _AI_TELL_SWAPS:
        out = pat.sub(repl, out)
    return re.sub(r"[ \t]{2,}", " ", out).strip()


def _fetch_pdf_context(document_filename: str, limit: int = 8) -> str:
    """Pull representative indexed chunks for a Library PDF from Qdrant when summary text is omitted."""
    if not document_filename:
        return ""
    try:
        from qdrant_client.http import models as rest
        from backend.vectorstore.qdrant import get_qdrant_client
        from backend.config.settings import settings

        client = get_qdrant_client()
        collection = getattr(settings, "QDRANT_COLLECTION", "docmind_chunks")
        pts, _ = client.scroll(
            collection_name=collection,
            scroll_filter=rest.Filter(
                must=[rest.FieldCondition(key="metadata.filename", match=rest.MatchValue(value=document_filename))]
            ),
            limit=limit,
            with_payload=True,
        )
        chunks = [str((p.payload or {}).get("page_content") or "").strip() for p in (pts or [])]
        return "\n\n".join(c for c in chunks if c)[:6000]
    except Exception as exc:
        logger.debug("Qdrant PDF lookup skipped (%s)", type(exc).__name__)
        return ""


def build_research_reel_script(
    source_type: str = "pdf",
    *,
    title: str = "",
    summary_text: str = "",
    claims: list[dict] | None = None,
    document_filename: str = "",
    niche: str = "AI and technology",
) -> dict:
    """Distill a Library PDF or Fact-Check verification verdict into a ~120-word (45-60s) spoken Reel script."""
    kind = "factcheck" if str(source_type or "").lower() in {"factcheck", "fact_check", "live-rag"} else "pdf"
    raw_summary = (summary_text or "").strip()
    if kind == "pdf" and len(raw_summary) < 80 and document_filename:
        fetched = _fetch_pdf_context(document_filename)
        if fetched:
            raw_summary = (raw_summary + "\n" + fetched).strip()

    claims_lines: list[str] = []
    for c in (claims or [])[:6]:
        if isinstance(c, dict):
            stmt = str(c.get("claim") or c.get("statement") or c.get("text") or "").strip()
            verdict = str(c.get("verdict") or c.get("status") or "").strip()
            if stmt:
                claims_lines.append(f"- {stmt}" + (f" [{verdict}]" if verdict else ""))
        elif isinstance(c, str) and c.strip():
            claims_lines.append(f"- {c.strip()}")

    source_blob = "\n".join(filter(None, [
        f"Title/Query: {title.strip()}" if title.strip() else "",
        f"Document: {document_filename.strip()}" if document_filename.strip() else "",
        raw_summary[:5500] if raw_summary else "",
        ("Verified Claims:\n" + "\n".join(claims_lines)) if claims_lines else "",
    ])).strip()

    if not source_blob:
        raise ValueError("Provide PDF content/filename or fact-check findings to generate a 60s Reel.")

    clean_title = (title or document_filename or "Verified Breakdown").strip()[:140]
    system = (
        "You write crisp 45 to 60 second spoken Instagram Reel narration scripts (target 110 to 135 words total).\n"
        "Rules:\n"
        "1. Start immediately with a punchy 0-3 second hook (< 12 words). No greetings or filler.\n"
        "2. Ground every single number, claim, or finding strictly in the provided research/PDF context.\n"
        "3. Short, speakable sentences written for voiceover delivery (you may optionally start with '[friendly]' or '[dramatic]').\n"
        "4. End with one quick direct takeaway or save-prompt.\n"
        "5. Avoid AI tells ('In today's world', 'Let's dive in', 'game-changer', em-dash spam). Return ONLY the spoken script text."
    )
    user = f"Source type: {kind}\nNiche: {niche}\n\nResearch Material:\n{source_blob}"

    script_text = ""
    mode = "local_template"
    try:
        raw_out = call_llm(system, user, role="writer")
        candidate = (raw_out or "").strip()
        if len(candidate.split()) >= 25:
            script_text = humanize_copy(candidate, tone="punchy spoken narrator")
            mode = "llm"
    except Exception as exc:
        logger.warning("Research-to-reel LLM fallback (%s)", type(exc).__name__)

    if not script_text:
        sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", raw_summary) if len(s.strip().split()) >= 4]
        if claims_lines and not sents:
            sents = [line.lstrip("- ").strip() for line in claims_lines]
        opener = f"Here is the real breakdown behind {clean_title}."
        if kind == "factcheck":
            opener = f"Stop believing half-truths about {clean_title}. Here is what sources actually confirm."
        picked: list[str] = [opener]
        wc = len(opener.split())
        for s in sents:
            s_clean = re.sub(r"\[[^\]]+\]", "", s).strip()
            sw = len(s_clean.split())
            if wc + sw > 128 and wc >= 45:
                break
            picked.append(s_clean)
            wc += sw
        if len(picked) == 1 and claims_lines:
            picked.append(" ".join(line.lstrip("- ") for line in claims_lines[:3]))
        picked.append("Save this breakdown so you have the verified numbers handy.")
        script_text = humanize_copy(" ".join(picked), tone="conversational creator")

    words = len(re.sub(r"\[[^\]]+\]", "", script_text).split())
    return {
        "title": clean_title,
        "source_type": kind,
        "script_text": script_text.strip(),
        "words": words,
        "estimated_seconds": round(words / 2.5, 1),
        "mode": mode,
    }
