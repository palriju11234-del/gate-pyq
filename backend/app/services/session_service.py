"""Serverless-safe active session store backed by Supabase public.active_sessions."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from fastapi import HTTPException, status

from app.db.supabase import SupabaseStore
from app.schemas.models import (
    ActiveSessionResponse,
    OptionKey,
    PublicQuestion,
    ReviewedQuestion,
    SessionMode,
    StoredQuestion,
    TopicResultStat,
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _parse_iso_dt(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, str):
        normalized = value.replace("Z", "+00:00")
        dt = datetime.fromisoformat(normalized)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    return _utcnow()


def _to_public_question(q: StoredQuestion) -> PublicQuestion:
    return PublicQuestion(
        index=q.index,
        subject=q.subject,
        topic=q.topic,
        question=q.question,
        options=q.options,
    )


@dataclass
class ActiveSession:
    """Transient active session hydrated from Supabase active_sessions."""

    session_id: str
    user_id: str
    mode: SessionMode
    questions: list[StoredQuestion]
    selected_topics: list[dict[str, object]]
    user_answers: dict[int, OptionKey] = field(default_factory=dict)
    created_at: datetime = field(default_factory=_utcnow)
    expires_at: datetime = field(default_factory=lambda: _utcnow() + timedelta(hours=2))

    def to_payload(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "questions": [q.model_dump() for q in self.questions],
            "selected_topics": self.selected_topics,
            "user_answers": {str(k): v for k, v in self.user_answers.items()},
        }

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> ActiveSession:
        raw_payload = row.get("payload")
        if not isinstance(raw_payload, dict):
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Corrupt active session payload in Supabase.",
            )
        questions = [
            StoredQuestion.model_validate(item)
            for item in raw_payload.get("questions", [])
        ]
        raw_answers = raw_payload.get("user_answers") or {}
        user_answers: dict[int, OptionKey] = {
            int(k): v for k, v in raw_answers.items() if v in ("A", "B", "C", "D")
        }
        selected_topics = raw_payload.get("selected_topics")
        return cls(
            session_id=str(row["id"]),
            user_id=str(row["user_id"]),
            mode=raw_payload["mode"],
            questions=questions,
            selected_topics=selected_topics if isinstance(selected_topics, list) else [],
            user_answers=user_answers,
            created_at=_parse_iso_dt(row.get("created_at")),
            expires_at=_parse_iso_dt(row.get("expires_at")),
        )


class SessionStore:
    """Stateless-safe session store persisting transient active sessions in Supabase."""

    def __init__(
        self,
        *,
        supabase_store: SupabaseStore,
        ttl_seconds: int = 2 * 60 * 60,
        recent_stems_limit: int = 25,
    ) -> None:
        self._supabase = supabase_store
        self._ttl_seconds = ttl_seconds
        self._recent_stems_limit = recent_stems_limit
        # Best-effort per-instance ring buffer for fresh-set avoidance hints.
        self._recent_stems: dict[str, deque[str]] = {}

    def get_avoid_stems(self, user_id: str) -> list[str]:
        """Return recent generated question stems for a user (transient ring buffer)."""
        buf = self._recent_stems.get(user_id)
        return list(buf) if buf else []

    def record_stems(self, user_id: str, questions: list[StoredQuestion]) -> None:
        """Push short question stems into the user's transient ring buffer."""
        buf = self._recent_stems.get(user_id)
        if buf is None:
            buf = deque(maxlen=self._recent_stems_limit)
            self._recent_stems[user_id] = buf
        for q in questions:
            stem = " ".join(q.question.split())[:140]
            if stem:
                buf.append(stem)

    async def create_session(
        self,
        *,
        user_id: str,
        mode: SessionMode,
        questions: list[StoredQuestion],
        selected_topics: list[dict[str, object]],
    ) -> ActiveSession:
        now = _utcnow()
        expires_at = now + timedelta(seconds=self._ttl_seconds)
        await self._supabase.cleanup_expired_active_sessions(now_iso=now.isoformat())

        session = ActiveSession(
            session_id=str(uuid4()),
            user_id=user_id,
            mode=mode,
            questions=questions,
            selected_topics=selected_topics,
            created_at=now,
            expires_at=expires_at,
        )
        await self._supabase.create_active_session(
            session_id=session.session_id,
            user_id=user_id,
            payload=session.to_payload(),
            created_at_iso=now.isoformat(),
            expires_at_iso=expires_at.isoformat(),
        )
        self.record_stems(user_id, questions)
        return session

    async def get_owned_session(self, session_id: str, user_id: str) -> ActiveSession:
        row = await self._supabase.get_active_session(session_id)
        if row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Session not found or expired.",
            )
        session = ActiveSession.from_row(row)
        if session.user_id != user_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have access to this session.",
            )
        if _utcnow() >= session.expires_at:
            await self._supabase.delete_active_session(
                session_id=session_id,
                user_id=user_id,
            )
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Session not found or expired.",
            )
        return session

    def to_public_questions(self, session: ActiveSession) -> list[PublicQuestion]:
        return [_to_public_question(q) for q in session.questions]

    def to_active_response(self, session: ActiveSession) -> ActiveSessionResponse:
        return ActiveSessionResponse(
            session_id=session.session_id,
            mode=session.mode,
            total_questions=len(session.questions),
            created_at=session.created_at,
            user_answers=dict(session.user_answers),
            questions=self.to_public_questions(session),
        )

    async def record_answer(
        self,
        *,
        session_id: str,
        user_id: str,
        question_index: int,
        selected_option: OptionKey,
    ) -> tuple[ActiveSession, StoredQuestion]:
        session = await self.get_owned_session(session_id, user_id)
        if question_index < 0 or question_index >= len(session.questions):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"question_index must be between 0 and {len(session.questions) - 1}.",
            )
        session.user_answers[question_index] = selected_option
        await self._supabase.update_active_session_payload(
            session_id=session_id,
            user_id=user_id,
            payload=session.to_payload(),
        )
        return session, session.questions[question_index]

    def score_session(
        self, session: ActiveSession
    ) -> tuple[int, int, int, float, list[TopicResultStat], list[ReviewedQuestion]]:
        """Score an active session without deleting it yet."""
        correct_count = 0
        incorrect_count = 0
        unanswered_count = 0
        topic_totals: dict[tuple[str, str], list[int]] = {}
        reviewed: list[ReviewedQuestion] = []

        for q in session.questions:
            selected = session.user_answers.get(q.index)
            is_correct = selected is not None and selected == q.correct_option
            if selected is None:
                unanswered_count += 1
            elif is_correct:
                correct_count += 1
            else:
                incorrect_count += 1

            t_key = (q.subject, q.topic)
            if t_key not in topic_totals:
                topic_totals[t_key] = [0, 0]  # [attempted, correct]
            if selected is not None:
                topic_totals[t_key][0] += 1
                if is_correct:
                    topic_totals[t_key][1] += 1

            reviewed.append(
                ReviewedQuestion(
                    index=q.index,
                    subject=q.subject,
                    topic=q.topic,
                    question=q.question,
                    options=q.options,
                    selected_option=selected,
                    correct_option=q.correct_option,
                    is_correct=is_correct,
                    explanation=q.explanation,
                )
            )

        total = len(session.questions)
        accuracy = round((correct_count / total) * 100.0, 2) if total > 0 else 0.0

        topic_stats: list[TopicResultStat] = []
        for (subject, topic), (attempted, correct) in topic_totals.items():
            t_acc = round((correct / attempted) * 100.0, 2) if attempted > 0 else 0.0
            topic_stats.append(
                TopicResultStat(
                    subject=subject,
                    topic=topic,
                    questions_attempted=attempted,
                    correct_count=correct,
                    accuracy=t_acc,
                )
            )

        return (
            correct_count,
            incorrect_count,
            unanswered_count,
            accuracy,
            topic_stats,
            reviewed,
        )

    async def delete_session(self, session_id: str, user_id: str) -> None:
        await self.get_owned_session(session_id, user_id)
        await self._supabase.delete_active_session(
            session_id=session_id,
            user_id=user_id,
        )
