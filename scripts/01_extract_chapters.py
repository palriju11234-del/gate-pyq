"""Stage 1: Extract column-ordered chapter text files from GfG PYQ Book.pdf.

Usage:
    python -m pip install -r requirements.txt
    python scripts/01_extract_chapters.py
    python scripts/01_extract_chapters.py --chapters 2
"""

from __future__ import annotations

import argparse
import re
from dataclasses import dataclass, field
from pathlib import Path

import fitz  # PyMuPDF

DEFAULT_PDF_PATH = Path("data/source/GfG PYQ Book.pdf")
DEFAULT_OUTPUT_DIR = Path("data/processed/chapters")

# Pages 1-4 (1-indexed) are cover, copyright, syllabus, and weightage table.
FIRST_CONTENT_PAGE_IDX = 4  # 0-indexed page 4 == 1-indexed page 5
HEADER_FOOTER_MARGIN = 55.0
CHAPTER_BAND_MAX_Y = 125.0

# Canonical subject names mapped from normalized header/divider variants (including PDF typos).
SUBJECT_ALIASES: dict[str, str] = {
    "C PROGRAMMING": "C PROGRAMMING",
    "DATA STRUCTURE": "DATA STRUCTURE",
    "DATA STRUCTURES": "DATA STRUCTURE",
    "ALGORITHMS": "ALGORITHMS",
    "ALGORITHM": "ALGORITHMS",
    "DIGITAL LOGIC": "DIGITAL LOGIC",
    "COMPUTER ORGANIZATION AND ARCHITECTURE": "COMPUTER ORGANIZATION AND ARCHITECTURE",
    "COA": "COMPUTER ORGANIZATION AND ARCHITECTURE",
    "DATABASE MANAGEMENT SYSTEM": "DATABASE",
    "DATABASE MANAGEMENT SYSTEMS": "DATABASE",
    "DATABASE": "DATABASE",
    "DBMS": "DATABASE",
    "OPERATING SYSTEMS": "OPERATING SYSTEMS",
    "OPERATING SYSTEM": "OPERATING SYSTEMS",
    "COMPUTER NETWORKS": "COMPUTER NETWORK",
    "COMPUTER NETWORK": "COMPUTER NETWORK",
    "COMPILER DESIGN": "COMPILER DESIGN",
    "COMPLIER DESIGN": "COMPILER DESIGN",
    "THEORY OF COMPUTATION": "THEORY OF COMPUTATION",
    "TOC": "THEORY OF COMPUTATION",
    "DISCRETE MATHEMATICS": "DISCRETE MATHEMATICS",
    "ENGINEERING MATHEMATICS": "ENGINEERING MATHEMATICS",
    "GENERAL APTITUDE": "GENERAL APTITUDE",
}
_SORTED_SUBJECT_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = tuple(
    (re.compile(rf"\b{re.escape(alias)}\b"), canonical)
    for alias, canonical in sorted(
        SUBJECT_ALIASES.items(), key=lambda item: len(item[0]), reverse=True
    )
)

DIVIDER_MARKER = "scan here for video solution"
SHORT_NOTES_MARKER = "link to gfg corresponding short notes"
ANSWER_KEY_RE = re.compile(r"\bANSWER\s+KEY\b", re.IGNORECASE)
SOLUTIONS_RE = re.compile(r"\bHINTS\s*(?:&|AND)\s*SOLUTIONS?\b", re.IGNORECASE)
Q1_RE = re.compile(r"(?:^|\n)\s*(?:Q\.?\s*1\.(?!\d)|Q1\s+#)")
CHAPTER_HEADING_LEADING_RE = re.compile(r"^(\d{1,2})\s+(.+)$")
CHAPTER_HEADING_TRAILING_RE = re.compile(r"^(.+?)\s+(\d{1,2})$")
STANDALONE_NUM_RE = re.compile(r"^\d{1,2}(?:\s+\d{1,2})?$")
CHAPTER_TITLE_RE = re.compile(r"^[A-Z][A-Za-z0-9\s&,\-/()]+$")
SMALL_TITLE_WORDS = frozenset({"a", "an", "and", "at", "by", "for", "in", "of", "on", "or", "the", "to", "with"})
IGNORED_TITLE_PREFIXES = ("GATE ", "ANSWER KEY", "HINTS", "NOTE:", "HINT:")
IGNORED_TITLE_WORDS = ("MARKS", "MCQ", "MSQ", "NAT")
BODY_BLOCK_RE = re.compile(r"^(?:Q\.?\s*\d+\b|\([a-dA-D]\)\.?|[a-dA-D]\)|\d+\.\s)", re.IGNORECASE)


