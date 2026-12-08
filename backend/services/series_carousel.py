"""Automated and on-demand Weekly Series carousel generation using Carousel Studio themes."""
from __future__ import annotations

import functools
import http.server
import json
import os
import re
import shutil
import socketserver
import subprocess
import tempfile
import textwrap
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import cv2
import numpy as np

from backend.config.settings import settings
from backend.services import creator_library, creator_store
from backend.utils.logging_config import logger
from backend.utils.subprocess_utils import windows_no_window_kwargs


FRONTEND_SRC_DIR = Path(__file__).resolve().parents[2] / "frontend" / "src"

CAROUSEL_THEME_CATALOG: list[dict[str, str]] = [
    # 16 New Designs
    {"id": "amber_crt", "name": "Amber CRT", "group": "new16", "badge": "Terminal", "bg": "#1A1204", "accent": "#FFB000", "text": "#FFD97A"},
    {"id": "swiss_teal", "name": "Swiss Teal", "group": "new16", "badge": "Swiss Grid", "bg": "#F4F4EF", "accent": "#008080", "text": "#121515"},
    {"id": "caution_tape", "name": "Caution Tape", "group": "new16", "badge": "Warning", "bg": "#FFD400", "accent": "#111111", "text": "#111111"},
    {"id": "sticky_notebook", "name": "Sticky Notebook", "group": "new16", "badge": "Handwritten", "bg": "#F8FAFF", "accent": "#FF7EB6", "text": "#1C2440"},
    {"id": "y2k_chrome", "name": "Y2K Chrome", "group": "new16", "badge": "Holo Y2K", "bg": "#16182E", "accent": "#8FF7FF", "text": "#FFFFFF"},
    {"id": "dark_bento", "name": "Dark Bento", "group": "new16", "badge": "Bento Grid", "bg": "#0D1017", "accent": "#3B82F6", "text": "#F8FAFC"},
    {"id": "thermal_receipt", "name": "Thermal Receipt", "group": "new16", "badge": "Receipt", "bg": "#F5F2EB", "accent": "#1B1B1B", "text": "#1B1B1B"},
    {"id": "soft_clay", "name": "Soft Clay", "group": "new16", "badge": "3D Clay", "bg": "#FCE8E6", "accent": "#6E56CF", "text": "#2A1F3D"},
    {"id": "oxblood_cover", "name": "Oxblood Cover", "group": "new16", "badge": "Magazine", "bg": "#3A0D16", "accent": "#F3C69F", "text": "#FDF5EE"},
    {"id": "pixel_arcade", "name": "Pixel Arcade", "group": "new16", "badge": "8-Bit", "bg": "#110B2E", "accent": "#00F0FF", "text": "#FFFFFF"},
    {"id": "breaking_ticker", "name": "Breaking Ticker", "group": "new16", "badge": "Broadcast", "bg": "#0F172A", "accent": "#DC2626", "text": "#FFFFFF"},
    {"id": "lock_screen_alert", "name": "Lock Screen Alert", "group": "new16", "badge": "Notification", "bg": "#181F3A", "accent": "#60A5FA", "text": "#F8FAFC"},
    {"id": "dev_feed", "name": "Dev Feed", "group": "new16", "badge": "Social Dev", "bg": "#0D1117", "accent": "#2EA043", "text": "#F0F6FC"},
    {"id": "blueprint", "name": "Blueprint", "group": "new16", "badge": "Schematic", "bg": "#0B3B8C", "accent": "#93C5FD", "text": "#FFFFFF"},
    {"id": "front_page", "name": "Front Page", "group": "new16", "badge": "Broadsheet", "bg": "#ECE8DF", "accent": "#181615", "text": "#181615"},
    {"id": "big_number", "name": "Big Number", "group": "new16", "badge": "Numeral", "bg": "#1D4ED8", "accent": "#FACC15", "text": "#FFFFFF"},
    # 11 Classic Studio Designs
    {"id": "kiln_neobrutalist", "name": "KILN Neobrutalist Gold", "group": "classic11", "badge": "Flagship", "bg": "#FDFBF7", "accent": "#E8B923", "text": "#1E1B2E"},
    {"id": "aura_glass", "name": "Aura Glow & Glass", "group": "classic11", "badge": "High-Converting", "bg": "#1C1410", "accent": "#FF5B22", "text": "#FFF8F2"},
    {"id": "linkedin_authority", "name": "LinkedIn Red & White", "group": "classic11", "badge": "Authority", "bg": "#FFFFFF", "accent": "#D92D20", "text": "#111827"},
    {"id": "bold_condensed", "name": "Bold Kinetic Condensed", "group": "classic11", "badge": "Viral", "bg": "#35315C", "accent": "#FF5EA8", "text": "#FFFFFF"},
    {"id": "retro_pill_stack", "name": "Retro Pill Stack & Chat", "group": "classic11", "badge": "Engagement", "bg": "#FF5B22", "accent": "#1E1B2E", "text": "#FFFFFF"},
    {"id": "boho_roadmap", "name": "Boho Roadmap & Flow Arrow", "group": "classic11", "badge": "Roadmap", "bg": "#F6EFE6", "accent": "#C86D51", "text": "#2D231E"},
    {"id": "minimal_editorial", "name": "Minimal Serif Publication", "group": "classic11", "badge": "Prestige", "bg": "#FAF7F2", "accent": "#B4533C", "text": "#1F1A17"},
    {"id": "acid_cobalt", "name": "Cobalt & Acid Lime", "group": "classic11", "badge": "Growth SaaS", "bg": "#0B1A3D", "accent": "#E2F952", "text": "#FFFFFF"},
    {"id": "klowt_purple", "name": "Klowt Punch Purple", "group": "classic11", "badge": "Viral Hook", "bg": "#F6F5FA", "accent": "#7B61FF", "text": "#141122"},
    {"id": "monochrome_editorial", "name": "Monochrome Editorial & Asterisk", "group": "classic11", "badge": "Editorial", "bg": "#EBECE8", "accent": "#111111", "text": "#111111"},
    {"id": "forest_lime", "name": "Forest Slate & Citrus Lime", "group": "classic11", "badge": "Marketing", "bg": "#142826", "accent": "#CCF32F", "text": "#F5FBF8"},
]

