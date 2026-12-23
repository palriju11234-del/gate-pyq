"""Ordered multi-provider LLM failover router with per-provider 429 cooldown."""

from __future__ import annotations

import logging
import time
from typing import Any

import httpx

from app.core.config import Settings
from app.providers.base import LLMProvider, LLMProviderError
from app.providers.gemini import GeminiProvider
from app.providers.groq import GroqProvider

logger = logging.getLogger("uvicorn.error")

FAILOVER_STATUS_CODES = frozenset({429, 500, 502, 503, 504})
FAILOVER_TOKENS = (
    "429",
    "500",
    "502",
    "503",
    "504",
    "RESOURCE_EXHAUSTED",
    "UNAVAILABLE",
    "RATE_LIMIT",
    "RATE LIMIT",
    "TIMEOUT",
    "TIMED OUT",
    "CONNECTION RESET",
    "READERROR",
    "CONNECTERROR",
)
DEFAULT_RATE_LIMIT_COOLDOWN_SECONDS = 60.0


def _classify_failure(exc: Exception) -> tuple[bool, bool, str]:
    """Return (should_failover, is_rate_limit, short_reason)."""
    status_code = getattr(exc, "status_code", None)
    if isinstance(status_code, int):
        is_rl = status_code == 429
        if status_code in FAILOVER_STATUS_CODES:
            return True, is_rl, str(status_code)

    if getattr(exc, "retryable", False):
        msg_upper = str(exc).upper()
        is_rl = "429" in msg_upper or "RESOURCE_EXHAUSTED" in msg_upper
        return True, is_rl, "429" if is_rl else "transient"

    if isinstance(exc, httpx.HTTPError):
        return True, False, type(exc).__name__

    msg_upper = str(exc).upper()
    if any(token in msg_upper for token in FAILOVER_TOKENS):
        is_rl = "429" in msg_upper or "RESOURCE_EXHAUSTED" in msg_upper or "RATE LIMIT" in msg_upper
        reason = "429" if is_rl else next((t for t in FAILOVER_TOKENS if t in msg_upper), "transient")
        return True, is_rl, reason

    return False, False, type(exc).__name__


class FallbackLLMProvider(LLMProvider):
    """Calls configured LLM providers in order, failing over on rate-limit/transient errors."""

    def __init__(
        self,
        providers: list[tuple[str, LLMProvider]],
        *,
        cooldown_seconds: float = DEFAULT_RATE_LIMIT_COOLDOWN_SECONDS,
    ) -> None:
        if not providers:
            raise LLMProviderError("No LLM providers configured.")
        self._providers = providers
        self._cooldown_seconds = cooldown_seconds
        self._cooldown_until: dict[str, float] = {}

    @property
    def provider_names(self) -> list[str]:
        return [name for name, _provider in self._providers]

    def _is_on_cooldown(self, name: str) -> bool:
        until = self._cooldown_until.get(name, 0.0)
        return time.monotonic() < until

    def _mark_rate_limited(self, name: str) -> None:
        self._cooldown_until[name] = time.monotonic() + self._cooldown_seconds

    async def generate_mcqs(
        self,
        *,
        subject: str,
        topic: str,
        count: int,
        references: list[dict[str, Any]],
        avoid_stems: list[str],
    ) -> str:
        errors: list[str] = []

        # Attempt non-cooldown providers first in configured priority order.
        ordered = [
            (name, provider)
            for name, provider in self._providers
            if not self._is_on_cooldown(name)
        ]
        if not ordered:
            # All providers are currently on cooldown; report immediately.
            remaining = {
                name: max(0, int(self._cooldown_until.get(name, 0.0) - time.monotonic()))
                for name, _ in self._providers
            }
            raise LLMProviderError(
                f"All LLM providers are temporarily rate-limited (cooldown seconds: {remaining}).",
                status_code=429,
                retryable=True,
            )

        for idx, (name, provider) in enumerate(ordered):
            try:
                return await provider.generate_mcqs(
                    subject=subject,
                    topic=topic,
                    count=count,
                    references=references,
                    avoid_stems=avoid_stems,
                )
            except (LLMProviderError, httpx.HTTPError, RuntimeError) as exc:
                should_failover, is_rate_limit, reason = _classify_failure(exc)
                errors.append(f"{name}: {exc}")

                if not should_failover:
                    raise

                if is_rate_limit:
                    self._mark_rate_limited(name)

                if idx < len(ordered) - 1:
                    next_name = ordered[idx + 1][0]
                    cooldown_note = (
                        f" (cooldown {int(self._cooldown_seconds)}s)"
                        if is_rate_limit
                        else ""
                    )
                    logger.warning(
                        "[LLM Failover] %s failed (%s)%s, switching to %s...",
                        name,
                        reason,
                        cooldown_note,
                        next_name,
                    )
                    continue

        raise LLMProviderError(
            f"All configured LLM providers failed: {' | '.join(errors)}",
            status_code=502,
            retryable=True,
        )


def build_fallback_provider(settings: Settings) -> FallbackLLMProvider:
    """Build ordered provider chain: gemini_1 -> gemini_2 -> groq (skipping unset keys)."""
    providers: list[tuple[str, LLMProvider]] = []

    if settings.gemini_api_key and settings.gemini_api_key.strip():
        providers.append(
            (
                "gemini_1",
                GeminiProvider(
                    api_key=settings.gemini_api_key.strip(),
                    model_name=settings.gemini_model,
                ),
            )
        )
    if settings.gemini_api_key_2 and settings.gemini_api_key_2.strip():
        providers.append(
            (
                "gemini_2",
                GeminiProvider(
                    api_key=settings.gemini_api_key_2.strip(),
                    model_name=settings.gemini_model,
                ),
            )
        )
    if settings.groq_api_key and settings.groq_api_key.strip():
        providers.append(
            (
                "groq",
                GroqProvider(
                    api_key=settings.groq_api_key.strip(),
                    model_name=settings.groq_model,
                ),
            )
        )

    if not providers:
        raise LLMProviderError(
            "No LLM API keys configured (set GEMINI_API_KEY, GEMINI_API_KEY_2, or GROQ_API_KEY)."
        )
    return FallbackLLMProvider(providers)
