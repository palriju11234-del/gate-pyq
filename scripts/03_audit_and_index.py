"""Stage 3: Merge chapter JSONs, audit completeness & visual dependencies,
export catalog.json, and embed non-visual questions into ChromaDB.

Usage:
    python scripts/03_audit_and_index.py
    python scripts/03_audit_and_index.py --skip-index
"""

from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

DEFAULT_CHAPTERS_JSON_DIR = Path("data/processed/chapters_json")
DEFAULT_CORPUS_PATH = Path("data/processed/pyq_corpus.json")
DEFAULT_CATALOG_PATH = Path("data/processed/catalog.json")
DEFAULT_CHROMA_DIR = Path("data/chroma_data")
COLLECTION_NAME = "gate_pyq_corpus"
EMBEDDING_MODEL = "all-MiniLM-L6-v2"

VISUAL_PHRASES = (
    "following graph",
    "following tree",
    "shown below",
    "given figure",
    "following figure",
    "flowchart",
    "circuit shown",
    "diagram",
    "karnaugh map",
    "hasse diagram",
)


def slugify(text: str) -> str:
    """Convert text to a lowercase snake_case identifier."""
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def has_visual_phrase(question_text: str) -> bool:
    """Return True if question_text contains any known visual-dependency phrase."""
    lowered = question_text.lower()
    return any(phrase in lowered for phrase in VISUAL_PHRASES)