CAROUSEL_THEME_BY_ID: dict[str, dict[str, str]] = {item["id"]: item for item in CAROUSEL_THEME_CATALOG}


def _hex_to_bgr(color: str) -> tuple[int, int, int]:
    cleaned = color.strip().lstrip("#")
    if len(cleaned) != 6:
        return (30, 27, 46)
    r = int(cleaned[0:2], 16)
    g = int(cleaned[2:4], 16)
    b = int(cleaned[4:6], 16)
    return (b, g, r)


def _fetch_topic_headlines(topic: str, limit: int = 6) -> list[dict[str, str]]:
    """Fetch recent public headlines matching the series topic; returns [] offline."""
    try:
        from backend.services.live_rag.ingestion.rss_fetcher import LiveRSSFetcher

        items, _ = LiveRSSFetcher().fetch_all(
            topic, max_items=max(4, limit), region=settings.TRENDS_GEO or "IN"
        )
        cleaned: list[dict[str, str]] = []
        for item in items[:limit]:
            title = str(item.get("title") or "").strip()
            if not title:
                continue
            cleaned.append({
                "title": title[:160],
                "source": str(item.get("source") or item.get("publisher") or "News"),
                "summary": str(item.get("summary") or item.get("description") or "")[:240],
                "url": str(item.get("url") or item.get("link") or ""),
            })
        return cleaned
    except Exception as exc:
        logger.info("Weekly series RSS fetch skipped (%s)", type(exc).__name__)
        return []