@dataclass
class ChapterBuffer:
    subject: str
    chapter_num: int
    chapter_title: str
    start_page: int
    end_page: int
    pages: list[str] = field(default_factory=list)


def slugify(text: str) -> str:
    """Convert a subject or chapter name into a filesystem-safe snake_case slug."""
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def normalize_subject_text(text: str) -> str:
    """Uppercase text, replace punctuation with spaces, and collapse whitespace."""
    return re.sub(r"\s+", " ", re.sub(r"[^A-Z0-9]+", " ", text.upper())).strip()


def match_subject(text: str) -> str | None:
    """Match normalized text against known GATE subjects and return canonical name."""
    normalized = normalize_subject_text(text)
    if not normalized:
        return None
    for pattern, canonical in _SORTED_SUBJECT_PATTERNS:
        if pattern.search(normalized):
            return canonical
    return None


def _clean_heading_text(text: str) -> str:
    """Strip stray leading/trailing symbols (like OCR backticks) and normalize whitespace."""
    collapsed = re.sub(r"\s+", " ", text).strip()
    return collapsed.strip("`").strip()


def _is_heading_case(text: str) -> bool:
    """Return True if text is ALL-CAPS or Title-Case (not lowercase prose)."""
    if not text or text.endswith((",", ".")):
        return False
    alpha_chars = [ch for ch in text if ch.isalpha()]
    if len(alpha_chars) < 3:
        return False
    if all(ch.isupper() for ch in alpha_chars):
        return True
    words = text.split()
    for idx, word in enumerate(words):
        stripped = word.strip("(),/&-'\"")
        if not stripped:
            continue
        if idx > 0 and stripped.lower() in SMALL_TITLE_WORDS:
            continue
        if not stripped[0].isupper():
            return False
    return True


def _is_valid_chapter_title(text: str) -> bool:
    """Return True if text looks like a chapter heading rather than question metadata."""
    cleaned = _clean_heading_text(text)
    if len(cleaned) < 3 or not CHAPTER_TITLE_RE.match(cleaned):
        return False
    if not _is_heading_case(cleaned):
        return False
    upper = cleaned.upper()
    if upper in {"MARK", "MARKS", "YEAR", "YEARS"}:
        return False
    if any(upper.startswith(prefix) for prefix in IGNORED_TITLE_PREFIXES):
        return False
    if any(re.search(rf"\b{word}\b", upper) for word in IGNORED_TITLE_WORDS):
        return False
    if BODY_BLOCK_RE.match(cleaned):
        return False
    return True


def extract_page_content(
    page: fitz.Page,
) -> tuple[str, str | None, list[tuple[float, float, str]]]:
    """Extract column-ordered body text, top-margin header subject, and heading-band blocks."""
    page_height = page.rect.height
    mid_x = page.rect.width / 2.0

    blocks = page.get_text("blocks")
    kept: list[tuple[float, float, float, float, str]] = []
    heading_blocks: list[tuple[float, float, str]] = []
    header_subject: str | None = None

    for block in blocks:
        x0, y0, x1, y1, text, _block_no, block_type = block[:7]
        if block_type != 0:
            continue
        cleaned = text.strip()
        if not cleaned:
            continue

        # Inspect top-margin header blocks before discarding them.
        if y1 < HEADER_FOOTER_MARGIN:
            if header_subject is None:
                candidate = match_subject(cleaned)
                if candidate is not None:
                    header_subject = candidate
            continue

        if y0 > page_height - HEADER_FOOTER_MARGIN:
            continue

        # Collect top-of-page blocks for chapter heading detection before body cropping.
        if y0 < CHAPTER_BAND_MAX_Y:
            single_line = _clean_heading_text(cleaned)
            if single_line and (
                header_subject is None or match_subject(single_line) != header_subject
            ):
                heading_blocks.append((y0, x0, single_line))

        kept.append((x0, y0, x1, y1, cleaned))

    left_col = sorted((b for b in kept if b[0] < mid_x), key=lambda b: (b[1], b[0]))
    right_col = sorted((b for b in kept if b[0] >= mid_x), key=lambda b: (b[1], b[0]))
    ordered = [b[4] for b in left_col] + [b[4] for b in right_col]
    heading_blocks.sort(key=lambda b: (b[0], b[1]))
    return "\n\n".join(ordered), header_subject, heading_blocks


