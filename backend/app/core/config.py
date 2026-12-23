"""Application configuration loaded from environment variables and root .env."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """Backend configuration settings (all secrets remain server-side)."""

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "GATE PYQ RAG Practice API"
    api_prefix: str = "/api"

    # CORS (Vite dev server by default)
    cors_origins: str = "http://localhost:5173"

    # Supabase auth & PostgREST (backend-only secrets)
    supabase_url: str = ""
    supabase_anon_key: str = ""
    supabase_jwt_secret: str = ""
    supabase_service_role_key: str = ""

    # LLM providers (Google Gemini primary/secondary + Groq fallback)
    gemini_api_key: str = ""
    gemini_api_key_2: str | None = None
    gemini_model: str = "gemini-3.5-flash"
    groq_api_key: str | None = None
    groq_model: str = "openai/gpt-oss-120b"

    # Data & RAG index paths
    catalog_path: Path = PROJECT_ROOT / "data" / "processed" / "catalog.json"
    corpus_path: Path = PROJECT_ROOT / "data" / "processed" / "pyq_corpus.json"
    chapter_embeddings_path: Path = PROJECT_ROOT / "data" / "processed" / "chapter_embeddings.json"
    vectors_path: Path = PROJECT_ROOT / "data" / "processed" / "pyq_vectors.npz"
    vector_index_path: Path = PROJECT_ROOT / "data" / "processed" / "pyq_vector_index.json"

    # MVP guardrails
    max_questions_per_set: int = 25
    min_eligible_references: int = 2
    semantic_top_k: int = 8
    bm25_top_k: int = 8
    max_references_per_topic: int = 5
    session_ttl_seconds: int = 2 * 60 * 60  # 2 hours
    recent_stems_limit: int = 25

    @property
    def cors_origin_list(self) -> list[str]:
        """Parse comma-separated CORS origins into a clean list."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