def build_weekly_carousel_slides(series: dict[str, Any]) -> tuple[str, str, list[dict[str, Any]]]:
    """Generate 5 structured carousel slides + Instagram caption for a series topic."""
    from backend.services.rag import call_llm
    from backend.services.viral_skills import humanize_copy

    structure = dict(series.get("structure") or {})
    topic = str(structure.get("topic") or series.get("name") or "AI & Tech news").strip()
    cta_variant = str(series.get("cta_variant") or "save").strip().lower()
    tags = [str(t).strip().lstrip("#") for t in (series.get("hashtags") or []) if str(t).strip()][:5]
    if not tags:
        tags = ["ainews", "techupdates", "creators"]

    headlines = _fetch_topic_headlines(topic, limit=5)
    headline_context = "\n".join(
        f"- [{h['source']}] {h['title']}: {h['summary']}" for h in headlines
    ) or f"- Focus topic: {topic} (latest developments, tools, and practical shifts)"

    cta_line_map = {
        "comment": "Drop your take below 👇",
        "save": "Save this post for your next build 🔖",
        "follow": "Follow for weekly breakdowns ⚡",
        "dm": "DM 'GUIDE' for the full breakdown 📩",
        "share": "Send this to a builder who needs it 🚀",
    }
    cta_prompt = cta_line_map.get(cta_variant, cta_line_map["save"])

    system = (
        "You write crisp 5-slide Instagram carousels for creators.\n"
        "Return JSON ONLY (no markdown fences) with keys:\n"
        "{\"title\": str, \"caption\": str, \"slides\": [\n"
        "  {\"type\":\"hook\",\"badge\":str,\"headline\":str,\"highlight_word\":str,\"body\":str},\n"
        "  {\"type\":\"step\",\"badge\":str,\"headline\":str,\"highlight_word\":str,\"body\":str},\n"
        "  {\"type\":\"source\",\"badge\":str,\"headline\":str,\"highlight_word\":str,\"body\":str,\"quote\":str,\"domain\":str},\n"
        "  {\"type\":\"metric\",\"badge\":str,\"headline\":str,\"highlight_word\":str,\"body\":str,\"metricValue\":str,\"metricLabel\":str},\n"
        "  {\"type\":\"cta\",\"badge\":str,\"headline\":str,\"highlight_word\":str,\"body\":str}\n"
        "]}\n"
        "Rules: keep each headline <= 9 words, body <= 24 words, highlight_word 1 word present in headline, concrete & zero fluff."
    )
    user = (
        f"Series Name: {series.get('name') or topic}\n"
        f"Weekly Topic: {topic}\n"
        f"CTA Style: {cta_variant} ({cta_prompt})\n"
        f"Hashtags: {' '.join('#' + t for t in tags)}\n"
        f"Recent Signals:\n{headline_context}\n"
        "Create a 5-slide weekly edition deck."
    )

    parsed: dict[str, Any] | None = None
    try:
        raw = call_llm(system, user, role="writer", phase="weekly_carousel", use_cache=False)
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", (raw or "").strip(), flags=re.I)
        candidate = json.loads(cleaned)
        if isinstance(candidate, dict) and isinstance(candidate.get("slides"), list) and len(candidate["slides"]) >= 2:
            parsed = candidate
    except Exception as exc:
        logger.info("Weekly carousel LLM fallback (%s)", type(exc).__name__)

    if parsed:
        title = humanize_copy(str(parsed.get("title") or f"{topic} — Weekly Brief"))[:140]
        caption = humanize_copy(str(parsed.get("caption") or f"{title}\n\n{cta_prompt}"))[:2000]
        slides: list[dict[str, Any]] = []
        for idx, raw_slide in enumerate(parsed["slides"][:8]):
            hl = humanize_copy(str(raw_slide.get("headline") or f"{topic} Update {idx + 1}"))[:120]
            slides.append({
                "id": f"series-slide-{idx + 1}",
                "type": str(raw_slide.get("type") or ("hook" if idx == 0 else ("cta" if idx == len(parsed["slides"]) - 1 else "step"))),
                "badge": str(raw_slide.get("badge") or f"WEEKLY {idx + 1:02d}")[:40],
                "headline": hl,
                "highlight_word": str(raw_slide.get("highlight_word") or "")[:32],
                "body": humanize_copy(str(raw_slide.get("body") or ""))[:260],
                "quote": str(raw_slide.get("quote") or "")[:220],
                "domain": str(raw_slide.get("domain") or "")[:60],
                "metricValue": str(raw_slide.get("metricValue") or "")[:20],
                "metricLabel": str(raw_slide.get("metricLabel") or "")[:50],
                "stepNumber": f"{idx + 1:02d}",
            })
        for t in tags:
            if f"#{t.lower()}" not in caption.lower() and len(caption) + len(t) + 3 < 2180:
                caption = f"{caption.rstrip()} #{t}"
        return title, caption.strip(), slides

    date_tag = datetime.now(timezone.utc).strftime("%b %d")
    lead_story = headlines[0]["title"] if headlines else f"What changed in {topic} this week"
    second_story = headlines[1]["title"] if len(headlines) > 1 else f"Why teams are rebuilding around {topic}"
    third_source = headlines[2]["source"] if len(headlines) > 2 else "Weekly Digest"
    third_quote = headlines[2]["title"] if len(headlines) > 2 else f"Teams automating {topic} cut cycle time across releases."

    short_topic = " ".join(topic.split()[:4]) or "Tech News"
    fallback_slides = [
        {
            "id": "series-slide-1",
            "type": "hook",
            "badge": f"WEEKLY BRIEF · {date_tag.upper()}",
            "headline": f"What Actually Moved {short_topic} This Week",
            "highlight_word": "Moved",
            "body": lead_story,
            "stepNumber": "01",
        },
        {
            "id": "series-slide-2",
            "type": "step",
            "badge": "SIGNAL 02",
            "headline": f"Top Shift Inside {short_topic} Right Now",
            "highlight_word": "Shift",
            "body": second_story,
            "stepNumber": "02",
        },
        {
            "id": "series-slide-3",
            "type": "source",
            "badge": "SOURCE WATCH",
            "headline": "Why Builders Are Paying Close Attention",
            "highlight_word": "Builders",
            "body": third_quote,
            "quote": third_quote,
            "domain": third_source,
            "stepNumber": "03",
        },
        {
            "id": "series-slide-4",
            "type": "metric",
            "badge": "THE TAKEAWAY",
            "headline": "Ship Faster With Verified Signal",
            "highlight_word": "Faster",
            "body": f"Skip hype cycles and focus on practical workflows shipping in {short_topic}.",
            "metricValue": "5x",
            "metricLabel": "faster weekly brief",
            "stepNumber": "04",
        },
        {
            "id": "series-slide-5",
            "type": "cta",
            "badge": "NEXT EDITION",
            "headline": f"Want Next Week's {short_topic} Drop?",
            "highlight_word": "Weekly",
            "body": cta_prompt,
            "stepNumber": "05",
        },
    ]
    hashtag_str = " ".join(f"#{t}" for t in tags)
    fallback_title = f"{topic} — Weekly Edition ({date_tag})"
    fallback_caption = f"{fallback_title}\n\n{lead_story}\n\n{cta_prompt}\n\n{hashtag_str}".strip()
    return fallback_title, fallback_caption, fallback_slides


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