def extract_column_ordered_text(page: fitz.Page) -> str:
    """Extract text blocks from a 2-column page, cropping headers and footers."""
    body_text, _header_subject, _heading_blocks = extract_page_content(page)
    return body_text


def is_subject_divider_page(raw_text: str) -> tuple[bool, str | None]:
    """Return (is_divider, canonical_subject) for explicit or short subject divider pages."""
    lower = raw_text.lower()
    if DIVIDER_MARKER in lower:
        return True, detect_subject_from_divider(raw_text)

    # Some dividers (e.g. COA) omit the video-solution marker and only carry the subject title.
    if (
        len(raw_text.strip()) < 250
        and not ANSWER_KEY_RE.search(raw_text)
        and not SOLUTIONS_RE.search(raw_text)
        and not Q1_RE.search(raw_text)
    ):
        detected = match_subject(raw_text)
        if detected is not None and (SHORT_NOTES_MARKER in lower or len(raw_text.strip()) < 120):
            return True, detected
    return False, None


def detect_subject_from_divider(raw_text: str) -> str | None:
    """Extract and normalize the subject name from a subject divider page."""
    matched = match_subject(raw_text)
    if matched is not None:
        return matched

    for line in raw_text.splitlines():
        candidate = line.strip()
        if not candidate or DIVIDER_MARKER in candidate.lower():
            continue
        if candidate.isupper() and len(candidate) >= 3:
            return normalize_subject_text(candidate)
    return None


def detect_chapter_heading(
    heading_blocks: list[tuple[float, float, str]],
    expected_num: int,
) -> tuple[int, str] | None:
    """Detect a sequential numbered chapter heading from top-of-page heading blocks.

    Requires the extracted chapter number to be >= 1 and equal to expected_num,
    and the combined title to be ALL-CAPS or Title-Case.
    """
    if expected_num < 1 or not heading_blocks:
        return None

    found_num: int | None = None
    title_parts: list[str] = []

    for _y0, _x0, raw_line in heading_blocks:
        line = _clean_heading_text(raw_line)
        if not line:
            continue
        if BODY_BLOCK_RE.match(line) or any(ch in line for ch in ("=", ":")):
            continue
        upper = line.upper()
        if any(upper.startswith(prefix) for prefix in IGNORED_TITLE_PREFIXES):
            continue
        if any(re.search(rf"\b{word}\b", upper) for word in IGNORED_TITLE_WORDS):
            continue

        if STANDALONE_NUM_RE.match(line):
            nums = [int(tok) for tok in line.split()]
            if expected_num in nums:
                found_num = expected_num
            elif found_num is None:
                found_num = nums[0]
            continue

        lead = CHAPTER_HEADING_LEADING_RE.match(line)
        if lead and _is_heading_case(lead.group(2)):
            num = int(lead.group(1))
            if num == expected_num:
                found_num = num
                title_parts.append(lead.group(2).strip())
            continue

        trail = CHAPTER_HEADING_TRAILING_RE.match(line)
        if trail and _is_heading_case(trail.group(1)):
            num = int(trail.group(2))
            if num == expected_num:
                found_num = num
                title_parts.append(trail.group(1).strip())
            continue

        if _is_valid_chapter_title(line):
            title_parts.append(line)

    if found_num != expected_num or not title_parts:
        return None

    combined_title = _clean_heading_text(" ".join(title_parts))
    if not _is_valid_chapter_title(combined_title):
        return None
    return found_num, combined_title


def starts_with_q1_before_answer_key(page_text: str) -> bool:
    """Return True if Q1 appears on the page before any ANSWER KEY section."""
    q1_match = Q1_RE.search(page_text)
    if not q1_match:
        return False
    ak_match = ANSWER_KEY_RE.search(page_text)
    if ak_match is None:
        return True
    return q1_match.start() < ak_match.start()


def write_chapter_file(chapter: ChapterBuffer, output_dir: Path) -> Path:
    """Write a completed chapter buffer to disk with metadata headers."""
    output_dir.mkdir(parents=True, exist_ok=True)
    subject_slug = slugify(chapter.subject)
    chapter_slug = slugify(chapter.chapter_title)
    filename = f"{subject_slug}_{chapter.chapter_num:02d}_{chapter_slug}.txt"
    out_path = output_dir / filename

    header = (
        f"SUBJECT: {chapter.subject}\n"
        f"CHAPTER: {chapter.chapter_num} {chapter.chapter_title}\n"
        f"PAGE_RANGE: {chapter.start_page}-{chapter.end_page}\n"
        "\n"
    )
    body = "\n\n".join(chapter.pages)
    out_path.write_text(header + body + "\n", encoding="utf-8")
    return out_path


