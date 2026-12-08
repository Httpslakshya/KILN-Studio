import hashlib
import time

from backend.config.settings import settings
from backend.vectorstore.qdrant import get_vector_db, get_qdrant_client
from backend.utils.logging_config import logger

_LLM_CACHE: dict[str, tuple[float, str]] = {}
_LLM_CACHE_TTL_SECONDS = 600
_LLM_CACHE_MAX_ENTRIES = 64

def index_document(filename: str, file_path: str) -> int:
    """
    Loads, splits, and embeds a PDF file into Qdrant.
    
    Returns:
        int: Number of pages indexed.
    """
    logger.info(f"Indexing process started for file: {filename}")
    try:
        from langchain_community.document_loaders import PyPDFLoader
        from langchain_text_splitters import RecursiveCharacterTextSplitter

        loader = PyPDFLoader(file_path)
        docs = loader.load()
        page_count = len(docs)
        logger.info(f"Successfully loaded {page_count} pages from {filename}.")
        
        # Split documents into chunks with optimal context window
        text_splitter = RecursiveCharacterTextSplitter(
            chunk_size=1500,
            chunk_overlap=200
        )
        chunks = text_splitter.split_documents(docs)
        
        # Set normalized metadata
        for chunk in chunks:
            chunk.metadata["source"] = filename
            if "page" in chunk.metadata:
                chunk.metadata["page_label"] = str(chunk.metadata["page"] + 1)
            else:
                chunk.metadata["page_label"] = "1"
                
        # Index in Qdrant with rate-limiting backoff
        from backend.api.documents import _index_chunks_with_backoff
        vector_db = get_vector_db()
        _index_chunks_with_backoff(vector_db, chunks, batch_size=30)
        logger.info(f"Added {len(chunks)} chunks to Qdrant collection for '{filename}'.")
        return page_count
        
    except Exception as e:
        logger.error(f"Error during indexing of document {filename}: {e}", exc_info=True)
        raise RuntimeError(f"Failed to process and index PDF: {e}")

def delete_document_vectors(filename: str):
    """Deletes all vectorized points associated with the filename source."""
    logger.info(f"Deleting vector points in Qdrant for document: {filename}")
    try:
        from qdrant_client.http import models as rest

        client = get_qdrant_client()
        client.delete(
            collection_name="chatpdf",
            points_selector=rest.Filter(
                must=[
                    rest.FieldCondition(
                        key="metadata.source",
                        match=rest.MatchValue(value=filename)
                    )
                ]
            )
        )
        logger.info(f"Successfully deleted vectors for document: {filename}")
    except Exception as e:
        logger.error(f"Failed to delete Qdrant points for {filename}: {e}", exc_info=True)

def _chat_messages(system_prompt: str, user_query: str) -> list[dict]:
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_query},
    ]


def _call_ollama(system_prompt: str, user_query: str) -> str:
    """Call a local Ollama model; no prompt leaves the machine through this provider."""
    import json
    import urllib.error
    import urllib.request

    from backend.services.ollama_runtime import ensure_ollama_server
    if not ensure_ollama_server():
        raise RuntimeError("Ollama is not reachable. Kiln tried the local service; start Ollama and verify the configured model is installed.")

    body = {
        "model": settings.OLLAMA_MODEL,
        "messages": _chat_messages(system_prompt, user_query),
        "stream": False,
        "think": False,
        "options": {"temperature": 0.2, "num_predict": 2048},
    }
    for attempt_body in (body, {k: v for k, v in body.items() if k != "think"}):
        payload = json.dumps(attempt_body).encode("utf-8")
        request = urllib.request.Request(
            f"{settings.OLLAMA_BASE_URL}/api/chat", data=payload,
            headers={"Content-Type": "application/json"}, method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=180) as response:
                data = json.loads(response.read().decode("utf-8"))
            break
        except urllib.error.HTTPError as exc:
            if exc.code == 400 and "think" in attempt_body:
                continue
            raise
    content = data.get("message", {}).get("content", "")
    if not content.strip():
        raise RuntimeError("Ollama returned an empty response")
    return content


def _select_model(provider: str, role: str, tier: str) -> str:
    resolved = tier if tier in {"fast", "strong"} else (
        "fast" if role in {"researcher", "verifier"} else "strong"
    )
    if provider == "groq":
        return settings.GROQ_FAST_MODEL if resolved == "fast" else settings.GROQ_MODEL
    if provider == "gemini":
        return settings.GEMINI_FAST_MODEL if resolved == "fast" else settings.GEMINI_MODEL
    return settings.OLLAMA_MODEL


