"""Transient practice/test session routes."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.core.config import Settings, get_settings
from app.core.security import AuthenticatedUser, get_current_user
from app.db.supabase import SupabaseStore
from app.providers.base import LLMProvider, LLMProviderError
from app.rag.generator import generate_question_set
from app.rag.retriever import HybridRetriever, InsufficientReferencesError
from app.rag.validator import BatchValidationError
from app.schemas.models import (
    AbandonSessionResponse,
    ActiveSessionResponse,
    CompleteSessionResponse,
    GenerateSessionRequest,
    GenerateSessionResponse,
    PracticeAnswerResponse,
    SubmitAnswerRequest,
    TestAnswerResponse,
)
from app.services.practice_service import (
    CatalogError,
    PracticeCatalog,
    build_practice_preview,
)
from app.services.session_service import SessionStore

router = APIRouter(prefix="/sessions", tags=["sessions"])


@router.post("/generate", response_model=GenerateSessionResponse)
async def generate_session(
    body: GenerateSessionRequest,
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> GenerateSessionResponse:
    """Run hybrid RAG + parallel LLM generation + strict validation (no auto-retry)."""
    catalog: PracticeCatalog = request.app.state.catalog
    retriever: HybridRetriever | None = getattr(request.app.state, "retriever", None)
    provider: LLMProvider | None = getattr(request.app.state, "llm_provider", None)
    session_store: SessionStore = request.app.state.session_store

    if retriever is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="RAG retriever is not initialized on the server.",
        )
    if provider is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="LLM provider is not configured on the server.",
        )

    try:
        preview = build_practice_preview(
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

    if not preview.can_generate:
        joined = ", ".join(preview.insufficient_topics)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Insufficient eligible references for: {joined}.",
        )

    avoid_stems = session_store.get_avoid_stems(user.user_id)

    try:
        questions = await generate_question_set(
            allocations=preview.allocations,
            retriever=retriever,
            provider=provider,
            avoid_stems=avoid_stems,
        )
    except InsufficientReferencesError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except BatchValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Generated question batch failed validation: {exc}",
        ) from exc
    except LLMProviderError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc

    selected_topics_payload: list[dict[str, object]] = [
        {
            "subject": alloc.subject,
            "topic": alloc.topic,
            "allocated_count": alloc.allocated_count,
        }
        for alloc in preview.allocations
        if alloc.allocated_count > 0
    ]

    session = await session_store.create_session(
        user_id=user.user_id,
        mode=body.mode,
        questions=questions,
        selected_topics=selected_topics_payload,
    )

    return GenerateSessionResponse(
        session_id=session.session_id,
        mode=session.mode,
        total_questions=len(session.questions),
        questions=session_store.to_public_questions(session),
    )


@router.get("/{session_id}", response_model=ActiveSessionResponse)
async def get_session(
    session_id: str,
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
) -> ActiveSessionResponse:
    """Return active transient session state for its owner (no answers/explanations)."""
    session_store: SessionStore = request.app.state.session_store
    session = await session_store.get_owned_session(session_id, user.user_id)
    return session_store.to_active_response(session)


@router.post(
    "/{session_id}/answer",
    response_model=PracticeAnswerResponse | TestAnswerResponse,
)
async def submit_answer(
    session_id: str,
    body: SubmitAnswerRequest,
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
) -> PracticeAnswerResponse | TestAnswerResponse:
    """Record an answer. Only practice mode reveals correctness and explanation."""
    session_store: SessionStore = request.app.state.session_store
    session, question = await session_store.record_answer(
        session_id=session_id,
        user_id=user.user_id,
        question_index=body.question_index,
        selected_option=body.selected_option,
    )

    if session.mode == "practice":
        return PracticeAnswerResponse(
            question_index=question.index,
            selected_option=body.selected_option,
            is_correct=body.selected_option == question.correct_option,
            correct_option=question.correct_option,
            explanation=question.explanation,
        )

    return TestAnswerResponse(
        recorded=True,
        question_index=question.index,
        selected_option=body.selected_option,
    )


@router.post("/{session_id}/complete", response_model=CompleteSessionResponse)
async def complete_session(
    session_id: str,
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
) -> CompleteSessionResponse:
    """Score session, persist summary stats to Supabase, delete transient session."""
    session_store: SessionStore = request.app.state.session_store
    supabase_store: SupabaseStore = request.app.state.supabase_store

    session = await session_store.get_owned_session(session_id, user.user_id)
    (
        correct_count,
        incorrect_count,
        unanswered_count,
        accuracy,
        topic_stats,
        reviewed_questions,
    ) = session_store.score_session(session)

    completed_at = datetime.now(timezone.utc)
    saved_session_id = await supabase_store.save_completed_session(
        user_id=user.user_id,
        access_token=user.access_token,
        mode=session.mode,
        total_questions=len(session.questions),
        correct_count=correct_count,
        incorrect_count=incorrect_count,
        accuracy=accuracy,
        selected_topics=session.selected_topics,
        topic_stats=[stat.model_dump() for stat in topic_stats],
        completed_at_iso=completed_at.isoformat(),
    )

    # Delete transient session only after summary persistence succeeds.
    await session_store.delete_session(session_id, user.user_id)

    return CompleteSessionResponse(
        session_id=session_id,
        saved_session_id=saved_session_id,
        mode=session.mode,
        total_questions=len(session.questions),
        correct_count=correct_count,
        incorrect_count=incorrect_count,
        unanswered_count=unanswered_count,
        accuracy=accuracy,
        completed_at=completed_at,
        topic_stats=topic_stats,
        questions=reviewed_questions,
    )


@router.post("/{session_id}/abandon", response_model=AbandonSessionResponse)
async def abandon_session(
    session_id: str,
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
) -> AbandonSessionResponse:
    """Delete an active transient session without saving anything to Supabase."""
    session_store: SessionStore = request.app.state.session_store
    await session_store.delete_session(session_id, user.user_id)
    return AbandonSessionResponse(session_id=session_id, abandoned=True)
