"""
Content Creator Repurposing Engine.
Transforms verified intelligence into:
1. LinkedIn Post
2. Carousel Slides (Multi-slide layout with per-slide copy)
3. Viral Reel / TikTok Video Script (with visual cues & audio timestamps)
4. Infometry Technical Blog
"""

import json
import re
from typing import Dict, Any, List
from backend.services.rag import call_llm
from backend.utils.logging_config import logger


_ANTI_SLOP_RULES = (
    "WRITING & HUMANIZER RULES:\n"
    "- Never use cliché openers or AI filler ('In today's fast-paced world', 'game-changer', 'revolutionize', 'delve into', 'unlock', 'leverage', 'landscape', 'testament to', 'Hey network').\n"
    "- Strip structural AI tells: avoid staged 'It is not X, it is Y' contrasts, forced groups of three, em-dash spam, bold-label bullet clutter, and inflated one-line closers.\n"
    "- Vary sentence rhythm naturally. Do not repeat the same idea, statistic, or sentence opener across paragraphs or slides.\n"
    "- Use concrete names, numbers, mechanisms, and real trade-offs from the provided context. Never invent unsupported tools or stats."
)


class ContentRepurposer:
    """
    Transforms fact-checked, cited research into creator-ready social and editorial assets.
    """

    FORMATS = ["linkedin_post", "carousel_slides", "viral_reel_script", "infometry_blog"]

    def repurpose(self, format_type: str, topic: str, content: str, claims: List[Dict[str, Any]] = None, language: str = "English") -> Dict[str, Any]:
        logger.info(f"ContentRepurposer: Generating format '{format_type}' for topic '{topic}'")
        self.language = language

        claims_summary = ""
        if claims:
            claims_summary = "\n".join(
                f"- [{c.get('status', 'VERIFIED')}] ({c.get('domain_count', 2)} sources): {c.get('statement')}"
                for c in claims[:6]
            )

        if format_type == "linkedin_post":
            return self._generate_linkedin(topic, content, claims_summary)
        elif format_type == "carousel_slides":
            return self._generate_carousel(topic, content, claims_summary)
        elif format_type == "viral_reel_script":
            return self._generate_reel_script(topic, content, claims_summary)
        elif format_type == "infometry_blog":
            return self._generate_infometry_blog(topic, content, claims_summary)
        else:
            raise ValueError(f"Unknown format type: {format_type}. Supported: {self.FORMATS}")

    def _creator_preferences(self, prompt: str) -> str:
        guidance = (
            f"\nOutput language: {getattr(self, 'language', 'English')}. "
            "Write naturally in this language; preserve all facts, figures, and proper names. "
            "Use 3 to 5 relevant hashtags at most.\n"
            + _ANTI_SLOP_RULES
        )
        try:
            from backend.services.creator_store import get_performance_learnings, voice_profile
            profile = voice_profile().get("voice_profile", {})
            if profile:
                guidance += (
                    f"\nMatch the creator's measured cadence: about {profile.get('average_words_per_sentence')} words per sentence; "
                    f"first-person rate {profile.get('first_person_words_per_100')} per 100 words; "
                    f"contractions {profile.get('contractions_per_100')} per 100 words. "
                    "Do not copy sample phrases verbatim."
                )
            learnings = get_performance_learnings()
            if learnings and learnings.get("winning_patterns"):
                guidance += f"\nAccount hook learnings: {'; '.join(learnings['winning_patterns'][:2])}."
        except Exception:
            pass
        return prompt + guidance

    def _generate_linkedin(self, topic: str, content: str, claims: str) -> Dict[str, Any]:
        system_prompt = """You are an analytical tech writer and builder writing a high-signal LinkedIn post.
Convert this verified research into a crisp, memorable post that builders actually bookmark and debate.

STRUCTURE & STYLE (Thought Leadership + Proof First):
- Line 1 (Hook): Open with a concrete engineering decision, surprising verified metric, or observed tension (max 16 words). No greetings, maxims, or staging fluff.
- Body: Use uneven 1-2 sentence paragraphs with blank lines between them. Every paragraph must add a NEW fact, tool, trade-off, or limitation—never invent founder anecdotes.
- Concrete Takeaways: 3-4 concise bullet points (`- `) naming real tools, behaviors, metrics, or practical actions from the context.
- Caveat / Trade-off: Name limits or where single-source evidence is still early.
- Closing: One specific question that invites builders to compare real experience (never generic engagement bait), followed by 3-5 relevant hashtags on the last line."""

        user_prompt = f"Topic: {topic}\n\nVerified Research & Claims:\n{claims}\n\nTechnical Intelligence Context:\n{content[:3500]}"
        post_text = call_llm(self._creator_preferences(system_prompt), user_prompt, role="repurposer")
        return {
            "format": "linkedin_post",
            "title": "LinkedIn Thought Leadership Post",
            "formatted_output": post_text
        }

    def _generate_carousel(self, topic: str, content: str, claims: str) -> Dict[str, Any]:
        system_prompt = """You are a senior editorial designer and social strategist building a 6 to 8 slide LinkedIn/Instagram carousel.
Every slide is rendered directly onto a fixed 1080px image card, so clarity, scannability, and zero fluff are mandatory.

NARRATIVE ARC & CONVERSION JOBS (assign each slide one job):
- Slide 1 (`hook`): A scroll-stopping 4-8 word tension/curiosity/contrarian headline + crisp 1-2 line promise showing why this matters right now.
- Slide 2 (`step` or `metric`): Payoff, proof, or hard benchmark right away so readers keep swiping.
- Middle Slides (`step`, `metric`, `source`, or `checklist`):
  * Each slide MUST cover ONE distinct angle, named tool/workflow, verified benchmark, or risk — never repeat or paraphrase an earlier slide.
  * Make at least one slide an immediately saveable checklist or step-by-step framework (`checklist`).
  * Include at least one `metric` or `source` slide if verified figures or multi-source warnings exist.
- Final Slide (`cta`): One crisp synthesis line + a specific Save/Comment keyword prompt tied to the topic.

FORMATTING RULES FOR RENDERED SLIDE CARDS (CRITICAL):
- Write PLAIN TEXT only inside JSON string fields. NEVER put Markdown (`**`, `*`, `#`, backticks) inside `headline`, `badge`, `body`, or `source_tag` because cards display characters literally.
- `headline`: 4 to 8 punchy words. Complete thought, no trailing ellipsis.
- `highlight_word`: 1 or 2 words that appear EXACTLY (exact spelling) inside `headline`.
- `body`: 18 to 38 words across 2 short lines separated by `\\n`. High signal, zero filler.
- `badge`: 1 to 3 uppercase words (e.g. "CORE SHIFT", "BENCHMARK", "TOOL 01", "WATCH OUT", "CHECKLIST", "SAVE THIS").
- `type`: MUST be one of `"hook"`, `"step"`, `"metric"`, `"source"`, `"checklist"`, `"cta"`.
- `source_tag`: short domain or verification label (e.g. "Verified · >=2 sources", "github.com", "Single-source signal").

Return ONLY valid JSON:
{
  "title": "short deck title",
  "slides": [
    {
      "slide_number": 1,
      "type": "hook",
      "badge": "INSIGHT",
      "headline": "...",
      "highlight_word": "...",
      "body": "Line 1...\\nLine 2...",
      "source_tag": "..."
    }
  ]
}"""

        user_prompt = f"""Topic: {topic}

Verified Claims & Research:
{claims}

Synthesized Technical Intelligence:
{content[:3500]}

Generate the 6-8 slide carousel JSON now. Keep every slide distinct, concrete, and free of raw markdown characters."""

        raw = call_llm(self._creator_preferences(system_prompt), user_prompt, role="repurposer")
        try:
            cleaned = self._clean_json(raw)
            data = json.loads(cleaned)
            slides = self._normalize_slides(data.get("slides", []))
            if not slides:
                raise ValueError("Model returned zero valid slides.")
            return {
                "format": "carousel_slides",
                "title": self._strip_markdown(data.get("title")) or f"Carousel: {topic}",
                "slides": slides,
                "formatted_output": self._format_carousel_text(slides)
            }
        except Exception as e:
            logger.warning(f"ContentRepurposer: Carousel JSON parse fallback ({e})")
            return {
                "format": "carousel_slides",
                "title": f"Carousel: {topic}",
                "slides": [],
                "formatted_output": raw
            }

    def _generate_reel_script(self, topic: str, content: str, claims: str) -> Dict[str, Any]:
        system_prompt = """You are a short-form video director writing a tight 45-55 second spoken script for YouTube Shorts / Instagram Reels.
Write for how people actually speak out loud: short sentences, natural contractions, zero corporate or narrator clichés.
Include specific names, metrics, or tools from the verified context—never vague summaries.

EXACT OUTPUT FORMAT (separate every scene with `---` on its own line; NEVER use markdown pipe tables):
[0:00 - 0:03] HOOK
VISUAL CUE: Dynamic movement or striking UI/visual event on frame 0 (never a static logo or talking-head warmup).
VOICEOVER: One punchy spoken hook line (<= 12 words) that lands tension or curiosity on frame 0 with zero slow greeting.
ON-SCREEN TEXT: 3-5 bold words.

---

[0:03 - 0:15] THE PROBLEM
VISUAL CUE: Concrete B-roll or UI cutaway.
VOICEOVER: 2 short spoken sentences explaining what changed or why people get this wrong.
ON-SCREEN TEXT: Short visual callout.

---

[0:15 - 0:38] THE BREAKDOWN
VISUAL CUE: Screen recording, terminal/code, or side-by-side comparison.
VOICEOVER: 3-4 crisp spoken sentences walking through the concrete facts, tools, or numbers.
ON-SCREEN TEXT: Key metric or tool name.

---

[0:38 - 0:48] REALITY CHECK
VISUAL CUE: Close-up or highlighted source snippet.
VOICEOVER: One practical caveat, trade-off, or pro tip.
ON-SCREEN TEXT: Key warning or takeaway.

---

[0:48 - 0:55] CTA
VISUAL CUE: End-card or creator to camera.
VOICEOVER: One natural spoken CTA tied to the topic (e.g., save/comment question).
ON-SCREEN TEXT: SAVE THIS + 2-word topic cue."""

        user_prompt = f"Topic: {topic}\n\nVerified Claims:\n{claims}\n\nTechnical Intelligence Context:\n{content[:3000]}"
        script_text = call_llm(self._creator_preferences(system_prompt), user_prompt, role="repurposer")
        return {
            "format": "viral_reel_script",
            "title": "Viral Reel / Short Video Script",
            "formatted_output": script_text
        }

    def _generate_infometry_blog(self, topic: str, content: str, claims: str) -> Dict[str, Any]:
        system_prompt = """You are a senior technical editor writing a crisp, deeply useful Infometry Field Guide.
Adapt sections naturally to the topic—do not force irrelevant boilerplate headings or repeat points from the summary.

Structure:
# Clear, Specific Title
## TL;DR (3 concrete takeaways)
## What Actually Changed & Why It Matters
## Technical / Practical Breakdown (concrete tools, workflows, figures, or comparisons grounded in the sources)
## Verification, Limits & Trade-offs (distinguish >=2-source verified facts from single-source claims)
## Actionable Next Steps
## Sources

Cite facts inline with [Source X: domain.com] where appropriate."""

        user_prompt = f"Topic: {topic}\n\nVerified Claims:\n{claims}\n\nTechnical Intelligence Context:\n{content[:3500]}"
        blog_text = call_llm(self._creator_preferences(system_prompt), user_prompt, role="repurposer")
        return {
            "format": "infometry_blog",
            "title": "Infometry In-Depth Technical Blog",
            "formatted_output": blog_text
        }

    @staticmethod
    def _strip_markdown(value: Any) -> str:
        text = str(value or "").strip()
        text = re.sub(r"\*\*([^*]+)\*\*", r"\1", text)
        text = re.sub(r"__([^_]+)__", r"\1", text)
        text = re.sub(r"`([^`]+)`", r"\1", text)
        text = re.sub(r"^#{1,6}\s+", "", text, flags=re.MULTILINE)
        return text.replace("**", "").strip()

    @classmethod
    def _normalize_slides(cls, raw_slides: Any) -> List[Dict[str, Any]]:
        if not isinstance(raw_slides, list):
            return []
        valid_types = {"hook", "step", "metric", "source", "checklist", "cta"}
        slides = []
        total = len(raw_slides)
        for idx, raw in enumerate(raw_slides):
            if not isinstance(raw, dict):
                continue
            slide_type = str(raw.get("type") or "").strip().lower()
            if slide_type not in valid_types:
                slide_type = "hook" if idx == 0 else ("cta" if idx == total - 1 else "step")
            headline = cls._strip_markdown(raw.get("headline"))
            body = cls._strip_markdown(raw.get("body"))
            if not headline and not body:
                continue
            badge = cls._strip_markdown(raw.get("badge")).upper() or (
                "INSIGHT" if idx == 0 else ("SAVE THIS" if idx == total - 1 else f"POINT {idx + 1:02d}")
            )
            highlight = cls._strip_markdown(raw.get("highlight_word"))
            if highlight and highlight.lower() not in headline.lower():
                highlight = ""
            slides.append({
                "slide_number": int(raw.get("slide_number") or (idx + 1)),
                "type": slide_type,
                "badge": badge[:32],
                "headline": headline[:140],
                "highlight_word": highlight[:40],
                "body": body[:420],
                "source_tag": cls._strip_markdown(raw.get("source_tag"))[:60],
            })
        return slides

    @staticmethod
    def _clean_json(text: str) -> str:
        text = text.strip()
        if text.startswith("```"):
            lines = text.splitlines()
            if lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].startswith("```"):
                lines = lines[:-1]
            text = "\n".join(lines).strip()
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end > start:
            return text[start:end + 1]
        return text

    @staticmethod
    def _format_carousel_text(slides: List[Dict[str, Any]]) -> str:
        blocks = []
        for s in slides:
            badge = s.get('badge', '')
            badge_str = f" [{badge}]" if badge else ""
            blocks.append(
                f"--- SLIDE {s.get('slide_number', '')}{badge_str} ---\n"
                f"HEADLINE: {s.get('headline', '')}\n"
                f"{s.get('body', '')}\n"
                f"[Source / Tag: {s.get('source_tag', '')}]"
            )
        return "\n\n".join(blocks)

