"""Groq OpenAI-compatible implementation of the LLMProvider interface."""

from __future__ import annotations

from typing import Any

import httpx

from app.providers.base import LLMProvider, LLMProviderError
from app.providers.gemini import build_generation_prompt
from app.schemas.models import GeneratedMCQBatch

GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"
DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"
DEFAULT_MAX_COMPLETION_TOKENS = 16384
DEFAULT_TIMEOUT_SECONDS = 120.0
TRANSIENT_HTTP_STATUSES = frozenset({429, 500, 502, 503, 504})

_SYSTEM_PROMPT = (
    "You are an expert GATE CSE paper setter. Return ONLY a valid JSON object matching "
    "this exact schema with NO extra prose or markdown fences:\n"
    "{\n"
    '  "questions": [\n'
    "    {\n"
    '      "topic": "<exact topic string>",\n'
    '      "question": "<self-contained MCQ stem>",\n'
    '      "options": {"A": "...", "B": "...", "C": "...", "D": "..."},\n'
    '      "explanation": "<concise step-by-step derivation BEFORE correct_option>",\n'
    '      "correct_option": "A" | "B" | "C" | "D"\n'
    "    }\n"
    "  ]\n"
    "}\n"
    'Always emit "explanation" BEFORE "correct_option" for every question.'
)


class GroqProvider(LLMProvider):
    """Groq LLM provider matching GeminiProvider's interface and output schema."""

    def __init__(
        self,
        api_key: str,
        model_name: str = DEFAULT_GROQ_MODEL,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
        max_completion_tokens: int = DEFAULT_MAX_COMPLETION_TOKENS,
    ) -> None:
        cleaned_key = api_key.strip()
        if not cleaned_key:
            raise LLMProviderError("GROQ_API_KEY is not configured on the server.")
        self._api_key = cleaned_key
        self._model_name = model_name
        self._timeout_seconds = timeout_seconds
        self._max_completion_tokens = max_completion_tokens

    async def generate_mcqs(
        self,
        *,
        subject: str,
        topic: str,
        count: int,
        references: list[dict[str, Any]],
        avoid_stems: list[str],
    ) -> str:
        prompt = build_generation_prompt(
            subject=subject,
            topic=topic,
            count=count,
            references=references,
            avoid_stems=avoid_stems,
        )
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        payload: dict[str, Any] = {
            "model": self._model_name,
            "messages": [
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "gate_questions",
                    "strict": False,
                    "schema": GeneratedMCQBatch.model_json_schema(),
                },
            },
            "max_completion_tokens": self._max_completion_tokens,
            "temperature": 0.7,
        }
        # Reduce reasoning-token overhead for GPT-OSS reasoning models on Groq.
        if "gpt-oss" in self._model_name.lower():
            payload["reasoning_effort"] = "low"

        try:
            async with httpx.AsyncClient(timeout=self._timeout_seconds) as client:
                response = await client.post(GROQ_API_URL, headers=headers, json=payload)
        except httpx.HTTPError as exc:
            raise LLMProviderError(
                f"Groq network/timeout error: {exc}",
                retryable=True,
            ) from exc

        if response.status_code != 200:
            raise LLMProviderError(
                f"Groq generation failed (HTTP {response.status_code}): {response.text}",
                status_code=response.status_code,
                retryable=response.status_code in TRANSIENT_HTTP_STATUSES,
            )

        data = response.json()
        choices = data.get("choices") or []
        if not choices:
            raise LLMProviderError("Groq returned empty choices.")

        choice = choices[0]
        if choice.get("finish_reason") == "length":
            raise LLMProviderError(
                f"Groq response truncated (finish_reason=length, usage={data.get('usage')}).",
                retryable=False,
            )

        content = (choice.get("message") or {}).get("content")
        if not isinstance(content, str) or not content.strip():
            raise LLMProviderError("Groq returned an empty response.")
        return content
