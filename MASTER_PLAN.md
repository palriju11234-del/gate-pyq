# PYQ RAG Practice Application — Master Build Plan

This document is your step-by-step roadmap from an empty folder to a working local MVP. Follow the phases in strict order—do not start building the UI or API until **Phase 2 (PDF Ingestion)** produces clean, verified JSON.

---

## Project Folder Structure

Create this monorepo structure first. Place `GfG PYQ Book.pdf` inside `data/source/` (and keep `data/source/` gitignored).

```text
pyq-rag-practice/
├── AGENTS.md                        # Global rules for AI coding agents
├── MASTER_PLAN.md                   # This file (phase-wise roadmap)
├── .env.example                     # Template for environment variables
├── .gitignore
├── README.md
├── docs/
│   ├── 01_INGESTION_SPEC.md         # Agent spec for PDF parsing & ChromaDB indexing
│   ├── 02_BACKEND_RAG_SPEC.md       # Agent spec for FastAPI, Supabase & RAG
│   └── 03_FRONTEND_SPEC.md          # Agent spec for React + Vite + Tailwind UI
├── data/
│   ├── source/                      # Put "GfG PYQ Book.pdf" here (gitignored)
│   ├── processed/
│   │   ├── chapters/                # Raw column-sorted chapter .txt files
│   │   ├── pyq_corpus.json          # Final structured & audited PYQ dataset
│   │   └── catalog.json             # Extracted subjects/chapters/topics + counts
│   └── chroma_data/                 # Persistent ChromaDB vector store (gitignored)
├── scripts/
│   ├── 01_extract_chapters.py       # PyMuPDF 2-column extractor & chapter splitter
│   ├── 02_structure_chapters.py     # Offline Gemini Flash -> canonical JSON
│   ├── 03_audit_corpus.py           # Completeness & visual-dependency audit
│   └── 04_build_index.py            # Sentence Transformers -> ChromaDB + catalog.json
├── backend/
│   ├── requirements.txt
│   ├── app/
│   │   ├── main.py                  # FastAPI entrypoint, CORS, startup lifecycle
│   │   ├── api/
│   │   │   └── routes/
│   │   │       ├── health.py
│   │   │       ├── catalog.py
│   │   │       ├── practice.py      # /api/practice/preview
│   │   │       ├── sessions.py      # /api/sessions/*
│   │   │       └── progress.py      # /api/progress/*
│   │   ├── core/
│   │   │   ├── config.py            # Pydantic Settings (.env loader)
│   │   │   ├── security.py          # Supabase JWT verification dependency
│   │   │   └── errors.py            # Standard error responses
│   │   ├── schemas/
│   │   │   ├── catalog.py
│   │   │   ├── practice.py
│   │   │   ├── session.py
│   │   │   └── progress.py
│   │   ├── services/
│   │   │   ├── catalog_service.py
│   │   │   ├── session_service.py   # In-memory transient session store + TTL
│   │   │   └── scoring_service.py
│   │   ├── rag/
│   │   │   ├── embeddings.py        # Local Sentence Transformers wrapper
│   │   │   ├── retriever.py         # Hybrid ChromaDB + BM25/keyword retrieval
│   │   │   ├── generator.py         # Parallel per-topic batch MCQ generation
│   │   │   ├── validator.py         # Deterministic JSON/MCQ validation
│   │   │   └── providers/
│   │   │       ├── base.py          # Abstract LLMProvider interface
│   │   │       └── gemini.py        # Gemini implementation
│   │   └── db/
│   │       └── supabase_client.py
│   └── tests/
└── frontend/
    ├── package.json
    ├── vite.config.ts
    ├── tailwind.config.js
    └── src/
        ├── main.tsx
        ├── App.tsx                  # React Router setup
        ├── lib/
        │   ├── supabase.ts          # Supabase Auth client (anon key only)
        │   └── api.ts               # Typed FastAPI client (attaches Bearer JWT)
        ├── types/
        │   └── api.ts
        ├── components/
        │   ├── Layout.tsx
        │   ├── ProtectedRoute.tsx
        │   └── QuestionCard.tsx
        └── pages/
            ├── LoginPage.tsx
            ├── RegisterPage.tsx
            ├── ResetPasswordPage.tsx
            ├── DashboardPage.tsx
            ├── SetupPage.tsx
            ├── PreviewPage.tsx
            ├── GeneratingPage.tsx
            ├── PracticeSessionPage.tsx
            ├── TestSessionPage.tsx
            ├── ResultsPage.tsx
            └── HistoryPage.tsx
```

