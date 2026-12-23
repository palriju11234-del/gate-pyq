"""Stage 2: Structure extracted chapter text files into canonical JSON using Gemini or Ollama.

Usage:
    python scripts/02_structure_with_llm.py --chapters 2
    python scripts/02_structure_with_llm.py --provider ollama --chapters 2
    python scripts/02_structure_with_llm.py --provider ollama --model qwen2.5:7b
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import time
from pathlib import Path
from typing import Literal

import httpx
from google import genai
from google.genai import types
from pydantic import BaseModel, Field, ValidationError

DEFAULT_CHAPTERS_DIR = Path("data/processed/chapters")
DEFAULT_OUTPUT_DIR = Path("data/processed/chapters_json")
DEFAULT_PROVIDER = "gemini"
DEFAULT_MODEL = "gemini-3.5-flash-lite"
DEFAULT_MODEL = "gemini-3.5-flash"
DEFAULT_OLLAMA_URL = "http://localhost:11434"
DEFAULT_OLLAMA_MODEL = "qwen2.5:7b"
OLLAMA_READ_TIMEOUT_SECONDS = 600.0
OLLAMA_NUM_CTX = 32768
OLLAMA_NUM_PREDICT = 16384
RETRY_DELAYS_SECONDS = (5, 15, 30, 60, 90, 120)
CHAPTER_SLEEP_SECONDS = 1.5

ACRONYMS = {"DBMS", "COA", "OS", "C", "SQL", "TCP", "IP", "CPU", "ALU", "RAM", "ROM"}


class OptionsModel(BaseModel):
    A: str
    B: str
    C: str
    D: str


class LLMQuestionRecord(BaseModel):
    question_number: int = Field(..., ge=1)
    question_type: Literal["MCQ", "MSQ", "NAT"]
    question_text: str = Field(..., min_length=1)
    options: OptionsModel | None = None
    source_exam: str | None = "GATE CSE"
    exam_year: int | None = None
    marks: int | float | None = None
    answer_key: str = Field(..., min_length=1)
    explanation: str = Field(..., min_length=1)
    has_visual_dependency: bool = False


class LLMChapterResponse(BaseModel):
    questions: list[LLMQuestionRecord]


class CanonicalQuestionRecord(BaseModel):
    question_id: str
    subject: str
    chapter: str
    topic: str
    question_number: int
    question_type: Literal["MCQ", "MSQ", "NAT"]
    question_text: str
    options: dict[str, str] | None
    source_exam: str | None
    exam_year: int | None
    marks: int | float | None
    answer_key: str
    explanation: str
    has_visual_dependency: bool
    content_hash: str


def load_dotenv_if_present(env_path: Path = Path(".env")) -> None:
    """Load simple KEY=VALUE pairs from .env into os.environ if not already set."""
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def slugify(text: str) -> str:
    """Convert text to a lowercase snake_case identifier."""
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def format_display_name(raw_name: str) -> str:
    """Format an ALL-CAPS heading into clean Title Case while preserving acronyms."""
    words = raw_name.strip().split()
    formatted: list[str] = []
    for word in words:
        upper = word.upper()
        if upper in ACRONYMS:
            formatted.append(upper)
        elif word == "&":
            formatted.append("&")
        else:
            formatted.append(word.capitalize())
    return " ".join(formatted)


def compute_content_hash(question_text: str) -> str:
    """Compute SHA-256 of whitespace-normalized lowercase question text."""
    normalized = re.sub(r"\s+", " ", question_text.strip().lower())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def parse_chapter_file(chapter_path: Path) -> tuple[str, str, str]:
    """Parse SUBJECT, CHAPTER, and body text from a Stage 1 chapter .txt file."""
    content = chapter_path.read_text(encoding="utf-8")
    lines = content.splitlines()

    raw_subject = "Unknown"
    raw_chapter = chapter_path.stem
    body_start_idx = 0

    for idx, line in enumerate(lines[:10]):
        if line.startswith("SUBJECT:"):
            raw_subject = line.split(":", 1)[1].strip()
        elif line.startswith("CHAPTER:"):
            chap_val = line.split(":", 1)[1].strip()
            # Strip leading chapter number if present (e.g., "1 DATA TYPE..." -> "DATA TYPE...")
            raw_chapter = re.sub(r"^\d+\s+", "", chap_val).strip()
        elif line.startswith("PAGE_RANGE:"):
            body_start_idx = idx + 1
            break

    subject = format_display_name(raw_subject)
    chapter = format_display_name(raw_chapter)
    body = "\n".join(lines[body_start_idx:]).strip()
    return subject, chapter, body


def build_prompt(subject: str, chapter: str, body_text: str) -> str:
    """Build the Gemini prompt for extracting canonical PYQ records."""
    return (
        f"You are parsing a GATE CSE Previous Year Questions (PYQ) chapter.\n"
        f"Subject: {subject}\n"
        f"Chapter: {chapter}\n\n"
        "Extract EVERY question Q1..Qn in this chapter into structured JSON.\n"
        "Rules:\n"
        "1. Pair each question Qn with its exact entry from ANSWER KEY and HINTS & SOLUTIONS.\n"
        "2. Set question_type to 'MCQ', 'MSQ', or 'NAT'.\n"
        "3. For 'NAT' questions, set options to null. For 'MCQ' and 'MSQ', include options A, B, C, D.\n"
        "4. Extract source_exam (e.g. 'GATE CSE'), exam_year (integer), and marks (1 or 2) from the question metadata. "
        "If exam_year or marks cannot be found, set them to null — never fabricate.\n"
        "5. Set has_visual_dependency to true if the question depends on a figure, diagram, graph, tree, circuit, flowchart, or Karnaugh map that is missing or referenced visually; otherwise false.\n"
        "6. Keep code blocks, mathematical expressions, and formatting clear and accurate in question_text and explanation.\n\n"
        "--- CHAPTER TEXT START ---\n"
        f"{body_text}\n"
        "--- CHAPTER TEXT END ---\n"
    )


def _is_retryable_error(exc: Exception) -> bool:
    """Return True if the exception represents a transient 429 or 503 API error."""
    status = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    if status in (429, 503):
        return True
    msg = str(exc).upper()
    return any(token in msg for token in ("429", "503", "RESOURCE_EXHAUSTED", "UNAVAILABLE"))


def _generate_with_backoff(
    client: genai.Client,
    model_name: str,
    prompt: str,
    chapter_name: str,
) -> types.GenerateContentResponse:
    """Call Gemini generate_content with exponential backoff on 429/503 errors."""
    for attempt in range(len(RETRY_DELAYS_SECONDS) + 1):
        try:
            return client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=LLMChapterResponse,
                    temperature=0.1,
                ),
            )
        except Exception as exc:
            if attempt < len(RETRY_DELAYS_SECONDS) and _is_retryable_error(exc):
                delay = RETRY_DELAYS_SECONDS[attempt]
                print(
                    f"[RETRY] {chapter_name}: {exc} — sleeping {delay}s "
                    f"(attempt {attempt + 1}/{len(RETRY_DELAYS_SECONDS)})"
                )
                time.sleep(delay)
                continue
            raise
    raise RuntimeError(f"Exhausted retries for {chapter_name}")


def _to_canonical_records(
    parsed: LLMChapterResponse,
    subject: str,
    chapter: str,
    chapter_name: str,
) -> list[CanonicalQuestionRecord]:
    """Validate non-empty output and convert LLM records into canonical records."""
    if not parsed.questions:
        raise ValueError(f"LLM returned 0 questions for {chapter_name}")

    subject_slug = slugify(subject)
    chapter_slug = slugify(chapter)

    records: list[CanonicalQuestionRecord] = []
    for item in parsed.questions:
        options_dict = (
            item.options.model_dump()
            if item.question_type != "NAT" and item.options is not None
            else None
        )
        records.append(
            CanonicalQuestionRecord(
                question_id=f"{subject_slug}__{chapter_slug}__q{item.question_number:02d}",
                subject=subject,
                chapter=chapter,
                topic=chapter,
                question_number=item.question_number,
                question_type=item.question_type,
                question_text=item.question_text.strip(),
                options=options_dict,
                source_exam=item.source_exam,
                exam_year=item.exam_year,
                marks=item.marks,
                answer_key=item.answer_key.strip(),
                explanation=item.explanation.strip(),
                has_visual_dependency=item.has_visual_dependency,
                content_hash=compute_content_hash(item.question_text),
            )
        )
    return records


def structure_chapter(
    client: genai.Client,
    model_name: str,
    chapter_path: Path,
) -> list[CanonicalQuestionRecord]:
    """Call Gemini Flash to structure one chapter .txt file into canonical records."""
    subject, chapter, body_text = parse_chapter_file(chapter_path)
    prompt = build_prompt(subject, chapter, body_text)

    response = _generate_with_backoff(client, model_name, prompt, chapter_path.name)

    if not response.text:
        raise RuntimeError(f"Empty response from Gemini for {chapter_path.name}")

    parsed = LLMChapterResponse.model_validate_json(response.text)
    return _to_canonical_records(parsed, subject, chapter, chapter_path.name)


def structure_chapter_ollama(
    client: httpx.Client,
    ollama_url: str,
    model_name: str,
    chapter_path: Path,
) -> list[CanonicalQuestionRecord]:
    """Call a local Ollama server to structure one chapter .txt file into canonical records."""
    subject, chapter, body_text = parse_chapter_file(chapter_path)
    prompt = build_prompt(subject, chapter, body_text)
    endpoint = f"{ollama_url.rstrip('/')}/api/chat"

    payload = {
        "model": model_name,
        "messages": [{"role": "user", "content": prompt}],
        "stream": False,
        "format": LLMChapterResponse.model_json_schema(),
        "options": {
            "temperature": 0.1,
            "num_ctx": OLLAMA_NUM_CTX,
            "num_predict": OLLAMA_NUM_PREDICT,
        },
    }

    response = client.post(endpoint, json=payload)
    response.raise_for_status()
    data = response.json()
    content = (data.get("message") or {}).get("content")
    if not content:
        raise RuntimeError(f"Empty response from Ollama for {chapter_path.name}")

    parsed = LLMChapterResponse.model_validate_json(content)
    return _to_canonical_records(parsed, subject, chapter, chapter_path.name)


def process_chapters(
    chapters_dir: Path,
    output_dir: Path,
    model_name: str,
    max_chapters: int | None = None,
    force: bool = False,
    provider: Literal["gemini", "ollama"] = DEFAULT_PROVIDER,
    ollama_url: str = DEFAULT_OLLAMA_URL,
) -> list[Path]:
    """Process chapter .txt files into cached JSON files."""
    load_dotenv_if_present()
    if not chapters_dir.exists():
        raise FileNotFoundError(f"Chapters directory not found: {chapters_dir}")

    chapter_files = sorted(chapters_dir.glob("*.txt"))
    if max_chapters is not None:
        chapter_files = chapter_files[:max_chapters]

    output_dir.mkdir(parents=True, exist_ok=True)
    gemini_client: genai.Client | None = None
    ollama_client: httpx.Client | None = None

    if provider == "gemini":
        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key:
            raise RuntimeError("GEMINI_API_KEY environment variable is not set.")
        gemini_client = genai.Client(api_key=api_key)
    else:
        timeout = httpx.Timeout(OLLAMA_READ_TIMEOUT_SECONDS, connect=30.0)
        ollama_client = httpx.Client(timeout=timeout)

    written: list[Path] = []
    skipped_errors = 0

    try:
        for idx, chapter_path in enumerate(chapter_files):
            out_path = output_dir / f"{chapter_path.stem}.json"
            if out_path.exists() and not force:
                print(f"[SKIP] Cached: {out_path}")
                written.append(out_path)
                continue

            print(f"[PROC] ({provider}:{model_name}) {chapter_path.name} -> {out_path.name} ...")
            try:
                if provider == "gemini":
                    assert gemini_client is not None
                    records = structure_chapter(gemini_client, model_name, chapter_path)
                else:
                    assert ollama_client is not None
                    records = structure_chapter_ollama(
                        ollama_client, ollama_url, model_name, chapter_path
                    )
            except (ValidationError, ValueError, RuntimeError, httpx.HTTPError) as exc:
                print(f"[ERROR] {chapter_path.name}: {exc} — skipping write.")
                skipped_errors += 1
                continue

            payload = [record.model_dump() for record in records]
            out_path.write_text(
                json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            print(f"[DONE] {out_path.name} ({len(records)} questions)")
            written.append(out_path)

            if provider == "gemini" and idx < len(chapter_files) - 1:
                time.sleep(CHAPTER_SLEEP_SECONDS)
    finally:
        if ollama_client is not None:
            ollama_client.close()

    if skipped_errors:
        print(f"Skipped {skipped_errors} chapter(s) due to validation/empty-output/API errors.")
    return written


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Stage 2: Structure chapter text files into canonical PYQ JSON using Gemini or Ollama."
    )
    parser.add_argument(
        "--provider",
        choices=("gemini", "ollama"),
        default=DEFAULT_PROVIDER,
        help=f"LLM provider to use (default: {DEFAULT_PROVIDER})",
    )
    parser.add_argument(
        "--ollama-url",
        type=str,
        default=DEFAULT_OLLAMA_URL,
        help=f"Base URL for local Ollama server (default: {DEFAULT_OLLAMA_URL})",
    )
    parser.add_argument(
        "--chapters-dir",
        type=Path,
        default=DEFAULT_CHAPTERS_DIR,
        help="Directory containing Stage 1 chapter .txt files",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Output directory for cached chapter JSON files",
    )
    parser.add_argument(
        "--chapters",
        type=int,
        default=None,
        help="Maximum number of chapters to process (e.g., --chapters 2 for testing)",
    )
    parser.add_argument(
        "--model",
        type=str,
        default=None,
        help=(
            f"Model name (default: {DEFAULT_MODEL} for gemini, "
            f"{DEFAULT_OLLAMA_MODEL} for ollama)"
        ),
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-process chapters even if cached JSON already exists",
    )
    args = parser.parse_args()

    model_name = args.model
    if model_name is None:
        if args.provider == "ollama":
            model_name = os.getenv("OLLAMA_MODEL", DEFAULT_OLLAMA_MODEL)
        else:
            model_name = os.getenv("GEMINI_MODEL", DEFAULT_MODEL)

    written = process_chapters(
        chapters_dir=args.chapters_dir,
        output_dir=args.out_dir,
        model_name=model_name,
        max_chapters=args.chapters,
        force=args.force,
        provider=args.provider,
        ollama_url=args.ollama_url,
    )
    print(f"Processed {len(written)} chapter JSON file(s).")


if __name__ == "__main__":
    main()
