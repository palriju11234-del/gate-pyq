"""Provider-independent LLM interface for MCQ generation."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class LLMProviderError(RuntimeError):
    """Raised when an LLM provider call fails or returns unusable output."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.retryable = retryable


class LLMProvider(ABC):
    """Abstract interface decoupling generation logic from any specific LLM vendor."""

    @abstractmethod
    async def generate_mcqs(
        self,
        *,
        subject: str,
        topic: str,
        count: int,
        references: list[dict[str, Any]],
        avoid_stems: list[str],
    ) -> str:
        """Generate a raw JSON string conforming to GeneratedMCQBatch.

        Implementations must NOT perform automatic retries.
        """