---

## Step-by-Step Phase-Wise Plan

### Phase 0: Workspace & Accounts Setup (Day 1)
1. Create the folder structure above and initialize Git (`git init`).
2. Copy `GfG PYQ Book.pdf` into `data/source/GfG PYQ Book.pdf`.
3. Create a free **Supabase** project and grab:
   - `SUPABASE_URL`
   - `SUPABASE_ANON_KEY` (for frontend)
   - `SUPABASE_SERVICE_ROLE_KEY` and `SUPABASE_JWT_SECRET` (for backend only)
4. Get a **Gemini API Key** (`GEMINI_API_KEY`) from Google AI Studio.
5. Set up Python 3.11+ virtual environment in `backend/` and Node 20+ in `frontend/`.

### Phase 1: PDF Ingestion & Vector Index (Days 2–4)
*Hand `docs/01_INGESTION_SPEC.md` to your coding agent.*
1. Run `01_extract_chapters.py` to test 2-column extraction on **2 sample chapters first**:
   - `C PROGRAMMING -> 1. DATA TYPE AND OPERATOR`
   - `DATA STRUCTURE -> 3. STACK & QUEUE`
2. Run `02_structure_chapters.py` on those 2 chapters and manually inspect the JSON output.
3. Once clean, run Stages 1–3 across the full 775-page PDF.
4. Run `03_audit_corpus.py` to verify question counts and flag diagram-dependent questions (`has_visual_dependency: true`).
5. Run `04_build_index.py` to generate local embeddings, persist ChromaDB in `data/chroma_data/`, and export `data/processed/catalog.json`.
- **Exit Condition:** You can run a smoke test query for `"Stack"` and get relevant, non-visual PYQ records back from ChromaDB.

### Phase 2: Supabase Schema & Auth (Day 5)
*Hand `docs/02_BACKEND_RAG_SPEC.md` (Section 1) to your coding agent.*
1. Run the SQL migration in Supabase to create `profiles`, `practice_sessions`, and `session_topic_stats`.
2. Enable Row Level Security (RLS) on all student-owned tables.
3. Verify JWT validation works in FastAPI (`GET /api/health` and a protected test route).

### Phase 3: Backend RAG & Session APIs (Days 6–9)
*Hand `docs/02_BACKEND_RAG_SPEC.md` (Sections 2–5) to your coding agent.*
1. Implement `GET /api/catalog` and `POST /api/practice/preview` (with equal topic allocation and insufficient-reference checks).
2. Implement hybrid retrieval (`ChromaDB` semantic + `BM25` keyword) filtered by subject/chapter/topic and `has_visual_dependency == False`.
3. Implement `LLMProvider` base class + `GeminiProvider` with `"explanation"` placed **before** `"correct_option"` in the JSON schema.
4. Implement parallel per-topic generation (`asyncio.gather`) + deterministic validation + in-memory transient session store.
5. Implement `/api/sessions/*` (generate, get, answer, complete, abandon) and `/api/progress/*` (summary, history).
- **Exit Condition:** Full end-to-end API flow works via Swagger UI (`/docs`) or `pytest`.

### Phase 4: React Frontend (Days 10–13)
*Hand `docs/03_FRONTEND_SPEC.md` to your coding agent.*
1. Build Auth screens (Register, Login, Password Reset) connected to Supabase Auth.
2. Build Dashboard + History pages.
3. Build Setup (multi-select subjects/topics, quantity, mode) -> Configuration Preview -> Staged Generation screen.
4. Build Practice Mode (immediate feedback) and Test Mode (feedback after submit, no timer) + Results screen.
- **Exit Condition:** A student can register, configure a 10-question set across 2 topics, complete it, and see updated stats on the dashboard.

### Phase 5: Integration Testing & MVP Acceptance (Days 14–15)
1. Test failure states (insufficient references, malformed LLM response, abandoned session cleanup).
2. Verify data isolation (Student A cannot access Student B's sessions or history).
3. Verify zero original PYQ text ever appears in any API response or UI screen.