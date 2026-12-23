"""Async Supabase PostgREST client using SUPABASE_SERVICE_ROLE_KEY (backend-only)."""

from __future__ import annotations

import logging
from typing import Any

import httpx
from fastapi import HTTPException, status

from app.core.config import Settings

logger = logging.getLogger("uvicorn.error")


class SupabaseStore:
    """Thin async wrapper around Supabase PostgREST for summary & progress persistence."""

    def __init__(self, settings: Settings, timeout_seconds: float = 15.0) -> None:
        self._base_url = settings.supabase_url.rstrip("/")
        self._service_role_key = settings.supabase_service_role_key.strip()
        self._timeout = timeout_seconds

    def _headers(self, prefer: str | None = None) -> dict[str, str]:
        if not self._base_url or not self._service_role_key:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="SUPABASE_URL or SUPABASE_SERVICE_ROLE_KEY is not configured on the server.",
            )
        headers = {
            "apikey": self._service_role_key,
            "Content-Type": "application/json",
        }
        # New opaque sb_secret_ keys bypass RLS via apikey alone and fail as Bearer JWTs.
        if not self._service_role_key.startswith("sb_secret_"):
            headers["Authorization"] = f"Bearer {self._service_role_key}"
        if prefer:
            headers["Prefer"] = prefer
        return headers

    def _log_error(self, action: str, resp: httpx.Response) -> None:
        logger.error(
            "Supabase %s failed (status=%s): %s",
            action,
            resp.status_code,
            resp.text,
        )

    async def save_completed_session(
        self,
        *,
        user_id: str,
        access_token: str | None = None,
        mode: str,
        total_questions: int,
        correct_count: int,
        incorrect_count: int,
        accuracy: float,
        selected_topics: list[dict[str, Any]],
        topic_stats: list[dict[str, Any]],
        completed_at_iso: str,
    ) -> str:
        """Insert completed session summary and per-topic stats (never question text)."""
        del access_token  # Server-side queries use SUPABASE_SERVICE_ROLE_KEY.
        session_payload = {
            "user_id": user_id,
            "mode": mode,
            "total_questions": total_questions,
            "correct_count": correct_count,
            "incorrect_count": incorrect_count,
            "accuracy": round(accuracy, 2),
            "selected_topics": selected_topics,
            "completed_at": completed_at_iso,
        }

        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(
                f"{self._base_url}/rest/v1/practice_sessions",
                headers=self._headers(prefer="return=representation"),
                json=session_payload,
            )
            if resp.status_code not in (200, 201):
                self._log_error("POST /rest/v1/practice_sessions", resp)
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail=f"Failed to save practice session to Supabase ({resp.status_code}).",
                )
            rows = resp.json()
            if not isinstance(rows, list) or not rows or "id" not in rows[0]:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Supabase did not return an ID for the saved practice session.",
                )
            saved_session_id = str(rows[0]["id"])

            if topic_stats:
                stats_payload = [
                    {
                        "session_id": saved_session_id,
                        "user_id": user_id,
                        "subject": stat["subject"],
                        "topic": stat["topic"],
                        "questions_attempted": stat["questions_attempted"],
                        "correct_count": stat["correct_count"],
                        "accuracy": round(float(stat["accuracy"]), 2),
                    }
                    for stat in topic_stats
                ]
                stats_resp = await client.post(
                    f"{self._base_url}/rest/v1/session_topic_stats",
                    headers=self._headers(prefer="return=minimal"),
                    json=stats_payload,
                )
                if stats_resp.status_code not in (200, 201, 204):
                    self._log_error("POST /rest/v1/session_topic_stats", stats_resp)
                    raise HTTPException(
                        status_code=status.HTTP_502_BAD_GATEWAY,
                        detail=(
                            "Saved practice session, but failed to save topic stats "
                            f"({stats_resp.status_code})."
                        ),
                    )

        return saved_session_id

    async def fetch_user_sessions(
        self,
        *,
        user_id: str,
        access_token: str | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        """Fetch completed sessions for a user ordered newest-first."""
        del access_token  # Server-side queries use SUPABASE_SERVICE_ROLE_KEY.
        params: dict[str, str] = {
            "select": (
                "id,mode,total_questions,correct_count,incorrect_count,"
                "accuracy,selected_topics,completed_at"
            ),
            "user_id": f"eq.{user_id}",
            "order": "completed_at.desc",
        }
        if limit is not None:
            params["limit"] = str(limit)
            params["offset"] = str(offset)

        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.get(
                f"{self._base_url}/rest/v1/practice_sessions",
                headers=self._headers(prefer="count=exact"),
                params=params,
            )
            if resp.status_code != 200:
                self._log_error("GET /rest/v1/practice_sessions", resp)
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail=f"Failed to load practice sessions from Supabase ({resp.status_code}).",
                )
            rows = resp.json()
            if not isinstance(rows, list):
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Unexpected response format from Supabase.",
                )

            total = len(rows)
            content_range = resp.headers.get("content-range", "")
            if "/" in content_range:
                raw_total = content_range.rsplit("/", 1)[1].strip()
                if raw_total.isdigit():
                    total = int(raw_total)
            return rows, total

    async def create_active_session(
        self,
        *,
        session_id: str,
        user_id: str,
        payload: dict[str, Any],
        created_at_iso: str,
        expires_at_iso: str,
    ) -> None:
        """Persist a transient active session in Supabase for stateless serverless requests."""
        row = {
            "id": session_id,
            "user_id": user_id,
            "payload": payload,
            "created_at": created_at_iso,
            "expires_at": expires_at_iso,
        }
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(
                f"{self._base_url}/rest/v1/active_sessions",
                headers=self._headers(prefer="return=minimal"),
                json=row,
            )
            if resp.status_code not in (200, 201, 204):
                self._log_error("POST /rest/v1/active_sessions", resp)
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail=f"Failed to create active session in Supabase ({resp.status_code}).",
                )

    async def get_active_session(self, session_id: str) -> dict[str, Any] | None:
        """Fetch an active session row by ID, or None if not found."""
        params = {
            "select": "id,user_id,payload,created_at,expires_at",
            "id": f"eq.{session_id}",
            "limit": "1",
        }
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.get(
                f"{self._base_url}/rest/v1/active_sessions",
                headers=self._headers(),
                params=params,
            )
            if resp.status_code != 200:
                self._log_error("GET /rest/v1/active_sessions", resp)
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail=f"Failed to load active session from Supabase ({resp.status_code}).",
                )
            rows = resp.json()
            if not isinstance(rows, list) or not rows:
                return None
            return rows[0]

    async def update_active_session_payload(
        self,
        *,
        session_id: str,
        user_id: str,
        payload: dict[str, Any],
    ) -> None:
        """Update an active session's JSONB payload (e.g., recorded answers)."""
        params = {
            "id": f"eq.{session_id}",
            "user_id": f"eq.{user_id}",
        }
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.patch(
                f"{self._base_url}/rest/v1/active_sessions",
                headers=self._headers(prefer="return=minimal"),
                params=params,
                json={"payload": payload},
            )
            if resp.status_code not in (200, 204):
                self._log_error("PATCH /rest/v1/active_sessions", resp)
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail=f"Failed to update active session in Supabase ({resp.status_code}).",
                )

    async def delete_active_session(self, *, session_id: str, user_id: str) -> None:
        """Delete an active session row owned by user_id."""
        params = {
            "id": f"eq.{session_id}",
            "user_id": f"eq.{user_id}",
        }
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.delete(
                f"{self._base_url}/rest/v1/active_sessions",
                headers=self._headers(prefer="return=minimal"),
                params=params,
            )
            if resp.status_code not in (200, 204):
                self._log_error("DELETE /rest/v1/active_sessions", resp)
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail=f"Failed to delete active session in Supabase ({resp.status_code}).",
                )

    async def cleanup_expired_active_sessions(self, *, now_iso: str) -> None:
        """Best-effort cleanup of expired transient sessions."""
        params = {"expires_at": f"lte.{now_iso}"}
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.delete(
                    f"{self._base_url}/rest/v1/active_sessions",
                    headers=self._headers(prefer="return=minimal"),
                    params=params,
                )
                if resp.status_code not in (200, 204):
                    self._log_error("DELETE expired /rest/v1/active_sessions", resp)
        except Exception as exc:
            logger.warning("Best-effort expired session cleanup failed: %s", exc)