def _call_groq_direct(system_prompt: str, user_query: str, key_override: str = None, *, model_override: str = "") -> tuple[str, dict]:
    """Call the configured Groq free-tier model and return (content, quota_meta)."""
    from openai import OpenAI
    keys = [key_override] if key_override else settings.groq_keys
    if not keys:
        raise ValueError("GROQ_API_KEY is not configured")
    model = model_override or settings.GROQ_MODEL
    last_error = None
    for key in keys:
        try:
            client = OpenAI(api_key=key, base_url="https://api.groq.com/openai/v1", max_retries=0, timeout=45.0)
            quota = {"model": model, "remaining_requests": "", "remaining_tokens": ""}
            if hasattr(client.chat.completions, "with_raw_response"):
                raw = client.chat.completions.with_raw_response.create(
                    model=model, temperature=0.2,
                    messages=_chat_messages(system_prompt, user_query),
                    max_tokens=2400,
                )
                headers = getattr(raw, "headers", {}) or {}
                quota["remaining_requests"] = str(headers.get("x-ratelimit-remaining-requests", ""))
                quota["remaining_tokens"] = str(headers.get("x-ratelimit-remaining-tokens", ""))
                response = raw.parse()
            else:
                response = client.chat.completions.create(
                    model=model, temperature=0.2,
                    messages=_chat_messages(system_prompt, user_query),
                    max_tokens=2400,
                )
            answer = response.choices[0].message.content or ""
            if answer.strip():
                return answer, quota
        except Exception as exc:
            last_error = exc
    raise RuntimeError(f"All configured Groq keys failed: {last_error}")

def _call_openrouter_direct(system_prompt: str, user_query: str, model: str = "meta-llama/llama-3.3-70b-instruct") -> str:
    """Invokes OpenRouter API."""
    api_key = settings.OPENROUTER_API_KEY
    if not api_key:
        raise ValueError("OPENROUTER_API_KEY not set.")
    from openai import OpenAI
    client = OpenAI(
        api_key=api_key,
        base_url="https://openrouter.ai/api/v1",
        default_headers={"HTTP-Referer": "https://docmind.ai", "X-Title": "DocMind"}
    )
    response = client.chat.completions.create(
        model=model,
        temperature=0.2,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_query}
        ]
    )
    return response.choices[0].message.content

def _call_gemini_direct(system_prompt: str, user_query: str, *, model_override: str = "") -> str:
    """Invokes Google Gemini API."""
    gemini_key = settings.GEMINI_API_KEY
    if not gemini_key:
        raise ValueError("GEMINI_API_KEY not set.")
    from google import genai
    from google.genai import types
    client = genai.Client(api_key=gemini_key)
    full_prompt = f"{system_prompt}\n\nUser Question:\n{user_query}"
    response = client.models.generate_content(
        model=model_override or settings.GEMINI_MODEL,
        contents=full_prompt,
        config=types.GenerateContentConfig(temperature=0.2, max_output_tokens=4096),
    )
    return response.text

