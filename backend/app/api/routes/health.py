"""Public health-check route."""

from __future__ import annotations

from fastapi import APIRouter, Request

router = APIRouter(tags=["health"])


@router.get("/health")
async def health_check(request: Request) -> dict[str, object]:
    """Public endpoint confirming the API is up and whether RAG assets are loaded."""
    rag_loaded = getattr(request.app.state, "retriever", None) is not None
    catalog_loaded = getattr(request.app.state, "catalog", None) is not None
    return {
        "status": "ok",
        "catalog_loaded": catalog_loaded,
        "rag_loaded": rag_loaded,
    }
