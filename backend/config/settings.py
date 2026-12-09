import os
from pathlib import Path
from dotenv import load_dotenv

# Load root .env variables with override=True to ensure workspace keys take precedence (Updated Qdrant Cloud Cluster)
load_dotenv(override=True)

# Build paths inside the project
BASE_DIR = Path(__file__).resolve().parent.parent

class Settings:
    ENVIRONMENT: str = os.getenv("ENVIRONMENT", "development")
    KILN_AUTO_RELOAD: bool = os.getenv("KILN_AUTO_RELOAD", "false").strip().lower() in {"1", "true", "yes"}
    INDEX_JOB_STALE_SECONDS: int = max(300, int(os.getenv("INDEX_JOB_STALE_SECONDS", "1800")))
    
    # CORS Origin
    FRONTEND_URL: str = os.getenv("FRONTEND_URL", os.getenv("FRONTEND_URLapp", "http://localhost:5173")).rstrip("/")
    
    # Vector Database
    QDRANT_URL: str = os.getenv("QDRANT_URL", "")
    QDRANT_API_KEY: str = os.getenv("QDRANT_API_KEY", "")
    
    # LLMs Configuration
    GROQ_API_KEY: str = os.getenv("GROQ_API_KEY", "")
    GROQ_API_KEY_2: str = os.getenv("GROQ_API_KEY_2", "")
    OPENROUTER_API_KEY: str = os.getenv("OPENROUTER_API_KEY", "")
    GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")

    # Kiln creator features use a local model first to keep the default cost at $0.
    OLLAMA_BASE_URL: str = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
    OLLAMA_MODEL: str = os.getenv("OLLAMA_MODEL", "qwen3.5:4b")
    KILN_LLM_ORDER: str = os.getenv("KILN_LLM_ORDER", "")
    KILN_LLM_ORDER_RESEARCHER: str = os.getenv("KILN_LLM_ORDER_RESEARCHER", "gemini,groq,ollama")
    KILN_LLM_ORDER_VERIFIER: str = os.getenv("KILN_LLM_ORDER_VERIFIER", "groq,gemini,ollama")
    KILN_LLM_ORDER_WRITER: str = os.getenv("KILN_LLM_ORDER_WRITER", "gemini,groq,ollama")
    KILN_LLM_ORDER_EDITOR: str = os.getenv("KILN_LLM_ORDER_EDITOR", "groq,gemini,ollama")
    KILN_LLM_ORDER_REPURPOSER: str = os.getenv("KILN_LLM_ORDER_REPURPOSER", "groq,gemini,ollama")
    KILN_LLM_ORDER_GENERAL: str = os.getenv("KILN_LLM_ORDER_GENERAL", "ollama,gemini,groq")
    KILN_ALLOW_PAID_PROVIDERS: bool = os.getenv("KILN_ALLOW_PAID_PROVIDERS", "false").lower() in {"1", "true", "yes"}
    GROQ_MODEL: str = os.getenv("GROQ_MODEL", "qwen/qwen3.8-27b")
    GROQ_FAST_MODEL: str = os.getenv("GROQ_FAST_MODEL", "openai/gpt-oss-20b")
    GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    GEMINI_FAST_MODEL: str = os.getenv("GEMINI_FAST_MODEL", "gemini-2.5-flash")
    CREATOR_DB_PATH: str = os.getenv("CREATOR_DB_PATH", str(BASE_DIR / "data" / "kiln_creator.db"))
    SQLITE_BACKUP_RETENTION: int = max(1, int(os.getenv("SQLITE_BACKUP_RETENTION", "7")))
    WHISPER_SIZE: str = os.getenv("WHISPER_SIZE", "small")
    TRANSCRIBE_ORDER: str = os.getenv("TRANSCRIBE_ORDER", "groq,local")
    TRANSCRIBE_MODEL: str = os.getenv("TRANSCRIBE_MODEL", "whisper-large-v3")
    TRANSCRIBE_LOCAL_MODEL: str = os.getenv("TRANSCRIBE_LOCAL_MODEL", os.getenv("WHISPER_SIZE", "small"))
    TRANSCRIBE_DEVICE: str = os.getenv("TRANSCRIBE_DEVICE", "cuda").strip().lower()
    TRANSCRIBE_COMPUTE_TYPE: str = os.getenv("TRANSCRIBE_COMPUTE_TYPE", "").strip()
    TRANSCRIBE_MIN_WORDS: int = int(os.getenv("TRANSCRIBE_MIN_WORDS", "20"))
    TRANSCRIBE_MIN_AVG_LOGPROB: float = float(os.getenv("TRANSCRIBE_MIN_AVG_LOGPROB", "-1.0"))
    # Only the public Instagram URL is sent when the opt-in fallback is used.
    KILN_REEL_FALLBACK_ENABLED: bool = os.getenv("KILN_REEL_FALLBACK_ENABLED", "true").lower() in {"1", "true", "yes"}
    IG_USER_ID: str = os.getenv("IG_USER_ID", "")
    IG_TOKEN: str = os.getenv("IG_TOKEN", os.getenv("IG_ACCESS_TOKEN", ""))
    GRAPH_VERSION: str = os.getenv("GRAPH_VERSION", "v26.0")
    IG_API_BASE_URL: str = os.getenv("IG_API_BASE_URL", "https://graph.facebook.com").rstrip("/")
    PUBLIC_BASE_URL: str = os.getenv("PUBLIC_BASE_URL", "")
    IG_REEL_MIN_SECONDS: float = float(os.getenv("IG_REEL_MIN_SECONDS", "3"))
    IG_REEL_MAX_SECONDS: float = float(os.getenv("IG_REEL_MAX_SECONDS", "900"))
    IG_REEL_MIN_RATIO: float = float(os.getenv("IG_REEL_MIN_RATIO", "0.01"))
    IG_REEL_MAX_RATIO: float = float(os.getenv("IG_REEL_MAX_RATIO", "10"))
    IG_REEL_MAX_DIMENSION: int = int(os.getenv("IG_REEL_MAX_DIMENSION", "1920"))
    IG_REEL_MAX_SIZE_MB: int = int(os.getenv("IG_REEL_MAX_SIZE_MB", "1024"))
    IG_REEL_MIN_FPS: float = float(os.getenv("IG_REEL_MIN_FPS", "23"))
    IG_REEL_MAX_FPS: float = float(os.getenv("IG_REEL_MAX_FPS", "60"))
    TELEGRAM_BOT_TOKEN: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
    TELEGRAM_CHAT_ID: str = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    TELEGRAM_USER_ID: str = os.getenv("TELEGRAM_USER_ID", "").strip()
    # Optional, user-owned no-cost data source credentials. APIs can have provider quotas.
    YOUTUBE_API_KEY: str = os.getenv("YOUTUBE_API_KEY", "").strip()
    YOUTUBE_REGION: str = os.getenv("YOUTUBE_REGION", "IN").strip().upper()
    TRENDS_GEO: str = os.getenv("TRENDS_GEO", "IN").strip().upper()
    NEWS_API_KEY: str = os.getenv("NEWS_API_KEY", "").strip()
    REDDIT_CLIENT_ID: str = os.getenv("REDDIT_CLIENT_ID", "").strip()
    REDDIT_CLIENT_SECRET: str = os.getenv("REDDIT_CLIENT_SECRET", "").strip()
    REDDIT_USER_AGENT: str = os.getenv("REDDIT_USER_AGENT", "KilnStudio/1.0").strip()
    VOICEFINDER_API_KEY: str = os.getenv("VOICEFINDER_API_KEY", "").strip()
    VOICEFINDER_BASE_URL: str = os.getenv("VOICEFINDER_BASE_URL", "https://api.voicefinder.io").rstrip("/")
    VOICEFINDER_DEFAULT_VOICE_ID: str = os.getenv("VOICEFINDER_DEFAULT_VOICE_ID", "0e081502-1f00-480b-8ef4-54d3cd728add").strip()
    TTS_PROVIDER: str = os.getenv("TTS_PROVIDER", "auto").strip().lower()
    KOKORO_MODEL_PATH: str = os.getenv("KOKORO_MODEL_PATH", "").strip()
    KOKORO_VOICES_PATH: str = os.getenv("KOKORO_VOICES_PATH", "").strip()

    @property
    def groq_keys(self) -> list[str]:
        keys = []
        if self.GROQ_API_KEY:
            keys.append(self.GROQ_API_KEY)
        if self.GROQ_API_KEY_2 and self.GROQ_API_KEY_2 not in keys:
            keys.append(self.GROQ_API_KEY_2)
        return keys
    
    # File Storage Settings
    STORAGE_PROVIDER: str = os.getenv("STORAGE_PROVIDER", os.getenv("STORAGE_BACKEND", "local"))
    MAX_FILE_SIZE_MB: int = int(os.getenv("MAX_FILE_SIZE_MB", "15"))
    
    # Supabase Configuration
    SUPABASE_URL: str = os.getenv("SUPABASE_URL", "")
    SUPABASE_KEY: str = os.getenv("SUPABASE_KEY", "")
    SUPABASE_SERVICE_KEY: str = os.getenv("SUPABASE_SERVICE_KEY", "")
    SUPABASE_BUCKET: str = os.getenv("SUPABASE_BUCKET", "docmind")

    # Cloud Publisher (Render + Supabase scheduled_posts queue)
    CLOUD_SCHEDULING: bool = os.getenv("CLOUD_SCHEDULING", "false").lower() in ("1", "true", "yes")
    CLOUD_BUCKET: str = os.getenv("CLOUD_BUCKET", "scheduled-media")
    
    # Directory paths
    DATA_DIR: Path = Path(os.getenv("DATA_DIR", str(BASE_DIR / "data")))
    LOGS_DIR: Path = BASE_DIR / "logs"
    CACHE_DIR: Path = DATA_DIR / "cache"
    
    # Document DB Tracking path
    DOCS_DB_PATH: Path = DATA_DIR / "documents.json"
    
    # Local Qdrant backup path
    QDRANT_LOCAL_PATH: Path = DATA_DIR / "qdrant_db"

    @classmethod
    def ensure_dirs_exist(cls):
        """Creates the necessary data, logging, and cache directories on startup."""
        cls.DATA_DIR.mkdir(parents=True, exist_ok=True)
        cls.LOGS_DIR.mkdir(parents=True, exist_ok=True)
        cls.CACHE_DIR.mkdir(parents=True, exist_ok=True)

# Instantiate settings singleton
settings = Settings()
settings.ensure_dirs_exist()
