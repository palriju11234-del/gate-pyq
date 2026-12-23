"""Catalog loading, deterministic topic allocation, and practice preview logic."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.schemas.models import PracticePreviewResponse, TopicAllocation, TopicSelection


class CatalogError(ValueError):
    """Raised when a requested subject/topic is not present in the catalog."""


class PracticeCatalog:
    """In-memory view of data/processed/catalog.json."""

    def __init__(self, data: dict[str, Any]) -> None:
        self._data = data
        self._lookup: dict[tuple[str, str], dict[str, Any]] = {}
        for subj_entry in data.get("subjects", []):
            subj_name = str(subj_entry.get("subject", ""))
            for chap_entry in subj_entry.get("chapters", []):
                topic_name = str(chap_entry.get("topic") or chap_entry.get("chapter") or "")
                self._lookup[(subj_name.lower(), topic_name.lower())] = {
                    "subject": subj_name,
                    "topic": topic_name,
                    "eligible_reference_count": int(
                        chap_entry.get("eligible_reference_count", 0)
                    ),
                }

    @classmethod
    def from_path(cls, catalog_path: Path) -> PracticeCatalog:
        if not catalog_path.exists():
            raise FileNotFoundError(f"Catalog file not found: {catalog_path}")
        data = json.loads(catalog_path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError(f"Expected JSON object in {catalog_path}")
        return cls(data)

    @property
    def raw(self) -> dict[str, Any]:
        return self._data

    def resolve_topic(self, selection: TopicSelection) -> dict[str, Any]:
        key = (selection.subject.lower(), selection.topic.lower())
        entry = self._lookup.get(key)
        if entry is None:
            raise CatalogError(
                f"Unknown subject/topic: '{selection.subject} / {selection.topic}'."
            )
        return entry


def allocate_questions_equally(total: int, num_topics: int) -> list[int]:
    """Distribute total questions equally with remainder 1-by-1 in selected order."""
    if num_topics <= 0:
        raise ValueError("At least one topic must be selected.")
    base, remainder = divmod(total, num_topics)
    return [base + (1 if idx < remainder else 0) for idx in range(num_topics)]


def build_practice_preview(
    *,
    catalog: PracticeCatalog,
    topics: list[TopicSelection],
    quantity: int,
    min_eligible_references: int = 2,
    max_quantity: int = 25,
) -> PracticePreviewResponse:
    """Validate selection, compute deterministic allocation, and flag insufficient topics."""
    if quantity < 1 or quantity > max_quantity:
        raise ValueError(f"Quantity must be between 1 and {max_quantity}.")

    counts = allocate_questions_equally(quantity, len(topics))
    allocations: list[TopicAllocation] = []
    insufficient_topics: list[str] = []

    for selection, allocated in zip(topics, counts):
        entry = catalog.resolve_topic(selection)
        eligible = int(entry["eligible_reference_count"])
        sufficient = eligible >= min_eligible_references
        warning: str | None = None
        if not sufficient:
            warning = (
                f"Only {eligible} eligible reference(s) available "
                f"(minimum {min_eligible_references} required)."
            )
            insufficient_topics.append(f"{entry['subject']} / {entry['topic']}")

        allocations.append(
            TopicAllocation(
                subject=entry["subject"],
                topic=entry["topic"],
                allocated_count=allocated,
                eligible_reference_count=eligible,
                sufficient=sufficient,
                warning=warning,
            )
        )

    return PracticePreviewResponse(
        total_questions=quantity,
        allocations=allocations,
        can_generate=len(insufficient_topics) == 0,
        insufficient_topics=insufficient_topics,
    )
