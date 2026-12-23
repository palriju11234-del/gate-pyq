"""Google Gemini implementation of the LLMProvider interface."""

from __future__ import annotations

import asyncio
from typing import Any

from google import genai
from google.genai import types

from app.providers.base import LLMProvider, LLMProviderError
from app.schemas.models import GeneratedMCQBatch


def _format_reference_block(references: list[dict[str, Any]]) -> str:
    """Format backend-only PYQ references for style/difficulty grounding."""
    parts: list[str] = []
    for idx, ref in enumerate(references, start=1):
        q_text = str(ref.get("question_text", "")).strip()
        q_type = str(ref.get("question_type", "MCQ")).strip()
        marks = ref.get("marks")
        marks_label = f", {marks} mark(s)" if marks is not None else ""
        options = ref.get("options")
        opt_lines = ""
        if isinstance(options, dict) and options:
            opt_lines = "\n" + "\n".join(
                f"  ({key}) {val}" for key, val in options.items() if val is not None
            )
        explanation = str(ref.get("explanation", "")).strip()
        exp_line = f"\nKey reasoning pattern: {explanation}" if explanation else ""
        parts.append(
            f"[Reference {idx} — {q_type}{marks_label}]\n{q_text}{opt_lines}{exp_line}"
        )
    return "\n\n".join(parts)


def build_generation_prompt(
    *,
    subject: str,
    topic: str,
    count: int,
    references: list[dict[str, Any]],
    avoid_stems: list[str],
) -> str:
    """Build prompt enforcing novel, self-contained, single-correct GATE MCQs."""
    ref_block = _format_reference_block(references)
    avoid_block = ""
    if avoid_stems:
        stems_text = "\n".join(f"- {stem}" for stem in avoid_stems)
        avoid_block = (
            "\n\nDo NOT repeat or closely resemble these recently generated question stems/concepts:\n"
            f"{stems_text}\n"
        )

    return (
        "You are an expert GATE CSE paper setter.\n"
        f"Generate EXACTLY {count} brand-new, single-correct, 4-option MCQ(s) for:\n"
        f"- Subject: {subject}\n"
        f"- Topic: {topic}\n\n"
        "STRICT RULES:\n"
        "1. NOVELTY: Every question MUST be genuinely new. Never copy, paraphrase, or "
        "reuse the numbers/code/text from the reference PYQs below.\n"
        "2. STYLE & DEPTH: Match the conceptual rigor, calculation depth, and GATE exam tone "
        "of the references.\n"
        "3. FORMAT: Generate ONLY 4-option (A, B, C, D), single-correct MCQs (no MSQ, no NAT).\n"
        "4. SELF-CONTAINED: Use text, math notation, and inline/fenced code only. "
        "Never refer to figures, diagrams, images, or 'shown below'.\n"
        "5. EXACT TOPIC LABEL: Set every question's `topic` field to exactly "
        f'"{topic}".\n'
        "6. REASONING FIRST: For EVERY question, write `explanation` (concise step-by-step "
        "derivation verifying the unique right option) BEFORE `correct_option` (A/B/C/D).\n"
        "7. Double-check arithmetic, edge cases, and C/algorithm traces before choosing `correct_option`.\n"
        f"8. Return strict JSON only with exactly {count} item(s) in `questions`.\n"
        f"{avoid_block}\n"
        "--- BACKEND-ONLY STYLE REFERENCES (DO NOT COPY) ---\n"
        f"{ref_block}\n"
        "--- END REFERENCES ---\n"
    )


class GeminiProvider(LLMProvider):
    """Google Gemini LLM provider (no automatic retries per MVP spec)."""

    def __init__(self, api_key: str, model_name: str = "gemini-3.5-flash") -> None:
        if not api_key:
            raise LLMProviderError("GEMINI_API_KEY is not configured on the server.")
        self._client = genai.Client(api_key=api_key)
        self._model_name = model_name

    def _call_sync(self, prompt: str) -> str:
        try:
            response = self._client.models.generate_content(
                model=self._model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=GeneratedMCQBatch,
                    temperature=0.7,
                ),
            )
        except Exception as exc:
            status_code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
            if not isinstance(status_code, int):
                status_code = None
            raise LLMProviderError(
                f"Gemini generation failed: {exc}",
                status_code=status_code,
            ) from exc

        text = getattr(response, "text", None)
        if not text or not text.strip():
            raise LLMProviderError("Gemini returned an empty response.")
        return text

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
        return await asyncio.to_thread(self._call_sync, prompt)
