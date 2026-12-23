"""Parallel per-topic MCQ generation orchestrator using asyncio.gather."""

from __future__ import annotations

import asyncio
from typing import Any

from app.providers.base import LLMProvider
from app.rag.retriever import HybridRetriever
from app.rag.validator import validate_mcq_batch
from app.schemas.models import StoredQuestion, TopicAllocation


async def _generate_for_topic(
    *,
    provider: LLMProvider,
    subject: str,
    topic: str,
    count: int,
    references: list[dict[str, Any]],
    avoid_stems: list[str],
) -> list[tuple[str, str, Any]]:
    raw_json = await provider.generate_mcqs(
        subject=subject,
        topic=topic,
        count=count,
        references=references,
        avoid_stems=avoid_stems,
    )
    validated = validate_mcq_batch(
        raw_json,
        expected_topic=topic,
        expected_count=count,
    )
    return [(subject, topic, q) for q in validated]


async def generate_question_set(
    *,
    allocations: list[TopicAllocation],
    retriever: HybridRetriever,
    provider: LLMProvider,
    avoid_stems: list[str],
) -> list[StoredQuestion]:
    """Retrieve topic references and generate MCQs in parallel (no auto-retry)."""
    active_allocations = [alloc for alloc in allocations if alloc.allocated_count > 0]

    # Retrieve sequentially first (CPU-bound SentenceTransformer encode + fast fail).
    retrieval_plan: list[tuple[TopicAllocation, list[dict[str, Any]]]] = []
    for alloc in active_allocations:
        refs = retriever.retrieve(alloc.subject, alloc.topic)
        retrieval_plan.append((alloc, refs))

    # Execute per-topic LLM calls concurrently.
    tasks = [
        _generate_for_topic(
            provider=provider,
            subject=alloc.subject,
            topic=alloc.topic,
            count=alloc.allocated_count,
            references=refs,
            avoid_stems=avoid_stems,
        )
        for alloc, refs in retrieval_plan
    ]
    topic_batches = await asyncio.gather(*tasks)

    stored: list[StoredQuestion] = []
    idx = 0
    for batch in topic_batches:
        for subject, topic, mcq in batch:
            stored.append(
                StoredQuestion(
                    index=idx,
                    subject=subject,
                    topic=topic,
                    question=mcq.question,
                    options=mcq.options,
                    explanation=mcq.explanation,
                    correct_option=mcq.correct_option,
                )
            )
            idx += 1

    return stored
