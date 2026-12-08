"""
Writer Agent: Drafts comprehensive, structured, citation-grounded content.
"""

from datetime import datetime, timezone
import re
from backend.services.content_pipeline.state import ContentPipelineState, PipelineStepLog
from backend.services.rag import call_llm
from backend.utils.logging_config import logger


class WriterAgent:
    """
    Synthesizes research and verified claims into a cohesive, publication-ready article.
    Strictly attaches bracketed citations to every claim.
    """

    def run(self, state: ContentPipelineState) -> ContentPipelineState:
        logger.info(f"WriterAgent: Drafting content for iteration {state.current_iteration}...")
        state.status = "WRITING"

        # Build context from sources and verified claims
        sources_text = "\n".join(
            f"[Source {c.index}: {c.source_domain}] {c.title} (Published: {c.published_at})"
            for c in state.citations
        )

        claims_text = "\n".join(
            f"- [{c.status}] ({c.confidence_score*100:.0f}% confidence | Corroborated by: {', '.join(c.corroborating_domains)}): {c.statement}"
            for c in state.verified_claims
        )

        # Include feedback if revising
        revision_context = ""
        if state.critiques:
            latest_critique = state.critiques[-1]
            revision_context = f"""
CRITICAL EDITOR REVISION INSTRUCTIONS:
The previous draft scored {latest_critique.score}/100 and required revisions.
Specific feedback to address:
{latest_critique.feedback}

Missing citations flagged:
{', '.join(latest_critique.missing_citations) if latest_critique.missing_citations else 'None'}
"""

        voice_guidance = ""
        try:
            from backend.services.creator_store import voice_profile
            profile = voice_profile().get("voice_profile", {})
            if profile:
                voice_guidance = f"""
CREATOR VOICE PROFILE (measured locally from the creator's own transcript samples):
- Average words per sentence: {profile.get('average_words_per_sentence', 'unknown')}
- Average sentence characters: {profile.get('average_sentence_characters', 'unknown')}
- First-person words per 100: {profile.get('first_person_words_per_100', 'unknown')}
- Contractions per 100: {profile.get('contractions_per_100', 'unknown')}
- Repeated phrases: {', '.join(profile.get('repeated_phrases', [])) or 'none detected'}
- Opening patterns (examples; do not reuse their exact wording): {' | '.join(profile.get('opening_examples', [])) or 'none detected'}
Use these patterns as a guide. Never claim to be the creator and do not copy sample phrases.
"""
        except Exception:
            pass

        performance_guidance = ""
        try:
            import json
            from backend.services import creator_store
            learnings = creator_store.get_performance_learnings()
            learning_lines: list[str] = []
            if learnings:
                if learnings.get("best_hours"):
                    learning_lines.append(f"- Best posting hours (UTC/local sample): {', '.join(str(h) for h in learnings['best_hours'][:3])}")
                if learnings.get("top_formats"):
                    learning_lines.append(f"- Highest-performing formats: {', '.join(learnings['top_formats'][:3])}")
                if learnings.get("winning_patterns"):
                    learning_lines.append(f"- Observed hook patterns: {'; '.join(learnings['winning_patterns'][:3])}")
            posts = creator_store.rows("SELECT caption,insights_json FROM published_posts WHERE creator_id=1 AND platform='instagram' ORDER BY published_at DESC LIMIT 30")
            scored = []
            for post in posts:
                caption = (post.get("caption") or "").strip()
                if not caption:
                    continue
                try:
                    metrics = json.loads(post.get("insights_json") or "{}")
                except (TypeError, json.JSONDecodeError):
                    metrics = {}
                score = sum(float(metrics.get(key) or 0) for key in ("total_interactions", "likes", "comments", "shares", "saved", "views"))
                scored.append((score, caption))
            top = sorted(scored, key=lambda item: item[0], reverse=True)[:3]
            if (top and any(score > 0 for score, _caption in top)) or learning_lines:
                examples = "\n".join(f"- Observed high-performing caption/hook: {caption[:500]}" for _score, caption in top if _score > 0)
                learned_block = "\n".join(learning_lines)
                performance_guidance = f"""
TOP-PERFORMING CREATOR POSTS & ACCOUNT LEARNINGS (performance is relative to the creator's own account):
{learned_block}
{examples}
Use their hook structure and pacing as optional style context. Do not copy exact wording, claims, or details.
"""
        except Exception:
            pass

        depth_words = {"quick": 150, "standard": 400, "deep": 900}.get(state.depth, 400)
        if state.depth == "quick":
            article_structure = "# Headline\n## What happened\n## Why it matters\n## Sources"
        elif state.depth == "deep":
            article_structure = ("# Headline\n## Executive Summary\n## Background\n## Detailed Analysis\n"
                                 "## Counterpoints and Uncertainty\n## Practical Implications\n## Verified Sources")
        else:
            article_structure = ("# Headline\n## Summary\n## Analysis\n## Why it matters\n## Sources")
        system_prompt = f"""You are a sharp, authoritative technical writer and analyst.
Your mandate is to produce a clear, concrete, publication-ready intelligence piece grounded strictly in the provided verified claims and sources.

CRITICAL EDITORIAL PRINCIPLES:
1. CONCRETE SUBSTANCE OVER FILLER:
   - Never write vague meta-commentary (e.g., "experts noted several changes", "many tools were tested without naming them").
   - Use ONLY concrete names, versions, metrics, commands, dates, and mechanisms present in the verified claims and primary sources (or clearly general domain mechanics when explaining how a named technology works—never invent benchmarks or fake tool results).
   - Include practical commands, snippets, or comparison tables only when they clarify real facts from the topic.
2. ANTI-CLICHE, HUMANIZER & ANTI-REPETITION DISCIPLINE:
   - Never use empty AI filler phrases such as "In today's fast-paced world", "game-changer", "revolutionize", "delve into", "testament to", "unlock the power", "double-edged sword", or "landscape".
   - Avoid structural AI tells: no staged "not just X, it's Y" contrasts, no forced groups of three (triads), no em-dash overuse, no bold-label bullet spam (`**Point:** ...`), and no inflated one-line summary closers.
   - Vary sentence lengths and paragraph openings like a sharp human writer; every sentence must add concrete value or evidence.
3. CITATION RIGOR:
   - Ground external news events, benchmarks, and claims with inline citations like [Source X: domain.com].
   - Mark multi-domain corroborated claims with [VERIFIED: >=2 Sources].
   - Mark single-source claims transparently with [SINGLE-SOURCE: domain.com].
4. ARTICLE STRUCTURE (follow the selected depth):
{article_structure}

Audience: {state.target_audience}
Editorial Tone & Style: {state.editorial_tone}
Output language: {state.language}. Write naturally in this language, not as a word-for-word translation.
Target depth: {state.depth}, approximately {depth_words} words. Preserve all figures and proper names from verified facts.
{voice_guidance}
{performance_guidance}
{revision_context}
"""

        user_prompt = f"""Topic: {state.topic}

Verified Claims:
{claims_text}

Available Primary Sources:
{sources_text}

Draft the verified intelligence article now:"""

        draft_tier = "fast" if (state.current_iteration == 0 and state.max_revisions > 0) else "strong"
        draft = call_llm(
            system_prompt,
            user_prompt,
            role="writer",
            tier=draft_tier,
            phase=f"writer_iter_{state.current_iteration}",
        )
        fact_statements = "\n".join(claim.statement for claim in state.verified_claims)
        required_numbers = sorted(set(re.findall(r"\b\d+(?:[.,]\d+)*(?:%|x|K|M|B)?\b", fact_statements)))
        missing_numbers = [number for number in required_numbers if number not in draft]
        if missing_numbers:
            try:
                draft = call_llm(
                    "Revise the draft to preserve the listed figures and names from verified claims. "
                    "Keep the requested language and depth. Do not invent new facts; return only the revised draft.",
                    f"Figures that must appear exactly: {', '.join(missing_numbers)}\n\nVerified claims:\n{claims_text}\n\nDraft:\n{draft}",
                    role="writer",
                )
                missing_numbers = [number for number in required_numbers if number not in draft]
            except Exception as exc:
                logger.warning(f"WriterAgent: Figure preservation fix pass failed: {exc}")
        state.current_draft = draft

        log_entry = PipelineStepLog(
            step_name=f"Drafting (Iteration {state.current_iteration})",
            agent_name="WriterAgent",
            timestamp=datetime.now(timezone.utc).isoformat(),
            summary=f"Drafted article ({len(draft.split())} words) with inline citations.",
            details={"word_count": len(draft.split()), "iteration": state.current_iteration,
                     "required_figures_missing_after_fix": missing_numbers}
        )
        state.step_logs.append(log_entry)
        return state