def extract_chapters(
    pdf_path: Path,
    output_dir: Path,
    max_chapters: int | None = None,
) -> list[Path]:
    """Extract column-ordered chapters from the PDF into text files."""
    if not pdf_path.exists():
        raise FileNotFoundError(f"Source PDF not found: {pdf_path}")

    written_files: list[Path] = []
    current_subject = "UNKNOWN"
    state: str | None = None  # None | "IN_QUESTIONS" | "IN_SOLUTIONS"
    current_chapter: ChapterBuffer | None = None
    expected_chapter_num = 1
    skip_next_page = False

    with fitz.open(pdf_path) as doc:
        for page_idx in range(FIRST_CONTENT_PAGE_IDX, len(doc)):
            if skip_next_page:
                skip_next_page = False
                continue

            page_num = page_idx + 1  # 1-indexed for metadata
            page = doc[page_idx]
            full_raw = page.get_text("text")

            # 1. Subject divider detection (skip this page + next mentor quote page)
            is_divider, divider_subject = is_subject_divider_page(full_raw)
            if is_divider:
                if current_chapter is not None:
                    written_files.append(write_chapter_file(current_chapter, output_dir))
                    current_chapter = None
                    if max_chapters is not None and len(written_files) >= max_chapters:
                        break

                if divider_subject:
                    current_subject = divider_subject
                state = None
                expected_chapter_num = 1
                skip_next_page = True
                continue

            page_text, header_subject, heading_blocks = extract_page_content(page)

            # 2. Switch subject whenever the top-margin header differs from current_subject
            if header_subject is not None and header_subject != current_subject:
                if current_chapter is not None:
                    written_files.append(write_chapter_file(current_chapter, output_dir))
                    current_chapter = None
                    if max_chapters is not None and len(written_files) >= max_chapters:
                        break
                current_subject = header_subject
                state = None
                expected_chapter_num = 1

            if not page_text.strip():
                continue

            # 3. Detect sequential chapter boundary
            can_start_chapter = current_chapter is None or state == "IN_SOLUTIONS"
            heading = (
                detect_chapter_heading(heading_blocks, expected_chapter_num)
                if can_start_chapter
                else None
            )
            is_new_chapter = False

            if can_start_chapter:
                if heading is not None or starts_with_q1_before_answer_key(page_text):
                    is_new_chapter = True

            if is_new_chapter:
                if current_chapter is not None:
                    written_files.append(write_chapter_file(current_chapter, output_dir))
                    current_chapter = None
                    if max_chapters is not None and len(written_files) >= max_chapters:
                        break

                if heading is not None:
                    chap_num, chap_title = heading
                else:
                    chap_num = expected_chapter_num
                    chap_title = f"CHAPTER {chap_num}"

                current_chapter = ChapterBuffer(
                    subject=current_subject,
                    chapter_num=chap_num,
                    chapter_title=chap_title,
                    start_page=page_num,
                    end_page=page_num,
                )
                expected_chapter_num = chap_num + 1
                state = "IN_QUESTIONS"

            if current_chapter is not None:
                current_chapter.pages.append(f"--- PAGE {page_num} ---\n{page_text}")
                current_chapter.end_page = page_num

                if SOLUTIONS_RE.search(page_text):
                    state = "IN_SOLUTIONS"

        if current_chapter is not None and (
            max_chapters is None or len(written_files) < max_chapters
        ):
            written_files.append(write_chapter_file(current_chapter, output_dir))

    return written_files


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Stage 1: Extract column-ordered chapters from GfG PYQ Book.pdf."
    )
    parser.add_argument(
        "--pdf",
        type=Path,
        default=DEFAULT_PDF_PATH,
        help="Path to source PDF (default: data/source/GfG PYQ Book.pdf)",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Output directory for chapter .txt files (default: data/processed/chapters)",
    )
    parser.add_argument(
        "--chapters",
        type=int,
        default=None,
        help="Maximum number of chapters to extract (useful for testing, e.g. --chapters 2)",
    )
    args = parser.parse_args()

    written = extract_chapters(
        pdf_path=args.pdf,
        output_dir=args.out_dir,
        max_chapters=args.chapters,
    )
    print(f"Extracted {len(written)} chapter(s):")
    for path in written:
        print(f"  - {path}")


if __name__ == "__main__":
    main()
