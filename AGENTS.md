# AI Coding Agent Instructions — PYQ RAG Practice Application

Read this file before writing any code. Every decision here is mandatory for the MVP.

---

## 1. Product Identity & Hard Boundaries
- **What this is:** A student-only web app that uses RAG over one fixed PDF (`GfG PYQ Book.pdf`) to generate **novel GATE-style MCQs**.
- **What this is NOT:** A PDF chatbot, a PYQ browser, or a full GATE exam simulator.
- **NEVER expose original PYQs:** Source PYQ text, options, or explanations from the PDF must **never** be returned by any API endpoint or rendered in the React UI. They are backend-only RAG context.
- **Explicitly OUT OF SCOPE for MVP (do not build):**
  - Admin roles, admin panels, or PDF upload UIs.
  - MSQ or NAT question generation (generate **4-option, single-correct MCQ only**).
  - Countdown timers, negative marking, question palettes, or pause/resume.
  - Permanent storage of generated questions (only save completed-session summary stats).
  - Automatic LLM retries or a second LLM validation call.

---

## 2. Tech Stack (Locked)
- **Frontend:** React + Vite + TypeScript + Tailwind CSS + React Router.
- **Backend:** Single FastAPI application (Python 3.11+, async).
- **Auth & Durable DB:** Supabase Auth + Supabase PostgreSQL with Row Level Security (RLS).
- **RAG & Vector Store:** Local `sentence-transformers` embeddings + `ChromaDB` (persistent local directory) + lightweight lexical/BM25 keyword matching.
- **LLM:** Provider-independent `LLMProvider` interface; initial implementation uses **Google Gemini**.

---

## 3. Critical Engineering Guardrails (Avoid Known Bottlenecks)
1. **Chain-of-Thought JSON Ordering:** In the LLM output schema, always place `"explanation"` **before** `"correct_option"`. This forces the model to reason through GATE math/code before committing to an answer key.
2. **Parallel Per-Topic Generation:** Never ask the LLM to generate 30–50 questions in one giant prompt if multiple topics are selected. Split generation by topic and run concurrently with `asyncio.gather` so payloads stay small, fast, and less prone to JSON truncation.
3. **Cap Custom Quantity:** Enforce a hard maximum of `30` questions per set in MVP (presets: `10, 20, 30`; custom: `1..30`) to prevent timeouts.
4. **Exclude Visual-Dependent Source PYQs:** During retrieval, always filter `has_visual_dependency == False` so the LLM never mimics diagram-dependent questions without having the diagram.
5. **Fresh Sets Without Permanent Bank:** Keep a small, transient in-memory ring buffer of the last 25 generated question stems per `user_id` (cleared on expiry/restart) and pass them as a brief "do not repeat these concepts/stems" hint in the prompt.
6. **Strict Validation, No Auto-Retry:** Validate every generated batch deterministically (JSON schema, exact count, 4 non-empty options, `correct_option` in `A/B/C/D`, non-empty explanation). If validation fails, return a clean `422`/`502` error and let the student click Retry manually.
7. **Secrets Isolation:** Never expose `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_JWT_SECRET`, or `GEMINI_API_KEY` in the frontend.

---

## 4. Code Quality Conventions
- Use **Pydantic v2** models for all FastAPI request/response contracts and LLM output parsing.
- Keep `scripts/` (offline ingestion) completely decoupled from `backend/app/` (request-time API).
- Load the Sentence Transformers model and ChromaDB client **once** at FastAPI startup (`lifespan`), never per request.
- Write concise, typed TypeScript in `frontend/src/` with zero `any` types in API contracts.