def _build_render_page_html(slides: list[dict[str, Any]], theme_id: str, aspect_ratio: str, handle: str) -> str:
    payload = json.dumps(
        {
            "slides": slides,
            "themeId": theme_id,
            "aspectRatio": aspect_ratio,
            "handle": handle,
        },
        ensure_ascii=False,
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<link rel="preconnect" href="https://fonts.googleapis.com" />
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
<link href="https://fonts.googleapis.com/css2?family=Abril+Fatface&family=Anton&family=Archivo+Black&family=Archivo:wght@400;600;700;800&family=Barlow+Condensed:wght@700;800&family=Barlow:wght@400;500;700&family=Caveat:wght@600;700&family=Courier+Prime:wght@400;700&family=DM+Sans:wght@500;700&family=Fraunces:ital,opsz,wght@0,9..144,400..800;1,9..144,400..800&family=Fredoka:wght@500;600;700&family=IBM+Plex+Mono:wght@400;600;700&family=Inter+Tight:wght@600;700;800&family=Inter:wght@300;400;500;600;700;800;900&family=JetBrains+Mono:wght@400;500;600;700&family=Libre+Franklin:wght@600;700&family=Lora:ital,wght@0,400..700;1,400..700&family=Newsreader:ital,opsz,wght@0,6..72,400..700;1,6..72,400..700&family=Nunito:wght@500;600;700;800&family=Playfair+Display:ital,wght@0,500..900;1,500..900&family=Plus+Jakarta+Sans:wght@400;500;600;700;800&family=Press+Start+2P&family=Sora:wght@400;600;700&family=Space+Grotesk:wght@400;500;600;700;800&family=Space+Mono:wght@400;700&family=Syne:wght@500;600;700;800&family=Unbounded:wght@700;800&family=UnifrakturCook:wght@700&family=VT323&display=swap" rel="stylesheet" />
<style>*{{box-sizing:border-box;}}html,body{{margin:0;padding:0;overflow:hidden;background:#000;}}</style>
</head>
<body>
<div id="stage"></div>
<script type="module">
  import {{ renderSlideHTML }} from '/carousel_templates.js';
  const cfg = {payload};
  const params = new URLSearchParams(location.search);
  const idx = Math.max(0, Math.min(cfg.slides.length - 1, Number(params.get('idx') || 0)));
  document.getElementById('stage').innerHTML = renderSlideHTML(cfg.slides[idx], cfg.themeId, {{
    aspectRatio: cfg.aspectRatio,
    currentIndex: idx,
    totalCount: cfg.slides.length,
    handle: cfg.handle,
  }});
</script>
</body>
</html>"""


def _render_slides_with_browser(
    slides: list[dict[str, Any]],
    theme_id: str,
    aspect_ratio: str,
    handle: str,
    out_dir: Path,
) -> list[Path] | None:
    browser = _find_headless_browser()
    if not browser or not (FRONTEND_SRC_DIR / "carousel_templates.js").exists():
        return None

    w, h = (1080, 1080) if aspect_ratio == "square" else (1080, 1350)
    page_html = _build_render_page_html(slides, theme_id, aspect_ratio, handle).encode("utf-8")

    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, directory=str(FRONTEND_SRC_DIR), **kwargs)

        def log_message(self, format: str, *args: Any) -> None:
            return

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path == "/__render.html":
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(page_html)))
                self.end_headers()
                self.wfile.write(page_html)
                return
            super().do_GET()

    class ThreadingServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
        daemon_threads = True

    server = ThreadingServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    rendered: list[Path] = []
    profile_dir = Path(tempfile.mkdtemp(prefix="kiln_series_chrome_"))
    try:
        for idx in range(len(slides)):
            png_path = out_dir / f"slide_{idx + 1:02d}.png"
            jpg_path = out_dir / f"slide_{idx + 1:02d}.jpg"
            url = f"http://127.0.0.1:{port}/__render.html?idx={idx}"
            cmd = [
                browser,
                "--headless=new",
                "--disable-gpu",
                "--no-sandbox",
                "--hide-scrollbars",
                "--force-device-scale-factor=1",
                f"--user-data-dir={profile_dir}",
                f"--window-size={w},{h}",
                "--virtual-time-budget=2500",
                f"--screenshot={png_path}",
                url,
            ]
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=20,
                **windows_no_window_kwargs(),
            )
            if proc.returncode != 0 or not png_path.exists() or png_path.stat().st_size < 1000:
                return None
            img = cv2.imread(str(png_path))
            if img is None:
                return None
            if img.shape[1] != w or img.shape[0] != h:
                img = cv2.resize(img, (w, h), interpolation=cv2.INTER_AREA)
            cv2.imwrite(str(jpg_path), img, [cv2.IMWRITE_JPEG_QUALITY, 93])
            png_path.unlink(missing_ok=True)
            rendered.append(jpg_path)
        return rendered
    except Exception as exc:
        logger.info("Headless browser carousel capture fallback (%s)", type(exc).__name__)
        return None
    finally:
        server.shutdown()
        server.server_close()
        shutil.rmtree(profile_dir, ignore_errors=True)


def _render_slide_cv2(
    slide: dict[str, Any],
    idx: int,
    total: int,
    theme_id: str,
    aspect_ratio: str,
    handle: str,
    dest_jpg: Path,
) -> Path:
    theme = CAROUSEL_THEME_BY_ID.get(theme_id, CAROUSEL_THEME_BY_ID["kiln_neobrutalist"])
    w, h = (1080, 1080) if aspect_ratio == "square" else (1080, 1350)
    bg_bgr = _hex_to_bgr(theme["bg"])
    accent_bgr = _hex_to_bgr(theme["accent"])
    text_bgr = _hex_to_bgr(theme["text"])

    img = np.full((h, w, 3), bg_bgr, dtype=np.uint8)
    # Top accent bar + framed inner card
    cv2.rectangle(img, (0, 0), (w, 22), accent_bgr, -1)
    cv2.rectangle(img, (56, 64), (w - 56, h - 64), accent_bgr, 4)

    # Badge + slide counter
    badge = str(slide.get("badge") or f"WEEKLY {idx + 1:02d}").upper()[:28]
    cv2.rectangle(img, (88, 108), (88 + max(260, len(badge) * 20 + 48), 166), accent_bgr, -1)
    badge_text_bgr = bg_bgr if sum(accent_bgr) > 360 else (255, 255, 255)
    cv2.putText(img, badge, (108, 148), cv2.FONT_HERSHEY_DUPLEX, 0.85, badge_text_bgr, 2, cv2.LINE_AA)
    cv2.putText(img, f"{idx + 1:02d} / {total:02d}", (w - 220, 148), cv2.FONT_HERSHEY_DUPLEX, 0.95, accent_bgr, 2, cv2.LINE_AA)

    # Headline
    headline = str(slide.get("headline") or "").strip()
    y = 290
    for line in textwrap.wrap(headline, width=22)[:5]:
        cv2.putText(img, line, (92, y), cv2.FONT_HERSHEY_DUPLEX, 2.0, text_bgr, 4, cv2.LINE_AA)
        y += 88

    # Divider
    y += 28
    cv2.line(img, (92, y), (w - 92, y), accent_bgr, 3)
    y += 72

    # Body text / metric / quote
    body_text = str(slide.get("body") or slide.get("quote") or "").strip()
    if slide.get("metricValue"):
        cv2.putText(img, str(slide["metricValue"]), (92, y + 10), cv2.FONT_HERSHEY_DUPLEX, 2.2, accent_bgr, 4, cv2.LINE_AA)
        y += 86
    for line in textwrap.wrap(body_text, width=38)[:7]:
        if y > h - 180:
            break
        cv2.putText(img, line, (92, y), cv2.FONT_HERSHEY_SIMPLEX, 1.05, text_bgr, 2, cv2.LINE_AA)
        y += 52

    # Footer
    cv2.line(img, (88, h - 140), (w - 88, h - 140), accent_bgr, 2)
    cv2.putText(img, handle[:32], (92, h - 92), cv2.FONT_HERSHEY_DUPLEX, 0.85, text_bgr, 2, cv2.LINE_AA)
    cv2.putText(img, theme["name"][:28], (w - 480, h - 92), cv2.FONT_HERSHEY_SIMPLEX, 0.78, accent_bgr, 2, cv2.LINE_AA)

    cv2.imwrite(str(dest_jpg), img, [cv2.IMWRITE_JPEG_QUALITY, 93])
    return dest_jpg


def render_carousel_slides_to_files(
    slides: list[dict[str, Any]],
    theme_id: str = "kiln_neobrutalist",
    aspect_ratio: str = "portrait",
    handle: str = "@kilnstudio",
    out_dir: Path | None = None,
    *,
    allow_browser: bool = True,
) -> list[str]:
    """Render carousel slides into COLLECTION_ROOT JPEG files and return relative MEDIA_ROOT paths."""
    target_dir = out_dir or (creator_library.COLLECTION_ROOT / f"series_{uuid4().hex[:10]}")
    target_dir.mkdir(parents=True, exist_ok=True)
    safe_theme = theme_id if theme_id in CAROUSEL_THEME_BY_ID else "kiln_neobrutalist"
    safe_ratio = aspect_ratio if aspect_ratio in {"portrait", "square"} else "portrait"

    rendered: list[Path] | None = None
    if allow_browser:
        rendered = _render_slides_with_browser(slides, safe_theme, safe_ratio, handle, target_dir)
    if not rendered:
        for f in target_dir.glob("slide_*"):
            f.unlink(missing_ok=True)
        rendered = [
            _render_slide_cv2(
                slide,
                idx,
                len(slides),
                safe_theme,
                safe_ratio,
                handle,
                target_dir / f"slide_{idx + 1:02d}.jpg",
            )
            for idx, slide in enumerate(slides)
        ]

    rel_paths: list[str] = []
    for path in rendered:
        try:
            rel_paths.append(path.relative_to(creator_library.MEDIA_ROOT).as_posix())
        except ValueError:
            rel_paths.append(path.as_posix())
    return rel_paths


def generate_carousel_for_series(template_id: int, *, allow_browser: bool = True) -> dict[str, Any]:
    """Generate a carousel for a saved Weekly Series and store it in the 7-day Collection Vault."""
    series_list = creator_store.list_series_templates()
    series = next((s for s in series_list if int(s["id"]) == int(template_id)), None)
    if not series:
        raise ValueError(f"Series template {template_id} not found")

    structure = dict(series.get("structure") or {})
    preset = dict(series.get("default_preset") or {})
    theme_id = str(structure.get("carousel_theme") or preset.get("carousel_theme") or "kiln_neobrutalist")
    if theme_id not in CAROUSEL_THEME_BY_ID:
        theme_id = "kiln_neobrutalist"
    aspect_ratio = str(structure.get("aspect_ratio") or preset.get("aspect_ratio") or "portrait")
    handle = str(structure.get("handle") or preset.get("handle") or "@kilnstudio").strip() or "@kilnstudio"
    topic = str(structure.get("topic") or series.get("name") or "Weekly Series").strip()

    title, caption, slides = build_weekly_carousel_slides(series)
    out_dir = creator_library.COLLECTION_ROOT / f"series_{template_id}_{uuid4().hex[:8]}"
    files = render_carousel_slides_to_files(
        slides,
        theme_id=theme_id,
        aspect_ratio=aspect_ratio,
        handle=handle,
        out_dir=out_dir,
        allow_browser=allow_browser,
    )

    asset = creator_library.create_asset(
        "carousel",
        title,
        caption,
        files,
        metadata={
            "theme": theme_id,
            "aspect_ratio": aspect_ratio,
            "author_handle": handle,
            "slides": slides,
            "series_id": int(template_id),
            "series_name": series["name"],
            "topic": topic,
            "weekly_auto": bool(structure.get("auto_weekly")),
        },
        tags=series.get("hashtags") or [],
    )

    now_iso = creator_library.utc_iso()
    structure["last_generated_at"] = now_iso
    structure["last_asset_id"] = asset.get("id", "")
    structure["last_title"] = title
    with creator_store.connect() as db:
        db.execute(
            "UPDATE series_templates SET structure_json=? WHERE id=?",
            (json.dumps(structure, ensure_ascii=False), int(template_id)),
        )

    updated = next((s for s in creator_store.list_series_templates() if int(s["id"]) == int(template_id)), series)
    return {"asset": asset, "series": updated, "slides": slides, "theme": theme_id}


def _parse_utc(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(str(raw))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except (ValueError, TypeError):
        return None


def run_due_weekly_series(*, max_per_run: int = 3, allow_browser: bool = True) -> int:
    """Auto-create weekly carousels for recurring series whose 7-day cadence is due."""
    now = datetime.now(timezone.utc)
    generated = 0
    for series in creator_store.list_series_templates():
        if generated >= max_per_run:
            break
        structure = dict(series.get("structure") or {})
        if not structure.get("auto_weekly"):
            continue
        last_dt = _parse_utc(structure.get("last_generated_at"))
        if last_dt is not None and (now - last_dt) < timedelta(days=7):
            continue
        try:
            generate_carousel_for_series(int(series["id"]), allow_browser=allow_browser)
            generated += 1
            logger.info("Auto-generated weekly carousel for series #%s (%s)", series["id"], series.get("name"))
        except Exception as exc:
            logger.warning("Weekly carousel auto-generation failed for series #%s (%s)", series.get("id"), type(exc).__name__)
    return generated
