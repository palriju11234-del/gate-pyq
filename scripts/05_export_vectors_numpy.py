"""Stage 5 (deployment helper): Export ChromaDB vectors to compressed NumPy + JSON index.

Replaces runtime ChromaDB/onnxruntime with a tiny float32 L2-normalized matrix so
dot products equal cosine similarity.

Usage:
    .venv/bin/python scripts/05_export_vectors_numpy.py
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import chromadb
import numpy as np

DEFAULT_CHROMA_DIR = Path("data/chroma_data")
DEFAULT_CORPUS_PATH = Path("data/processed/pyq_corpus.json")
DEFAULT_NPZ_OUT = Path("data/processed/pyq_vectors.npz")
DEFAULT_INDEX_OUT = Path("data/processed/pyq_vector_index.json")
COLLECTION_NAME = "gate_pyq_corpus"


def export_vectors(
    chroma_dir: Path,
    corpus_path: Path,
    npz_out: Path,
    index_out: Path,
    collection_name: str = COLLECTION_NAME,
) -> tuple[tuple[int, ...], int]:
    """Export ChromaDB collection embeddings and aligned metadata index."""
    if not chroma_dir.exists():
        raise FileNotFoundError(f"ChromaDB directory not found: {chroma_dir}")

    corpus_by_id: dict[str, dict[str, Any]] = {}
    if corpus_path.exists():
        raw_corpus = json.loads(corpus_path.read_text(encoding="utf-8"))
        if isinstance(raw_corpus, list):
            for record in raw_corpus:
                qid = str(record.get("question_id", "")).strip()
                if qid:
                    corpus_by_id[qid] = record

    client = chromadb.PersistentClient(path=str(chroma_dir))
    collection = client.get_collection(name=collection_name)

    result = collection.get(include=["embeddings", "metadatas", "documents"])
    ids = [str(qid) for qid in (result.get("ids") or [])]
    raw_embeddings = result.get("embeddings")
    metadatas = result.get("metadatas") or [{} for _ in ids]
    documents = result.get("documents") or ["" for _ in ids]

    if raw_embeddings is None or len(ids) == 0:
        raise RuntimeError(f"Collection '{collection_name}' returned no embeddings.")

    matrix = np.asarray(raw_embeddings, dtype=np.float32)
    if matrix.ndim != 2 or matrix.shape[0] != len(ids):
        raise ValueError(
            f"Unexpected embeddings shape {matrix.shape} for {len(ids)} ids."
        )

    # L2-normalize rows so matrix @ query_vector computes cosine similarity directly.
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    safe_norms = np.where(norms == 0.0, 1.0, norms)
    normalized = (matrix / safe_norms).astype(np.float32)

    npz_out.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        npz_out,
        embeddings=normalized,
        ids=np.asarray(ids, dtype=str),
    )

    index_entries: list[dict[str, Any]] = []
    for idx, qid in enumerate(ids):
        meta = metadatas[idx] if idx < len(metadatas) and isinstance(metadatas[idx], dict) else {}
        corpus_rec = corpus_by_id.get(qid, {})
        index_entries.append(
            {
                "id": qid,
                "subject": str(corpus_rec.get("subject") or meta.get("subject") or ""),
                "chapter": str(corpus_rec.get("chapter") or meta.get("chapter") or ""),
                "topic": str(
                    corpus_rec.get("topic")
                    or meta.get("topic")
                    or corpus_rec.get("chapter")
                    or meta.get("chapter")
                    or ""
                ),
                "question_type": str(
                    corpus_rec.get("question_type") or meta.get("question_type") or "MCQ"
                ),
                "exam_year": corpus_rec.get("exam_year", meta.get("exam_year")),
                "marks": corpus_rec.get("marks", meta.get("marks")),
                "has_visual_dependency": bool(
                    corpus_rec.get(
                        "has_visual_dependency", meta.get("has_visual_dependency", False)
                    )
                ),
                "content_hash": str(corpus_rec.get("content_hash") or qid),
                "document": str(documents[idx]) if idx < len(documents) else "",
            }
        )

    index_out.parent.mkdir(parents=True, exist_ok=True)
    index_out.write_text(
        json.dumps(index_entries, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    npz_mb = npz_out.stat().st_size / (1024 * 1024)
    idx_mb = index_out.stat().st_size / (1024 * 1024)
    print(f"Exported matrix shape : {normalized.shape} (dtype={normalized.dtype})")
    print(f"Saved NPZ vectors     : {npz_out} ({npz_mb:.2f} MB)")
    print(f"Saved metadata index  : {index_out} ({len(index_entries)} items, {idx_mb:.2f} MB)")
    return normalized.shape, len(index_entries)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Export ChromaDB embeddings to compressed NumPy .npz + JSON index."
    )
    parser.add_argument("--chroma-dir", type=Path, default=DEFAULT_CHROMA_DIR)
    parser.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS_PATH)
    parser.add_argument("--npz-out", type=Path, default=DEFAULT_NPZ_OUT)
    parser.add_argument("--index-out", type=Path, default=DEFAULT_INDEX_OUT)
    parser.add_argument("--collection", type=str, default=COLLECTION_NAME)
    args = parser.parse_args()

    export_vectors(
        chroma_dir=args.chroma_dir,
        corpus_path=args.corpus,
        npz_out=args.npz_out,
        index_out=args.index_out,
        collection_name=args.collection,
    )


if __name__ == "__main__":
    main()
