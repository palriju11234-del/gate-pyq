"""Catalog and practice configuration preview routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.core.config import Settings, get_settings
from app.core.security import AuthenticatedUser, get_current_user
from app.schemas.models import PracticePreviewRequest, PracticePreviewResponse
from app.services.practice_service import (
    CatalogError,
    PracticeCatalog,
    build_practice_preview,
)

router = APIRouter(tags=["catalog"])


@router.get("/catalog")
async def get_catalog(
    request: Request,
    _user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, Any]:
    """Return catalog metadata (subjects, topics, and eligible reference counts only)."""
    catalog: PracticeCatalog = request.app.state.catalog
    return catalog.raw


@router.post("/practice/preview", response_model=PracticePreviewResponse)
async def preview_practice_set(
    body: PracticePreviewRequest,
    request: Request,
    _user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> PracticePreviewResponse:
    """Compute equal per-topic allocation and check reference sufficiency."""
    catalog: PracticeCatalog = request.app.state.catalog
    try:
        return build_practice_preview(
            catalog=catalog,
            topics=body.topics,
            quantity=body.quantity,
            min_eligible_references=settings.min_eligible_references,
            max_quantity=settings.max_questions_per_set,
        )
    except CatalogError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
