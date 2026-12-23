# Specification 03 — React + Vite + TypeScript Frontend

## 1. Visual Design System
- **Theme:** Minimal academic — clean white/off-white background (`#FAFAFA`), crisp borders (`#E5E7EB`), dark slate typography (`#111827`), muted indigo/blue primary accent (`#2563EB`).
- **Typography:** High-legibility sans-serif (`Inter`) for UI/questions; monospace (`JetBrains Mono` or system mono) for C code blocks and formulas.
- **Distraction-free:** No gamification badges, no streaks, no leaderboards, no clutter.

---

## 2. Routing & Auth (`src/App.tsx`, `src/lib/supabase.ts`)
- Use `@supabase/supabase-js` with `VITE_SUPABASE_URL` and `VITE_SUPABASE_ANON_KEY`.
- **Public routes:** `/login`, `/register`, `/reset-password`.
- **Protected routes (wrap in `ProtectedRoute`):**
  - `/` -> `DashboardPage`
  - `/setup` -> `SetupPage`
  - `/preview` -> `PreviewPage`
  - `/generating` -> `GeneratingPage`
  - `/session/practice/:id` -> `PracticeSessionPage`
  - `/session/test/:id` -> `TestSessionPage`
  - `/results/:id` -> `ResultsPage`
  - `/history` -> `HistoryPage`
- Attach `Authorization: Bearer <session.access_token>` automatically in `src/lib/api.ts`.

---

## 3. Page-by-Page Behavior

### `DashboardPage` (`/`)
- Calls `GET /api/progress/summary`.
- Displays 4 clean stat cards: **Questions Practised**, **Completed Sessions**, **Accuracy %**, **Correct / Incorrect**.
- Displays **Recent Activity** table (Date, Topics, Count, Mode, Score).
- Primary CTA button: **Start New Practice Set** (`/setup`).

### `SetupPage` (`/setup`)
- Calls `GET /api/catalog`.
- Flexible multi-select accordion/list grouped by **Subject -> Topics**.
- Show a subtle disabled state or warning badge if a topic has `< 2` eligible references.
- Question count selector: Presets `10`, `20`, `30` + Custom input (`1` to `30`).
- Mode selector: **Practice Mode** (instant feedback) vs **Test Mode** (feedback after submit).
- CTA: **Review Configuration** -> calls `POST /api/practice/preview` and navigates to `/preview`.

### `PreviewPage` (`/preview`)
- Shows selected subjects/topics, exact per-topic question allocation, total count, selected mode, and note: *"Difficulty automatically matched to GATE PYQ references."*
- If the preview API reports insufficient references for any topic, show a clear inline alert and disable **Generate Set**.
- CTA: **Generate Practice Set** -> navigates to `/generating`.

### `GeneratingPage` (`/generating`)
- Calls `POST /api/sessions/generate`.
- Shows staged progress indicators so the 10–25s wait feels responsive:
  1. *Retrieving GATE PYQ references...*
  2. *Generating novel MCQs...*
  3. *Validating question format...*
- On success: redirects to `/session/practice/:id` or `/session/test/:id`.
- On failure: shows a clear error banner with a manual **Try Again** button and **Back to Setup** link (no auto-retry).

### `PracticeSessionPage` (`/session/practice/:id`)
- Displays one question at a time in generated order (no shuffling).
- Student selects an option (`A/B/C/D`) and clicks **Check Answer** -> calls `POST /api/sessions/{id}/answer`.
- Immediately highlights correct/incorrect option and renders the concise explanation.
- **Next Question** button advances; on the last question, **Finish & Save Session** calls `POST /api/sessions/{id}/complete` and navigates to `/results/:id`.
- Include an **Abandon Session** button (with confirmation modal) that calls `POST /api/sessions/{id}/abandon` and returns to `/`.

### `TestSessionPage` (`/session/test/:id`)
- Simple exam-style interface with **no countdown timer**.
- Displays one question at a time with **Previous / Next** navigation.
- Selecting an option calls `POST /api/sessions/{id}/answer` (no correctness or explanation revealed).
- **Submit Test** button calls `POST /api/sessions/{id}/complete` and navigates to `/results/:id`.

### `ResultsPage` (`/results/:id`)
- Receives the completed results payload via router state (since generated questions are transient and cleared on completion).
- Shows final score, accuracy %, and a full review list of every question with the student's answer, correct option, and concise explanation.
- Actions: **Generate Fresh Set (Same Topics)** or **Back to Dashboard**.