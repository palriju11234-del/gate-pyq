"""FastAPI application entrypoint with lightweight NumPy RAG lifespan loading."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import catalog, health, progress, sessions
from app.core.config import get_settings
from app.db.supabase import SupabaseStore
from app.providers.base import LLMProviderError
from app.providers.fallback import build_fallback_provider
from app.rag.retriever import HybridRetriever
from app.services.practice_service import PracticeCatalog
from app.services.session_service import SessionStore

logger = logging.getLogger("uvicorn.error")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Load catalog, precomputed embeddings, NumPy vector store, and clients once at startup."""
    settings = get_settings()

    app.state.catalog = PracticeCatalog.from_path(settings.catalog_path)
    app.state.supabase_store = SupabaseStore(settings)
    app.state.session_store = SessionStore(
        supabase_store=app.state.supabase_store,
        ttl_seconds=settings.session_ttl_seconds,
        recent_stems_limit=settings.recent_stems_limit,
    )

    try:
        app.state.retriever = HybridRetriever.from_paths(
            corpus_path=settings.corpus_path,
            vectors_path=settings.vectors_path,
            vector_index_path=settings.vector_index_path,
            chapter_embeddings_path=settings.chapter_embeddings_path,
            semantic_top_k=settings.semantic_top_k,
            bm25_top_k=settings.bm25_top_k,
            max_references=settings.max_references_per_topic,
            min_references=settings.min_eligible_references,
        )
    except Exception as exc:
        logger.warning("Failed to initialize HybridRetriever at startup: %s", exc)
        app.state.retriever = None

    try:
        fallback = build_fallback_provider(settings)
        app.state.llm_provider = fallback
        logger.info(
            "LLM provider chain initialized: %s", " -> ".join(fallback.provider_names)
        )
    except LLMProviderError as exc:
        logger.warning("LLM provider not initialized at startup: %s", exc)
        app.state.llm_provider = None

    yield


def create_app() -> FastAPI:
    """Construct and configure the FastAPI application."""
    settings = get_settings()
    app = FastAPI(title=settings.app_name, lifespan=lifespan)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    prefix = settings.api_prefix
    app.include_router(health.router, prefix=prefix)
    app.include_router(catalog.router, prefix=prefix)
    app.include_router(sessions.router, prefix=prefix)
    app.include_router(progress.router, prefix=prefix)
    return app


app = create_app()
