-- Supabase PostgreSQL Schema & Row Level Security (RLS)
-- Run this SQL in the Supabase SQL Editor.

-- 1. Student Profiles
create table if not exists public.profiles (
  user_id uuid primary key references auth.users(id) on delete cascade,
  display_name text not null,
  created_at timestamptz not null default now()
);

-- 2. Completed Practice Sessions (durable summary only; NO generated question text)
create table if not exists public.practice_sessions (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  mode text not null check (mode in ('practice', 'test')),
  total_questions int not null check (total_questions > 0),
  correct_count int not null check (correct_count >= 0),
  incorrect_count int not null check (incorrect_count >= 0),
  accuracy numeric(5,2) not null check (accuracy >= 0 and accuracy <= 100),
  selected_topics jsonb not null,
  completed_at timestamptz not null default now()
);

-- 3. Per-Topic Stats per Completed Session
create table if not exists public.session_topic_stats (
  id uuid primary key default gen_random_uuid(),
  session_id uuid not null references public.practice_sessions(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  subject text not null,
  topic text not null,
  questions_attempted int not null check (questions_attempted >= 0),
  correct_count int not null check (correct_count >= 0),
  accuracy numeric(5,2) not null check (accuracy >= 0 and accuracy <= 100)
);

-- 4. Serverless-Safe Transient Active Sessions (deleted on complete/abandon/expiry)
create table if not exists public.active_sessions (
  id uuid primary key,
  user_id uuid not null references auth.users(id) on delete cascade,
  payload jsonb not null,
  created_at timestamptz not null default now(),
  expires_at timestamptz not null
);

-- Helpful indexes for progress summary, history, and session expiry queries
create index if not exists idx_practice_sessions_user_completed
  on public.practice_sessions (user_id, completed_at desc);

create index if not exists idx_session_topic_stats_user_session
  on public.session_topic_stats (user_id, session_id);

create index if not exists idx_active_sessions_user_expires
  on public.active_sessions (user_id, expires_at);

-- Enable Row Level Security (RLS)
alter table public.profiles enable row level security;
alter table public.practice_sessions enable row level security;
alter table public.session_topic_stats enable row level security;
alter table public.active_sessions enable row level security;

-- RLS Policies: students can only read/write their own rows
drop policy if exists "Users manage own profile" on public.profiles;
create policy "Users manage own profile" on public.profiles
  for all
  using (auth.uid() = user_id)
  with check (auth.uid() = user_id);

drop policy if exists "Users manage own sessions" on public.practice_sessions;
create policy "Users manage own sessions" on public.practice_sessions
  for all
  using (auth.uid() = user_id)
  with check (auth.uid() = user_id);

drop policy if exists "Users manage own topic stats" on public.session_topic_stats;
create policy "Users manage own topic stats" on public.session_topic_stats
  for all
  using (auth.uid() = user_id)
  with check (auth.uid() = user_id);

drop policy if exists "Users manage own active sessions" on public.active_sessions;
create policy "Users manage own active sessions" on public.active_sessions
  for all
  using (auth.uid() = user_id)
  with check (auth.uid() = user_id);

-- Explicit service_role grant for backend serverless session management
grant all on table public.active_sessions to service_role;
