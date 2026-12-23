# Specification 02 — FastAPI Backend, Supabase & RAG Engine

---

## 1. Supabase PostgreSQL Schema & RLS

Run this SQL in the Supabase SQL Editor:

```sql
-- 1. Student Profiles
create table public.profiles (
  user_id uuid primary key references auth.users(id) on delete cascade,
  display_name text not null,
  created_at timestamptz not null default now()
);

-- 2. Completed Practice Sessions (durable summary only; NO generated question text)
create table public.practice_sessions (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  mode text not null check (mode in ('practice', 'test')),
  total_questions int not null,
  correct_count int not null,
  incorrect_count int not null,
  accuracy numeric(5,2) not null,
  selected_topics jsonb not null,
  completed_at timestamptz not null default now()
);

-- 3. Optional Per-Topic Stats per Completed Session
create table public.session_topic_stats (
  id uuid primary key default gen_random_uuid(),
  session_id uuid not null references public.practice_sessions(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  subject text not null,
  topic text not null,
  questions_attempted int not null,
  correct_count int not null,
  accuracy numeric(5,2) not null
);

-- Enable RLS
alter table public.profiles enable row level security;
alter table public.practice_sessions enable row level security;
alter table public.session_topic_stats enable row level security;

-- RLS Policies (students can only read/write their own rows)
create policy "Users manage own profile" on public.profiles
  for all using (auth.uid() = user_id) with check (auth.uid() = user_id);

create policy "Users manage own sessions" on public.practice_sessions
  for all using (auth.uid() = user_id) with check (auth.uid() = user_id);

create policy "Users manage own topic stats" on public.session_topic_stats
  for all using (auth.uid() = user_id) with check (auth.uid() = user_id);
```

---

## 2. Authentication Middleware (`app/core/security.py`)
- Every protected route requires `Authorization: Bearer <supabase_access_token>`.
- Verify the JWT using `SUPABASE_JWT_SECRET` (HS256) and extract `user_id = payload["sub"]`.
- Return `401 Unauthorized` on missing, expired, or invalid tokens.

---

## 3. RAG Pipeline Design (`app/rag/`)

### Hybrid Retrieval (`retriever.py`)
For each selected `(subject, topic)`:
1. Filter ChromaDB where `subject == X`, `topic == Y`, and `has_visual_dependency == False`.
2. **Semantic search:** Query ChromaDB with `SentenceTransformer("BAAI/bge-small-en-v1.5")` (`top_k = 8`).
3. **Keyword search:** Run lightweight `rank_bm25` over the topic's eligible corpus (`top_k = 8`) to preserve exact technical terms (e.g., `B+ tree`, `AVL`, `SRTF`, `2PL`).
4. **Fusion & Cap:** Combine via Reciprocal Rank Fusion (RRF), deduplicate by `content_hash`, and cap at **5 reference PYQs per topic**.
5. **Sufficiency Check:** If fewer than `2` eligible references exist for a selected topic, fail fast in `/api/practice/preview` and `/api/sessions/generate` with a clear message.

### Generation (`generator.py` & `providers/gemini.py`)
- **Provider Interface (`providers/base.py`):** Abstract `generate_mcqs(topic, count, references, avoid_stems) -> dict`.
- **Parallel Execution:** Split the requested set by topic allocation and execute concurrently via `asyncio.gather`.
- **Prompt Rules:**
  - Generate genuinely new GATE-style MCQs (no copying/paraphrasing source PYQs).
  - Match the conceptual depth and difficulty of the retrieved references.
  - Self-contained text/code only (no references to diagrams or images).
  - Return strict JSON only.
- **Required JSON Schema (Note: `explanation` BEFORE `correct_option`):**
```json
{
  "questions": [
    {
      "topic": "Stack & Queue",
      "question": "Question text...",
      "options": {
        "A": "Option A",
        "B": "Option B",
        "C": "Option C",
        "D": "Option D"
      },
      "explanation": "Concise step-by-step derivation...",
      "correct_option": "C"
    }
  ]
}
```

### Deterministic Validation (`validator.py`)
Reject the entire batch (no auto-retry, no partial session) if any check fails:
- Valid JSON matching Pydantic schema.
- Exact requested question count and per-topic distribution.
- Every question has non-empty `question`, 4 non-empty options (`A/B/C/D`), `correct_option in {"A", "B", "C", "D"}`, and non-empty `explanation`.

---

## 4. Transient Active Session Store (`app/services/session_service.py`)
- Store active sessions in-memory (`dict[session_id, ActiveSession]`) with a 2-hour TTL cleanup.
- Each `ActiveSession` holds: `session_id`, `user_id`, `mode`, `questions` (including answers/explanations kept server-side), `user_answers`, `created_at`.
- **Security:** Never send `correct_option` or `explanation` to the frontend before the student answers (Practice Mode) or submits the test (Test Mode).
- **Fresh Sets:** Keep a transient per-user ring buffer of the last 25 generated question stems in memory to pass as `avoid_stems` on subsequent generations.

---

## 5. API Endpoints
- `GET /api/health` — Public health check.
- `GET /api/catalog` — Returns `catalog.json` (subjects, topics, reference counts).
- `POST /api/practice/preview` — Validates `topics` and `quantity` (`1..30`), computes deterministic equal allocation (remainder distributed 1-by-1 in selected order), checks reference sufficiency.
- `POST /api/sessions/generate` — Runs RAG + generation + validation, creates transient session, returns `{ session_id, mode, total_questions, questions_without_answers }`.
- `GET /api/sessions/{id}` — Returns active session state for owner.
- `POST /api/sessions/{id}/answer` — Records answer. In `practice` mode, returns `{ is_correct, correct_option, explanation }`. In `test` mode, returns `{ recorded: true }`.
- `POST /api/sessions/{id}/complete` — Scores session, inserts summary into Supabase `practice_sessions` + `session_topic_stats`, deletes transient session, and returns full results + explanations.
- `POST /api/sessions/{id}/abandon` — Deletes transient session without saving to Supabase.
- `GET /api/progress/summary` — Aggregates totals (questions, sessions, correct, incorrect, accuracy) + recent 5 sessions from Supabase.
- `GET /api/progress/history` — Returns paginated completed sessions from Supabase.