"""Hybrid RAG retriever: ChromaDB semantic search + BM25 keyword search + RRF."""

from __future__ import annotations

import json
import logging
import math
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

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


class InsufficientReferencesError(ValueError):
    """Raised when a topic has fewer eligible non-visual PYQ references than required."""


class HybridRetriever:
    """Backend-only retriever combining persisted ChromaDB and BM25 over pyq_corpus.json.

    IMPORTANT: Returned PYQ records are backend-only LLM grounding context and must
    NEVER be returned directly by any API endpoint.
    """

    def __init__(
        self,
        *,
        corpus: list[dict[str, Any]],
        chroma_collection: Any,
        chapter_embeddings: dict[str, list[float]] | None = None,
        semantic_top_k: int = 8,
        bm25_top_k: int = 8,
        max_references: int = 5,
        min_references: int = 2,
    ) -> None:
        self._collection = chroma_collection
        self._chapter_embeddings = chapter_embeddings or {}
        self._semantic_top_k = semantic_top_k
        self._bm25_top_k = bm25_top_k
        self._max_references = max_references
        self._min_references = min_references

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

    @classmethod
    def from_paths(
        cls,
        *,
        corpus_path: Path,
        chroma_dir: Path,
        collection_name: str,
        chapter_embeddings_path: Path,
        semantic_top_k: int = 8,
        bm25_top_k: int = 8,
        max_references: int = 5,
        min_references: int = 2,
    ) -> HybridRetriever:
        """Load precomputed chapter embeddings, ChromaDB collection, and corpus once at startup."""
        import chromadb

        if not corpus_path.exists():
            raise FileNotFoundError(f"Corpus file not found: {corpus_path}")
        if not chroma_dir.exists():
            raise FileNotFoundError(f"ChromaDB directory not found: {chroma_dir}")
        if not chapter_embeddings_path.exists():
            raise FileNotFoundError(
                f"Chapter embeddings file not found: {chapter_embeddings_path}"
            )

        corpus = json.loads(corpus_path.read_text(encoding="utf-8"))
        if not isinstance(corpus, list):
            raise ValueError(f"Expected list in {corpus_path}")

        chapter_embeddings = json.loads(chapter_embeddings_path.read_text(encoding="utf-8"))
        if not isinstance(chapter_embeddings, dict):
            raise ValueError(f"Expected JSON object in {chapter_embeddings_path}")

        client = chromadb.PersistentClient(path=str(chroma_dir))
        # Load existing collection directly without passing an embedding function.
        collection = client.get_collection(name=collection_name)

        return cls(
            corpus=corpus,
            chroma_collection=collection,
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
        """Retrieve up to max_references non-visual PYQs using semantic + BM25 RRF."""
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

        # 1. Semantic search using precomputed chapter vector (zero runtime embedding model).
        semantic_ids: list[str] = []
        n_results = min(self._semantic_top_k, len(eligible))
        vector = self._chapter_embeddings.get(f"{subject}||{topic}")
        if self._collection is not None and vector is not None and n_results > 0:
            where_filter = {
                "$and": [
                    {"subject": {"$eq": subject}},
                    {"chapter": {"$eq": topic}},
                    {"has_visual_dependency": {"$eq": False}},
                ]
            }
            res = self._collection.query(
                query_embeddings=[vector],
                n_results=n_results,
                where=where_filter,
            )
            raw_ids = res.get("ids") or [[]]
            semantic_ids = [str(qid) for qid in raw_ids[0] if str(qid) in self._by_id]
        elif vector is None:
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
            record = self._by_id[qid]
            if bool(record.get("has_visual_dependency", False)):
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