def load_and_merge_chapters(chapters_json_dir: Path) -> list[dict[str, Any]]:
    """Load all chapter JSON files and merge into a single list of records."""
    if not chapters_json_dir.exists():
        raise FileNotFoundError(f"Chapters JSON directory not found: {chapters_json_dir}")

    json_files = sorted(chapters_json_dir.glob("*.json"))
    if not json_files:
        raise FileNotFoundError(f"No .json files found in {chapters_json_dir}")

    merged: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for json_path in json_files:
        data = json.loads(json_path.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            raise ValueError(f"Expected list in {json_path}, got {type(data).__name__}")

        for record in data:
            if has_visual_phrase(record.get("question_text", "")):
                record["has_visual_dependency"] = True
            else:
                record["has_visual_dependency"] = bool(
                    record.get("has_visual_dependency", False)
                )

            qid = record.get("question_id", "")
            if qid in seen_ids:
                print(f"[WARN] Duplicate question_id '{qid}' in {json_path.name}")
            seen_ids.add(qid)
            merged.append(record)

    return merged


def audit_and_build_catalog(corpus: list[dict[str, Any]]) -> dict[str, Any]:
    """Run completeness & visual-dependency audit, print report, and build catalog."""
    by_subject_chapter: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for record in corpus:
        key = (record.get("subject", "Unknown"), record.get("chapter", "Unknown"))
        by_subject_chapter[key].append(record)

    total_mcq = 0
    total_msq = 0
    total_nat = 0
    total_visual = 0
    flagged_chapters: list[dict[str, Any]] = []

    subjects_map: dict[str, list[dict[str, Any]]] = defaultdict(list)

    print("\n=== STAGE 3 COMPLETENESS & VISUAL-DEPENDENCY AUDIT ===")
    print(f"{'Subject':<24} | {'Chapter':<32} | {'Total':>5} | {'MCQ':>4} | {'MSQ':>4} | {'NAT':>4} | {'Vis':>4} | {'Elig':>4}")
    print("-" * 102)

    for (subject, chapter), records in sorted(by_subject_chapter.items()):
        q_nums = sorted(
            int(r["question_number"])
            for r in records
            if r.get("question_number") is not None
        )
        missing_nums: list[int] = []
        if q_nums:
            expected = set(range(1, max(q_nums) + 1))
            missing_nums = sorted(expected - set(q_nums))

        missing_keys = [
            r.get("question_number")
            for r in records
            if not str(r.get("answer_key") or "").strip()
        ]
        missing_explanations = [
            r.get("question_number")
            for r in records
            if not str(r.get("explanation") or "").strip()
        ]

        mcq_count = sum(1 for r in records if r.get("question_type") == "MCQ")
        msq_count = sum(1 for r in records if r.get("question_type") == "MSQ")
        nat_count = sum(1 for r in records if r.get("question_type") == "NAT")
        vis_count = sum(1 for r in records if r.get("has_visual_dependency"))
        elig_count = len(records) - vis_count

        total_mcq += mcq_count
        total_msq += msq_count
        total_nat += nat_count
        total_visual += vis_count

        if missing_nums or missing_keys or missing_explanations:
            flagged_chapters.append(
                {
                    "subject": subject,
                    "chapter": chapter,
                    "missing_question_numbers": missing_nums,
                    "missing_answer_keys": missing_keys,
                    "missing_explanations": missing_explanations,
                }
            )

        print(
            f"{subject[:24]:<24} | {chapter[:32]:<32} | {len(records):>5} | "
            f"{mcq_count:>4} | {msq_count:>4} | {nat_count:>4} | {vis_count:>4} | {elig_count:>4}"
        )

        subjects_map[subject].append(
            {
                "chapter": chapter,
                "topic": chapter,
                "chapter_slug": slugify(chapter),
                "total_questions": len(records),
                "eligible_reference_count": elig_count,
                "visual_dependent_count": vis_count,
            }
        )

    subjects_list: list[dict[str, Any]] = []
    for subject, chapters in sorted(subjects_map.items()):
        subjects_list.append(
            {
                "subject": subject,
                "subject_slug": slugify(subject),
                "eligible_reference_count": sum(
                    c["eligible_reference_count"] for c in chapters
                ),
                "chapters": chapters,
            }
        )

    total_questions = len(corpus)
    total_eligible = total_questions - total_visual

    print("\n=== SUMMARY REPORT ===")
    print(f"Total subjects          : {len(subjects_list)}")
    print(f"Total chapters          : {len(by_subject_chapter)}")
    print(f"Total questions         : {total_questions}")
    print(f"  MCQ                   : {total_mcq}")
    print(f"  NAT                   : {total_nat}")
    print(f"  MSQ                   : {total_msq}")
    print(f"Visual-dependent        : {total_visual}")
    print(f"Eligible (non-visual)   : {total_eligible}")

    if flagged_chapters:
        print(f"\n=== FLAGGED CHAPTERS ({len(flagged_chapters)}) ===")
        for item in flagged_chapters:
            print(f"- {item['subject']} -> {item['chapter']}:")
            if item["missing_question_numbers"]:
                print(f"    Missing question numbers : {item['missing_question_numbers']}")
            if item["missing_answer_keys"]:
                print(f"    Missing answer keys      : {item['missing_answer_keys']}")
            if item["missing_explanations"]:
                print(f"    Missing explanations     : {item['missing_explanations']}")
    else:
        print("\nNo completeness gaps detected.")

    return {
        "total_subjects": len(subjects_list),
        "total_chapters": len(by_subject_chapter),
        "total_questions": total_questions,
        "total_eligible_references": total_eligible,
        "subjects": subjects_list,
    }


def _build_chroma_metadata(record: dict[str, Any]) -> dict[str, Any]:
    """Build ChromaDB-safe metadata dict (omitting None values)."""
    meta: dict[str, Any] = {
        "subject": str(record.get("subject", "")),
        "chapter": str(record.get("chapter", "")),
        "topic": str(record.get("topic", record.get("chapter", ""))),
        "question_type": str(record.get("question_type", "MCQ")),
        "has_visual_dependency": bool(record.get("has_visual_dependency", False)),
    }
    if record.get("marks") is not None:
        meta["marks"] = float(record["marks"])
    if record.get("exam_year") is not None:
        meta["exam_year"] = int(record["exam_year"])
    return meta


def index_eligible_questions(
    corpus: list[dict[str, Any]],
    chroma_dir: Path,
    model_name: str = EMBEDDING_MODEL,
    batch_size: int = 256,
) -> int:
    """Embed non-visual-dependent questions with sentence-transformers and upsert to ChromaDB."""
    import chromadb
    from sentence_transformers import SentenceTransformer

    eligible = [r for r in corpus if not r.get("has_visual_dependency", False)]
    if not eligible:
        print("\n[WARN] No eligible non-visual questions to index.")
        return 0

    print(f"\nLoading SentenceTransformer('{model_name}')...")
    model = SentenceTransformer(model_name)

    texts = [
        f"{r.get('subject', '')} | {r.get('chapter', '')} | {r.get('question_text', '')}"
        for r in eligible
    ]
    print(f"Encoding {len(texts)} non-visual questions...")
    embeddings = model.encode(
        texts,
        batch_size=64,
        show_progress_bar=True,
        normalize_embeddings=True,
    )

    chroma_dir.mkdir(parents=True, exist_ok=True)
    client = chromadb.PersistentClient(path=str(chroma_dir))
    collection = client.get_or_create_collection(
        name=COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"},
    )

    for start in range(0, len(eligible), batch_size):
        end = start + batch_size
        batch_records = eligible[start:end]
        batch_texts = texts[start:end]
        batch_embeddings = embeddings[start:end].tolist()

        collection.upsert(
            ids=[r["question_id"] for r in batch_records],
            embeddings=batch_embeddings,
            documents=batch_texts,
            metadatas=[_build_chroma_metadata(r) for r in batch_records],
        )

    print(
        f"Persisted {len(eligible)} questions into ChromaDB at {chroma_dir} "
        f"(collection='{COLLECTION_NAME}', count={collection.count()})."
    )

    # Smoke-test query
    smoke_query = "C Programming | Control Flow Statement"
    smoke_emb = model.encode([smoke_query], normalize_embeddings=True).tolist()
    results = collection.query(query_embeddings=smoke_emb, n_results=3)
    matched_ids = results.get("ids", [[]])[0]
    print(f"Smoke-test query '{smoke_query}' -> top IDs: {matched_ids}")
    return len(eligible)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Stage 3: Merge, audit, export catalog.json, and index into ChromaDB."
    )
    parser.add_argument(
        "--chapters-json-dir",
        type=Path,
        default=DEFAULT_CHAPTERS_JSON_DIR,
        help="Directory containing Stage 2 chapter JSON files",
    )
    parser.add_argument(
        "--corpus-out",
        type=Path,
        default=DEFAULT_CORPUS_PATH,
        help="Output path for merged pyq_corpus.json",
    )
    parser.add_argument(
        "--catalog-out",
        type=Path,
        default=DEFAULT_CATALOG_PATH,
        help="Output path for static catalog.json",
    )
    parser.add_argument(
        "--chroma-dir",
        type=Path,
        default=DEFAULT_CHROMA_DIR,
        help="Persistent ChromaDB directory",
    )
    parser.add_argument(
        "--model",
        type=str,
        default=EMBEDDING_MODEL,
        help=f"SentenceTransformer model name (default: {EMBEDDING_MODEL})",
    )
    parser.add_argument(
        "--skip-index",
        action="store_true",
        help="Skip embedding and ChromaDB indexing (run merge, audit, and catalog only)",
    )
    args = parser.parse_args()

    corpus = load_and_merge_chapters(args.chapters_json_dir)
    args.corpus_out.parent.mkdir(parents=True, exist_ok=True)
    args.corpus_out.write_text(
        json.dumps(corpus, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote merged corpus ({len(corpus)} records) to {args.corpus_out}")

    catalog = audit_and_build_catalog(corpus)
    args.catalog_out.parent.mkdir(parents=True, exist_ok=True)
    args.catalog_out.write_text(
        json.dumps(catalog, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote catalog to {args.catalog_out}")

    if not args.skip_index:
        index_eligible_questions(corpus, args.chroma_dir, model_name=args.model)


if __name__ == "__main__":
    main()
