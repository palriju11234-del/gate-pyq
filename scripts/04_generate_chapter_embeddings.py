"""Stage 4 (optional deployment helper): Precompute normalized query embeddings for every chapter.

Usage:
    .venv/bin/python scripts/04_generate_chapter_embeddings.py
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from sentence_transformers import SentenceTransformer

DEFAULT_CATALOG_PATH = Path("data/processed/catalog.json")
DEFAULT_OUTPUT_PATH = Path("data/processed/chapter_embeddings.json")
EMBEDDING_MODEL = "all-MiniLM-L6-v2"


def generate_chapter_embeddings(
    catalog_path: Path,
    output_path: Path,
    model_name: str = EMBEDDING_MODEL,
) -> dict[str, list[float]]:
    """Encode every (subject, chapter) query string from catalog.json and save to JSON."""
    if not catalog_path.exists():
        raise FileNotFoundError(f"Catalog file not found: {catalog_path}")

    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    subjects = catalog.get("subjects", [])

    entries: list[tuple[str, str]] = []
    for subj_entry in subjects:
        subject = str(subj_entry["subject"]).strip()
        for chap_entry in subj_entry.get("chapters", []):
            chapter = str(chap_entry.get("topic") or chap_entry.get("chapter") or "").strip()
            entries.append((f"{subject}||{chapter}", f"{subject} | {chapter}"))

    if not entries:
        raise ValueError(f"No chapters found in {catalog_path}")

    print(f"Loading SentenceTransformer('{model_name}')...")
    model = SentenceTransformer(model_name)

    keys = [key for key, _query in entries]
    queries = [query for _key, query in entries]

    print(f"Encoding {len(queries)} chapter query strings...")
    embeddings = model.encode(
        queries,
        normalize_embeddings=True,
        show_progress_bar=True,
    )

    vector_dim = int(embeddings.shape[1])
    payload: dict[str, list[float]] = {
        key: [float(v) for v in vec.tolist()]
        for key, vec in zip(keys, embeddings)
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(payload, indent=2) + "\n",
        encoding="utf-8",
    )

    print(f"Saved {len(payload)} chapter embeddings (dim={vector_dim}) to {output_path}")
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Precompute normalized embeddings for all chapters in catalog.json."
    )
    parser.add_argument(
        "--catalog",
        type=Path,
        default=DEFAULT_CATALOG_PATH,
        help="Path to catalog.json (default: data/processed/catalog.json)",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=DEFAULT_OUTPUT_PATH,
        help="Output JSON path (default: data/processed/chapter_embeddings.json)",
    )
    parser.add_argument(
        "--model",
        type=str,
        default=EMBEDDING_MODEL,
        help=f"SentenceTransformer model name (default: {EMBEDDING_MODEL})",
    )
    args = parser.parse_args()

    payload = generate_chapter_embeddings(
        catalog_path=args.catalog,
        output_path=args.out,
        model_name=args.model,
    )
    dims = {len(vec) for vec in payload.values()}
    print(f"Summary: {len(payload)} chapters embedded, vector dim(s): {sorted(dims)}")


if __name__ == "__main__":
    main()
