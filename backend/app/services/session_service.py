"""Transient in-memory session store with TTL cleanup and per-user fresh-set buffer."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import HTTPException, status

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
    """Transient active session held strictly in memory."""

    session_id: str
    user_id: str
    mode: SessionMode
    questions: list[StoredQuestion]
    selected_topics: list[dict[str, object]]
    user_answers: dict[int, OptionKey] = field(default_factory=dict)
    created_at: datetime = field(default_factory=_utcnow)


class SessionStore:
    """In-memory store for active practice/test sessions and per-user recent stems."""

    def __init__(
        self,
        *,
        ttl_seconds: int = 2 * 60 * 60,
        recent_stems_limit: int = 25,
    ) -> None:
        self._ttl_seconds = ttl_seconds
        self._recent_stems_limit = recent_stems_limit
        self._sessions: dict[str, ActiveSession] = {}
        self._recent_stems: dict[str, deque[str]] = {}

    def cleanup_expired(self) -> int:
        """Delete sessions older than ttl_seconds and return removed count."""
        now = _utcnow()
        expired = [
            sid
            for sid, session in self._sessions.items()
            if (now - session.created_at).total_seconds() >= self._ttl_seconds
        ]
        for sid in expired:
            del self._sessions[sid]
        return len(expired)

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

    def create_session(
        self,
        *,
        user_id: str,
        mode: SessionMode,
        questions: list[StoredQuestion],
        selected_topics: list[dict[str, object]],
    ) -> ActiveSession:
        self.cleanup_expired()
        session = ActiveSession(
            session_id=str(uuid4()),
            user_id=user_id,
            mode=mode,
            questions=questions,
            selected_topics=selected_topics,
        )
        self._sessions[session.session_id] = session
        self.record_stems(user_id, questions)
        return session

    def get_owned_session(self, session_id: str, user_id: str) -> ActiveSession:
        self.cleanup_expired()
        session = self._sessions.get(session_id)
        if session is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Session not found or expired.",
            )
        if session.user_id != user_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have access to this session.",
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

    def record_answer(
        self,
        *,
        session_id: str,
        user_id: str,
        question_index: int,
        selected_option: OptionKey,
    ) -> tuple[ActiveSession, StoredQuestion]:
        session = self.get_owned_session(session_id, user_id)
        if question_index < 0 or question_index >= len(session.questions):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"question_index must be between 0 and {len(session.questions) - 1}.",
            )
        session.user_answers[question_index] = selected_option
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

    def delete_session(self, session_id: str, user_id: str) -> None:
        self.get_owned_session(session_id, user_id)
        del self._sessions[session_id]
