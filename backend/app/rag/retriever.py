"""Hybrid RAG retriever: NumPy exact cosine similarity + BM25 keyword search + RRF."""

from __future__ import annotations

import json
import logging
import math
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import numpy as np

logger = logging.getLogger("uvicorn.error")

TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9+#\-]*")
RRF_K = 60


def _tokenize(text: str) -> list[str]:
    """Tokenize text while preserving technical terms like b+, avl, 2pl, srtf."""
    return TOKEN_RE.findall(text.lower())


def _bm25_scores(query_tokens: list[str], doc_tokens_list: list[list[str]]) -> list[float]:
    """Compute standard BM25Okapi scores without external dependencies."""
    num_docs = len(doc_tokens_list)
    if num_docs == 0 or not query_tokens:
        return [0.0] * num_docs

    k1 = 1.5
    b = 0.75
    doc_lens = [len(tokens) for tokens in doc_tokens_list]
    avgdl = sum(doc_lens) / num_docs if num_docs else 1.0

    doc_freqs: Counter[str] = Counter()
    term_freqs: list[Counter[str]] = []
    for tokens in doc_tokens_list:
        tf = Counter(tokens)
        term_freqs.append(tf)
        for term in tf:
            doc_freqs[term] += 1

    scores: list[float] = []
    unique_query = set(query_tokens)
    for idx, tf in enumerate(term_freqs):
        dl = doc_lens[idx]
        denom_norm = k1 * (1.0 - b + b * (dl / avgdl if avgdl > 0 else 1.0))
        score = 0.0
        for term in unique_query:
            freq = tf.get(term, 0)
            if freq == 0:
                continue
            df = doc_freqs.get(term, 0)
            idf = math.log(1.0 + (num_docs - df + 0.5) / (df + 0.5))
            score += idf * (freq * (k1 + 1.0)) / (freq + denom_norm)
        scores.append(score)
    return scores


def _l2_normalize_vector(raw_vec: list[float]) -> np.ndarray:
    """Convert a float list to an L2-normalized float32 NumPy 1D vector."""
    vec = np.asarray(raw_vec, dtype=np.float32)
    norm = float(np.linalg.norm(vec))
    if norm > 0.0:
        vec = vec / norm
    return vec


class InsufficientReferencesError(ValueError):
    """Raised when a topic has fewer eligible non-visual PYQ references than required."""


