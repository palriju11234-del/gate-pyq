"""Pydantic v2 contracts for FastAPI routes, RAG generation, and session state."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

OptionKey = Literal["A", "B", "C", "D"]
SessionMode = Literal["practice", "test"]

MAX_CUSTOM_QUANTITY = 25


class TopicSelection(BaseModel):
    """A single subject/topic selection from the catalog."""

    subject: str = Field(..., min_length=1)
    topic: str = Field(..., min_length=1)

    @field_validator("subject", "topic")
    @classmethod
    def _strip_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Value must not be empty.")
        return cleaned


class _TopicQuantityRequest(BaseModel):
    topics: list[TopicSelection] = Field(..., min_length=1)
    quantity: int = Field(..., ge=1, le=MAX_CUSTOM_QUANTITY)

    @model_validator(mode="after")
    def _reject_duplicate_topics(self) -> _TopicQuantityRequest:
        seen: set[tuple[str, str]] = set()
        for item in self.topics:
            key = (item.subject.lower(), item.topic.lower())
            if key in seen:
                raise ValueError(f"Duplicate topic selected: {item.subject} / {item.topic}")
            seen.add(key)
        return self


class PracticePreviewRequest(_TopicQuantityRequest):
    """Request body for POST /api/practice/preview."""


class TopicAllocation(BaseModel):
    """Per-topic allocation and reference sufficiency status."""

    subject: str
    topic: str
    allocated_count: int = Field(..., ge=0)
    eligible_reference_count: int = Field(..., ge=0)
    sufficient: bool
    warning: str | None = None


class PracticePreviewResponse(BaseModel):
    """Response body for POST /api/practice/preview."""

    total_questions: int
    allocations: list[TopicAllocation]
    can_generate: bool
    insufficient_topics: list[str]
    difficulty_note: str = "Difficulty automatically matched to GATE PYQ references."


class GenerateSessionRequest(_TopicQuantityRequest):
    """Request body for POST /api/sessions/generate."""

    mode: SessionMode


class MCQOptions(BaseModel):
    """Four-option single-correct MCQ choices."""

    A: str = Field(..., min_length=1)
    B: str = Field(..., min_length=1)
    C: str = Field(..., min_length=1)
    D: str = Field(..., min_length=1)


class GeneratedMCQ(BaseModel):
    """LLM output schema for one generated MCQ.

    IMPORTANT: 'explanation' is intentionally placed BEFORE 'correct_option'
    so the model reasons through the derivation before committing to an answer.
    """

    topic: str = Field(..., min_length=1)
    question: str = Field(..., min_length=1)
    options: MCQOptions
    explanation: str = Field(..., min_length=1)
    correct_option: OptionKey


class GeneratedMCQBatch(BaseModel):
    """Top-level LLM output schema for a topic batch."""

    questions: list[GeneratedMCQ]


class StoredQuestion(BaseModel):
    """Server-side generated question (includes answer key and explanation)."""

    index: int
    subject: str
    topic: str
    question: str
    options: MCQOptions
    explanation: str
    correct_option: OptionKey


class PublicQuestion(BaseModel):
    """Client-safe question payload (never includes answer key or explanation)."""

    index: int
    subject: str
    topic: str
    question: str
    options: MCQOptions


class GenerateSessionResponse(BaseModel):
    """Response body for POST /api/sessions/generate."""

    session_id: str
    mode: SessionMode
    total_questions: int
    questions: list[PublicQuestion]


class ActiveSessionResponse(BaseModel):
    """Response body for GET /api/sessions/{id}."""

    session_id: str
    mode: SessionMode
    total_questions: int
    created_at: datetime
    user_answers: dict[int, OptionKey]
    questions: list[PublicQuestion]


class SubmitAnswerRequest(BaseModel):
    """Request body for POST /api/sessions/{id}/answer."""

    question_index: int = Field(..., ge=0)
    selected_option: OptionKey


class PracticeAnswerResponse(BaseModel):
    """Immediate feedback response in practice mode."""

    mode: Literal["practice"] = "practice"
    question_index: int
    selected_option: OptionKey
    is_correct: bool
    correct_option: OptionKey
    explanation: str


class TestAnswerResponse(BaseModel):
    """Blind acknowledgment response in test mode."""

    mode: Literal["test"] = "test"
    recorded: bool = True
    question_index: int
    selected_option: OptionKey


class ReviewedQuestion(BaseModel):
    """Completed-session per-question review item (transient, returned once on complete)."""

    index: int
    subject: str
    topic: str
    question: str
    options: MCQOptions
    selected_option: OptionKey | None
    correct_option: OptionKey
    is_correct: bool
    explanation: str


class TopicResultStat(BaseModel):
    """Per-topic score summary for a completed session."""

    subject: str
    topic: str
    questions_attempted: int
    correct_count: int
    accuracy: float


class CompleteSessionResponse(BaseModel):
    """Response body for POST /api/sessions/{id}/complete."""

    session_id: str
    saved_session_id: str | None = None
    mode: SessionMode
    total_questions: int
    correct_count: int
    incorrect_count: int
    unanswered_count: int
    accuracy: float
    completed_at: datetime
    topic_stats: list[TopicResultStat]
    questions: list[ReviewedQuestion]


class AbandonSessionResponse(BaseModel):
    """Response body for POST /api/sessions/{id}/abandon."""

    session_id: str
    abandoned: bool = True


class SessionSummaryItem(BaseModel):
    """Stored completed-session summary row from Supabase."""

    id: str
    mode: SessionMode
    total_questions: int
    correct_count: int
    incorrect_count: int
    accuracy: float
    selected_topics: list[dict[str, object]]
    completed_at: datetime


class ProgressSummaryResponse(BaseModel):
    """Response body for GET /api/progress/summary."""

    total_questions_practised: int
    completed_sessions: int
    total_correct: int
    total_incorrect: int
    overall_accuracy: float
    recent_sessions: list[SessionSummaryItem]


class ProgressHistoryResponse(BaseModel):
    """Response body for GET /api/progress/history."""

    items: list[SessionSummaryItem]
    limit: int
    offset: int
    total: int
