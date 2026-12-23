"""Progress summary and paginated session history routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request

from app.core.security import AuthenticatedUser, get_current_user
from app.db.supabase import SupabaseStore
from app.schemas.models import (
    ProgressHistoryResponse,
    ProgressSummaryResponse,
    SessionSummaryItem,
)

router = APIRouter(prefix="/progress", tags=["progress"])


def _to_summary_item(row: dict[str, object]) -> SessionSummaryItem:
    raw_topics = row.get("selected_topics")
    selected_topics = raw_topics if isinstance(raw_topics, list) else []
    return SessionSummaryItem(
        id=str(row["id"]),
        mode=row["mode"],  # type: ignore[arg-type]
        total_questions=int(row["total_questions"]),  # type: ignore[arg-type]
        correct_count=int(row["correct_count"]),  # type: ignore[arg-type]
        incorrect_count=int(row["incorrect_count"]),  # type: ignore[arg-type]
        accuracy=float(row["accuracy"]),  # type: ignore[arg-type]
        selected_topics=selected_topics,
        completed_at=row["completed_at"],  # type: ignore[arg-type]
    )


@router.get("/summary", response_model=ProgressSummaryResponse)
async def get_progress_summary(
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
) -> ProgressSummaryResponse:
    """Aggregate completed-session stats and return the 5 most recent sessions."""
    supabase_store: SupabaseStore = request.app.state.supabase_store
    rows, _total = await supabase_store.fetch_user_sessions(
        user_id=user.user_id,
        access_token=user.access_token,
        limit=None,
    )

    total_questions = sum(int(r.get("total_questions", 0)) for r in rows)
    total_correct = sum(int(r.get("correct_count", 0)) for r in rows)
    total_incorrect = sum(int(r.get("incorrect_count", 0)) for r in rows)
    accuracy = round((total_correct / total_questions) * 100.0, 2) if total_questions > 0 else 0.0
    recent = [_to_summary_item(r) for r in rows[:5]]

    return ProgressSummaryResponse(
        total_questions_practised=total_questions,
        completed_sessions=len(rows),
        total_correct=total_correct,
        total_incorrect=total_incorrect,
        overall_accuracy=accuracy,
        recent_sessions=recent,
    )


@router.get("/history", response_model=ProgressHistoryResponse)
async def get_progress_history(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: AuthenticatedUser = Depends(get_current_user),
) -> ProgressHistoryResponse:
    """Return paginated completed-session summaries ordered newest-first."""
    supabase_store: SupabaseStore = request.app.state.supabase_store
    rows, total = await supabase_store.fetch_user_sessions(
        user_id=user.user_id,
        access_token=user.access_token,
        limit=limit,
        offset=offset,
    )
    items = [_to_summary_item(r) for r in rows]
    return ProgressHistoryResponse(
        items=items,
        limit=limit,
        offset=offset,
        total=total,
    )