class HybridRetriever:
    """Backend-only retriever combining NumPy cosine similarity and BM25 over pyq_corpus.json.

    IMPORTANT: Returned PYQ records are backend-only LLM grounding context and must
    NEVER be returned directly by any API endpoint.
    """

    def __init__(
        self,
        *,
        corpus: list[dict[str, Any]],
        vector_matrix: np.ndarray | None = None,
        vector_index: list[dict[str, Any]] | None = None,
        chapter_embeddings: dict[str, list[float]] | None = None,
        semantic_top_k: int = 8,
        bm25_top_k: int = 8,
        max_references: int = 5,
        min_references: int = 2,
    ) -> None:
        self._semantic_top_k = semantic_top_k
        self._bm25_top_k = bm25_top_k
        self._max_references = max_references
        self._min_references = min_references
        self._chapter_embeddings = chapter_embeddings or {}

        self._by_id: dict[str, dict[str, Any]] = {}
        self._by_topic: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)

        for record in corpus:
            if bool(record.get("has_visual_dependency", False)):
                continue
            qid = str(record.get("question_id", "")).strip()
            if not qid:
                continue
            subj = str(record.get("subject", "")).strip()
            topic = str(record.get("topic") or record.get("chapter") or "").strip()
            self._by_id[qid] = record
            self._by_topic[(subj, topic)].append(record)

        # Pre-tokenize each eligible topic slice for fast BM25 lookup.
        self._topic_tokens: dict[tuple[str, str], list[list[str]]] = {}
        for key, records in self._by_topic.items():
            self._topic_tokens[key] = [
                _tokenize(
                    f"{r.get('subject', '')} {r.get('chapter', '')} "
                    f"{r.get('question_text', '')} {r.get('explanation', '')}"
                )
                for r in records
            ]

        # Precompute L2-normalized vector matrix and topic -> row indices mapping.
        self._vector_ids: list[str] = []
        self._topic_row_indices: dict[tuple[str, str], np.ndarray] = {}
        if vector_matrix is not None and vector_index is not None and len(vector_index) > 0:
            mat = np.asarray(vector_matrix, dtype=np.float32)
            norms = np.linalg.norm(mat, axis=1, keepdims=True)
            safe_norms = np.where(norms == 0.0, 1.0, norms)
            self._vector_matrix: np.ndarray | None = (mat / safe_norms).astype(np.float32)

            grouped_rows: dict[tuple[str, str], list[int]] = defaultdict(list)
            for row_idx, entry in enumerate(vector_index):
                qid = str(entry.get("id", "")).strip()
                self._vector_ids.append(qid)
                if qid not in self._by_id:
                    continue
                if bool(entry.get("has_visual_dependency", False)):
                    continue
                subj = str(entry.get("subject", "")).strip()
                topic = str(entry.get("topic") or entry.get("chapter") or "").strip()
                grouped_rows[(subj, topic)].append(row_idx)

            self._topic_row_indices = {
                key: np.asarray(rows, dtype=np.int32)
                for key, rows in grouped_rows.items()
            }
        else:
            self._vector_matrix = None

    @classmethod
    def from_paths(
        cls,
        *,
        corpus_path: Path,
        vectors_path: Path,
        vector_index_path: Path,
        chapter_embeddings_path: Path,
        semantic_top_k: int = 8,
        bm25_top_k: int = 8,
        max_references: int = 5,
        min_references: int = 2,
    ) -> HybridRetriever:
        """Load corpus, precomputed chapter embeddings, and NumPy vectors once at startup."""
        for path, label in (
            (corpus_path, "Corpus file"),
            (vectors_path, "NumPy vectors file"),
            (vector_index_path, "Vector index file"),
            (chapter_embeddings_path, "Chapter embeddings file"),
        ):
            if not path.exists():
                raise FileNotFoundError(f"{label} not found: {path}")

        corpus = json.loads(corpus_path.read_text(encoding="utf-8"))
        if not isinstance(corpus, list):
            raise ValueError(f"Expected list in {corpus_path}")

        chapter_embeddings = json.loads(chapter_embeddings_path.read_text(encoding="utf-8"))
        if not isinstance(chapter_embeddings, dict):
            raise ValueError(f"Expected JSON object in {chapter_embeddings_path}")

        vector_index = json.loads(vector_index_path.read_text(encoding="utf-8"))
        if not isinstance(vector_index, list):
            raise ValueError(f"Expected list in {vector_index_path}")

        with np.load(vectors_path, allow_pickle=False) as npz:
            embeddings = npz["embeddings"].astype(np.float32)
            ids = [str(qid) for qid in npz["ids"].tolist()]

        if embeddings.shape[0] != len(vector_index) or len(ids) != len(vector_index):
            raise ValueError(
                f"Vector alignment mismatch: matrix={embeddings.shape[0]}, "
                f"ids={len(ids)}, index={len(vector_index)}"
            )

        return cls(
            corpus=corpus,
            vector_matrix=embeddings,
            vector_index=vector_index,
            chapter_embeddings=chapter_embeddings,
            semantic_top_k=semantic_top_k,
            bm25_top_k=bm25_top_k,
            max_references=max_references,
            min_references=min_references,
        )

    def count_eligible(self, subject: str, topic: str) -> int:
        """Return count of non-visual eligible PYQ records for (subject, topic)."""
        return len(self._by_topic.get((subject, topic), []))

    def retrieve(self, subject: str, topic: str, query_hint: str = "") -> list[dict[str, Any]]:
        """Retrieve up to max_references non-visual PYQs using cosine + BM25 RRF."""
        key = (subject, topic)
        eligible = self._by_topic.get(key, [])
        if len(eligible) < self._min_references:
            raise InsufficientReferencesError(
                f"Insufficient eligible references for '{subject} / {topic}': "
                f"found {len(eligible)}, need at least {self._min_references}."
            )

        query_text = f"{subject} | {topic}"
        if query_hint.strip():
            query_text = f"{query_text} | {query_hint.strip()}"

        # 1. Exact cosine similarity via NumPy matrix dot product over filtered topic rows.
        semantic_ids: list[str] = []
        raw_query_vec = self._chapter_embeddings.get(f"{subject}||{topic}")
        row_indices = self._topic_row_indices.get(key)
        if (
            self._vector_matrix is not None
            and raw_query_vec is not None
            and row_indices is not None
            and row_indices.size > 0
        ):
            query_vec = _l2_normalize_vector(raw_query_vec)
            subset_matrix = self._vector_matrix[row_indices]
            similarities = subset_matrix @ query_vec
            top_n = min(self._semantic_top_k, int(row_indices.size))
            top_local = np.argsort(-similarities)[:top_n]
            semantic_ids = [
                self._vector_ids[int(row_indices[local_idx])]
                for local_idx in top_local
            ]
        elif raw_query_vec is None:
            logger.warning(
                "No precomputed embedding for '%s||%s'; falling back to BM25 only.",
                subject,
                topic,
            )

        # 2. BM25 keyword search over the same topic's eligible slice.
        doc_tokens = self._topic_tokens.get(key, [])
        bm25_scores = _bm25_scores(_tokenize(query_text), doc_tokens)
        ranked_bm25_indices = sorted(
            range(len(eligible)),
            key=lambda i: bm25_scores[i],
            reverse=True,
        )[: self._bm25_top_k]
        bm25_ids = [str(eligible[i]["question_id"]) for i in ranked_bm25_indices]

        # 3. Reciprocal Rank Fusion (RRF) + deduplication by content_hash.
        rrf_scores: dict[str, float] = defaultdict(float)
        for rank, qid in enumerate(semantic_ids, start=1):
            rrf_scores[qid] += 1.0 / (RRF_K + rank)
        for rank, qid in enumerate(bm25_ids, start=1):
            rrf_scores[qid] += 1.0 / (RRF_K + rank)

        ordered_ids = sorted(rrf_scores, key=lambda qid: rrf_scores[qid], reverse=True)

        selected: list[dict[str, Any]] = []
        seen_hashes: set[str] = set()
        for qid in ordered_ids:
            record = self._by_id.get(qid)
            if record is None or bool(record.get("has_visual_dependency", False)):
                continue
            rec_subj = str(record.get("subject", "")).strip()
            rec_topic = str(record.get("topic") or record.get("chapter") or "").strip()
            if rec_subj != subject or rec_topic != topic:
                continue
            content_hash = str(record.get("content_hash") or qid)
            if content_hash in seen_hashes:
                continue
            seen_hashes.add(content_hash)
            selected.append(record)
            if len(selected) >= self._max_references:
                break

        if len(selected) < self._min_references:
            raise InsufficientReferencesError(
                f"Insufficient unique references for '{subject} / {topic}': "
                f"found {len(selected)}, need at least {self._min_references}."
            )
        return selected