def call_llm(
    system_prompt: str,
    user_query: str,
    role: str = "general",
    *,
    tier: str = "auto",
    phase: str = "",
    use_cache: bool = False,
) -> str:
    """
    Local-first, configurable provider router protected by AgentPrahari.
    Supports fast/strong model tiering, short-lived caching, and usage/quota logging.
    """
    # 1. AgentPrahari Pre-execution Guardrail check (for direct user queries, bypass for internal system agents)
    if role not in ["writer", "verifier", "editor", "researcher", "repurposer"]:
        try:
            from agentprahari import AgentPrahari
            prahari = AgentPrahari.custom(
                enable_pii=True,
                enable_prompt_injection=True,
                enable_output_secrets=True
            )
            guard_res = prahari.validate_input(user_query)
            if not guard_res.is_valid:
                logger.warning(f"AgentPrahari Guardrail Blocked Prompt: {guard_res.rejection_reason}")
                return f"🛡️ [AgentPrahari Security Notice]: Input was blocked by safety guardrails. Reason: {guard_res.rejection_reason or 'Policy violation'}"
            
            if guard_res.sanitized_content:
                user_query = guard_res.sanitized_content
        except Exception as ge:
            logger.warning(f"AgentPrahari guard check notice: {ge}")

    cache_key = ""
    if use_cache:
        cache_key = hashlib.sha256(f"{role}|{tier}|{system_prompt}|{user_query}".encode("utf-8", errors="replace")).hexdigest()
        cached = _LLM_CACHE.get(cache_key)
        if cached and (time.monotonic() - cached[0]) < _LLM_CACHE_TTL_SECONDS:
            return cached[1]

    from backend.services.creator_store import record_llm_usage

    groq_model = _select_model("groq", role, tier)
    gemini_model = _select_model("gemini", role, tier)
    provider_calls = {
        "ollama": ("ollama", "Ollama (local)", settings.OLLAMA_MODEL, lambda: (_call_ollama(system_prompt, user_query), {})),
        "groq": ("groq", "Groq", groq_model, lambda: _call_groq_direct(system_prompt, user_query, model_override=groq_model)),
        "gemini": ("gemini", "Google Gemini", gemini_model, lambda: (_call_gemini_direct(system_prompt, user_query, model_override=gemini_model), {})),
    }
    if settings.KILN_ALLOW_PAID_PROVIDERS:
        provider_calls["openrouter"] = ("openrouter", "OpenRouter (opt-in)", "meta-llama/llama-3.3-70b-instruct",
                                        lambda: (_call_openrouter_direct(system_prompt, user_query), {}))
    order_name = {
        "researcher": "KILN_LLM_ORDER_RESEARCHER",
        "verifier": "KILN_LLM_ORDER_VERIFIER",
        "writer": "KILN_LLM_ORDER_WRITER",
        "editor": "KILN_LLM_ORDER_EDITOR",
        "repurposer": "KILN_LLM_ORDER_REPURPOSER",
    }.get(role, "KILN_LLM_ORDER_GENERAL")
    order_value = settings.KILN_LLM_ORDER.strip() or getattr(settings, order_name, "ollama")
    order = [part.strip().lower() for part in order_value.split(",") if part.strip()]
    providers = [provider_calls[name] for name in order if name in provider_calls]

    content = None
    for prov_key, provider_name, model_name, invoke_fn in providers:
        started = time.monotonic()
        try:
            logger.info(f"Routing completion request for role [{role}/{tier}] to {provider_name} ({model_name})...")
            configured = {
                "ollama": True,
                "groq": bool(settings.groq_keys),
                "gemini": bool(settings.GEMINI_API_KEY),
                "openrouter": bool(settings.OPENROUTER_API_KEY),
            }[prov_key]
            if not configured:
                continue
            result = invoke_fn()
            text, meta = result if isinstance(result, tuple) else (result, {})
            dur_ms = int((time.monotonic() - started) * 1000)
            if text and len(text.strip()) > 0:
                record_llm_usage(
                    prov_key,
                    model=str(meta.get("model") or model_name),
                    role=role,
                    phase=phase or role,
                    duration_ms=dur_ms,
                    ok=True,
                    remaining_requests=str(meta.get("remaining_requests", "")),
                    remaining_tokens=str(meta.get("remaining_tokens", "")),
                )
                content = text
                break
        except Exception as err:
            dur_ms = int((time.monotonic() - started) * 1000)
            record_llm_usage(prov_key, model=model_name, role=role, phase=phase or role, duration_ms=dur_ms, ok=False, error=str(err))
            logger.warning(f"Provider {provider_name} failed: {err}. Attempting next provider in pool...")

    if not content:
        raise RuntimeError("No configured provider completed the request. Check provider network access and free-tier limits, and confirm Ollama is running with the configured model. See backend/logs/app.log for provider-specific errors.")

    # 2. AgentPrahari Post-execution check for leaked secrets or toxic claims
    try:
        from agentprahari import AgentPrahari
        prahari = AgentPrahari.custom(enable_output_secrets=True)
        out_res = prahari.validate_output(content, prompt=user_query)
        final_text = out_res.sanitized_content or content
    except Exception:
        final_text = content

    if use_cache and cache_key:
        if len(_LLM_CACHE) >= _LLM_CACHE_MAX_ENTRIES:
            oldest = min(_LLM_CACHE, key=lambda k: _LLM_CACHE[k][0])
            _LLM_CACHE.pop(oldest, None)
        _LLM_CACHE[cache_key] = (time.monotonic(), final_text)
    return final_text
