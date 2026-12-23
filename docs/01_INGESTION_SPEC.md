# Specification 01 — PDF Ingestion & Vector Index Pipeline

Target file: `data/source/GfG PYQ Book.pdf` (775 pages, 2-column layout, selectable text).

---

## Book Structure Observed
- **Pages 1–4:** Cover, copyright, syllabus, weightage table. **Skip.**
- **Subject Dividers (2 pages each):** Page with `"Scan Here for Video Solution"` + Subject Name (e.g., `C PROGRAMMING`, `DATA STRUCTURE`, `ALGORITHMS`, `DIGITAL LOGIC`, `THEORY OF COMPUTATION`, `COMPILER DESIGN`, `OPERATING SYSTEMS`, `DBMS`, `COA`, `COMPUTER NETWORKS`, `DISCRETE MATHEMATICS`, `ENGINEERING MATHEMATICS`, `GENERAL APTITUDE`), followed by 1 mentor quote page. **Use to set active `subject`, then skip both pages.**
- **Chapters:** Self-contained units with:
  1. Chapter number + Title (e.g., `1 DATA TYPE AND OPERATOR`, `3 STACK & QUEUE`).
  2. Questions `Q1..Qn` (resets to `Q1` every chapter).
  3. `ANSWER KEY` table.
  4. `HINTS & SOLUTIONS` (header varies: `HINTS & SOLUTIONS`, `HINTS AND SOLUTIONS`, `HINTS&SOLUTIONS`, `HINTS & SOLUTION`).

---

## Stage 1: `scripts/01_extract_chapters.py`
Use `PyMuPDF` (`fitz`) to extract clean, column-ordered text:
1. For each page (starting from page 5):
   - Extract text blocks via `page.get_text("blocks")`.
   - **Crop headers/footers:** Discard blocks with `y1 < 55` or `y0 > page.rect.height - 55` (removes running headers, `"Check Out Our GATE Courses..."`, `"Link to GfG..."`, and page numbers).
   - **Column sort:** Separate blocks into Left (`x0 < page.rect.width / 2`) and Right (`x0 >= page.rect.width / 2`). Sort each column by `y0` ascending, then concatenate Left + Right.
2. Detect Subject Divider pages (`"Scan Here for Video Solution"`). Extract the subject name, update `current_subject`, and skip this page + the next page (mentor quote).
3. Detect Chapter Boundaries:
   - Track state: `IN_QUESTIONS` -> `IN_SOLUTIONS`.
   - Once `IN_SOLUTIONS` has been seen, the next page that starts a new numbered chapter (or contains `Q1.` before `ANSWER KEY`) begins a new chapter.
4. Save each chapter as `data/processed/chapters/{subject_slug}_{chapter_num:02d}_{chapter_slug}.txt` with metadata header lines (`SUBJECT:`, `CHAPTER:`, `PAGE_RANGE:`).

---

## Stage 2: `scripts/02_structure_chapters.py`
Use **Gemini Flash** (offline batch script with JSON structured output) to parse each chapter `.txt` file into canonical question records:

```json
{
  "question_id": "data_structures__stack_queue__q01",
  "subject": "Data Structures",
  "chapter": "Stack & Queue",
  "topic": "Stack & Queue",
  "question_number": 1,
  "question_type": "MCQ | MSQ | NAT",
  "question_text": "...",
  "options": {
    "A": "...",
    "B": "...",
    "C": "...",
    "D": "..."
  },
  "source_exam": "GATE CSE",
  "exam_year": 2021,
  "marks": 2,
  "answer_key": "B",
  "explanation": "...",
  "has_visual_dependency": false,
  "content_hash": "sha256-of-normalized-question-text"
}
```

### Rules for Stage 2:
- For `NAT` questions, set `"options": null`.
- Pair each `Qn` with its exact entry from `ANSWER KEY` and `HINTS & SOLUTIONS`.
- If `exam_year` or `marks` cannot be found, set them to `null` (never fabricate).
- Cache each processed chapter JSON in `data/processed/chapters_json/` so the script is resumable if interrupted.
- **Test Mode:** Support a `--chapters` CLI flag to test on 2 chapters first before running all chapters.

---

## Stage 3: `scripts/03_audit_corpus.py`
Merge all chapter JSONs into `data/processed/pyq_corpus.json` and run deterministic checks:
1. **Visual Dependency Flagging:** Set `has_visual_dependency = true` if `question_text` matches any of:
   - `"following graph"`, `"following tree"`, `"shown below"`, `"given figure"`, `"following figure"`, `"flowchart"`, `"circuit shown"`, `"diagram"`, `"karnaugh map"`, `"hasse diagram"`.
2. **Completeness Report:** Print a summary table per chapter: total questions extracted, MCQ/MSQ/NAT breakdown, visual-dependent count, and any missing answer keys or explanations.
3. **Catalog Generation:** Export `data/processed/catalog.json` listing every `subject -> chapters/topics` with `eligible_reference_count` (count of records where `has_visual_dependency == false`).

---

## Stage 4: `scripts/04_build_index.py`
1. Load `data/processed/pyq_corpus.json`.
2. Initialize `SentenceTransformer("BAAI/bge-small-en-v1.5")` (fast, 384-dim, strong technical retrieval).
3. Build embedding text per record: `f"{subject} | {chapter} | {question_text}"`.
4. Upsert all records into persistent ChromaDB at `data/chroma_data/` (collection name: `gate_pyq_corpus`) with metadata:
   - `subject`, `chapter`, `topic`, `question_type`, `marks`, `exam_year`, `has_visual_dependency`.
5. Run a smoke-test query (`"Stack & Queue"`) and assert non-empty, topic-matched results.