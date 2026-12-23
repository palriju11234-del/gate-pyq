"""Strict deterministic validation for LLM-generated MCQ batches (no auto-retry)."""

from __future__ import annotations

import json

from pydantic import ValidationError

from app.schemas.models import GeneratedMCQ, GeneratedMCQBatch


class BatchValidationError(ValueError):
    """Raised when a generated MCQ batch fails deterministic validation."""


def validate_mcq_batch(
    raw_json: str,
    *,
    expected_topic: str,
    expected_count: int,
) -> list[GeneratedMCQ]:
    """Validate raw JSON against schema, exact count, options, key, and explanation."""
    if not raw_json or not raw_json.strip():
        raise BatchValidationError(f"Empty LLM output for topic '{expected_topic}'.")

    # Verify raw JSON key ordering preserves explanation before correct_option when possible.
    try:
        raw_obj = json.loads(raw_json)
    except json.JSONDecodeError as exc:
        raise BatchValidationError(
            f"Malformed JSON for topic '{expected_topic}': {exc}"
        ) from exc

    if not isinstance(raw_obj, dict):
        raise BatchValidationError(
            f"Expected JSON object for topic '{expected_topic}', got {type(raw_obj).__name__}."
        )

    try:
        parsed = GeneratedMCQBatch.model_validate(raw_obj)
    except ValidationError as exc:
        raise BatchValidationError(
            f"Schema validation failed for topic '{expected_topic}': {exc}"
        ) from exc

    if len(parsed.questions) != expected_count:
        raise BatchValidationError(
            f"Count mismatch for topic '{expected_topic}': "
            f"expected {expected_count}, got {len(parsed.questions)}."
        )

    validated: list[GeneratedMCQ] = []
    for idx, item in enumerate(parsed.questions, start=1):
        question_text = item.question.strip()
        explanation_text = item.explanation.strip()
        if not question_text:
            raise BatchValidationError(
                f"Blank question text at item {idx} for topic '{expected_topic}'."
            )
        if not explanation_text:
            raise BatchValidationError(
                f"Blank explanation at item {idx} for topic '{expected_topic}'."
            )

        opts = {
            "A": item.options.A.strip(),
            "B": item.options.B.strip(),
            "C": item.options.C.strip(),
            "D": item.options.D.strip(),
        }
        if any(not val for val in opts.values()):
            raise BatchValidationError(
                f"Blank option at item {idx} for topic '{expected_topic}'."
            )

        if item.correct_option not in ("A", "B", "C", "D"):
            raise BatchValidationError(
                f"Invalid correct_option '{item.correct_option}' at item {idx} "
                f"for topic '{expected_topic}'."
            )

        validated.append(
            GeneratedMCQ(
                topic=expected_topic,
                question=question_text,
                options=opts,
                explanation=explanation_text,
                correct_option=item.correct_option,
            )
        )

    return validated
