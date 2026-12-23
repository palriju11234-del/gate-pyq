export type OptionKey = "A" | "B" | "C" | "D";
export type SessionMode = "practice" | "test";

export const OPTION_KEYS: readonly OptionKey[] = ["A", "B", "C", "D"];
export const MAX_QUESTION_COUNT = 25;
export const QUESTION_PRESETS: readonly number[] = [10, 20, 25];
export const MIN_ELIGIBLE_REFERENCES = 2;

export interface ChapterCatalog {
  chapter: string;
  topic: string;
  chapter_slug: string;
  total_questions: number;
  eligible_reference_count: number;
  visual_dependent_count: number;
}

export interface SubjectCatalog {
  subject: string;
  subject_slug: string;
  eligible_reference_count: number;
  chapters: ChapterCatalog[];
}

export interface CatalogResponse {
  total_subjects: number;
  total_chapters: number;
  total_questions: number;
  total_eligible_references: number;
  subjects: SubjectCatalog[];
}

export interface TopicSelection {
  subject: string;
  topic: string;
}

export interface PracticePreviewRequest {
  topics: TopicSelection[];
  quantity: number;
}

export interface TopicAllocation {
  subject: string;
  topic: string;
  allocated_count: number;
  eligible_reference_count: number;
  sufficient: boolean;
  warning: string | null;
}

export interface PracticePreviewResponse {
  total_questions: number;
  allocations: TopicAllocation[];
  can_generate: boolean;
  insufficient_topics: string[];
  difficulty_note: string;
}

export interface MCQOptions {
  A: string;
  B: string;
  C: string;
  D: string;
}

export interface PublicQuestion {
  index: number;
  subject: string;
  topic: string;
  question: string;
  options: MCQOptions;
}

export interface GenerateSessionRequest {
  topics: TopicSelection[];
  quantity: number;
  mode: SessionMode;
}

export interface GenerateSessionResponse {
  session_id: string;
  mode: SessionMode;
  total_questions: number;
  questions: PublicQuestion[];
}

export interface ActiveSessionResponse {
  session_id: string;
  mode: SessionMode;
  total_questions: number;
  created_at: string;
  user_answers: Record<string, OptionKey>;
  questions: PublicQuestion[];
}

export interface SubmitAnswerRequest {
  question_index: number;
  selected_option: OptionKey;
}

export interface PracticeAnswerResponse {
  mode: "practice";
  question_index: number;
  selected_option: OptionKey;
  is_correct: boolean;
  correct_option: OptionKey;
  explanation: string;
}

export interface TestAnswerResponse {
  mode: "test";
  recorded: boolean;
  question_index: number;
  selected_option: OptionKey;
}

export type SubmitAnswerResponse = PracticeAnswerResponse | TestAnswerResponse;

export interface ReviewedQuestion {
  index: number;
  subject: string;
  topic: string;
  question: string;
  options: MCQOptions;
  selected_option: OptionKey | null;
  correct_option: OptionKey;
  is_correct: boolean;
  explanation: string;
}

export interface TopicResultStat {
  subject: string;
  topic: string;
  questions_attempted: number;
  correct_count: number;
  accuracy: number;
}

export interface CompleteSessionResponse {
  session_id: string;
  saved_session_id: string | null;
  mode: SessionMode;
  total_questions: number;
  correct_count: number;
  incorrect_count: number;
  unanswered_count: number;
  accuracy: number;
  completed_at: string;
  topic_stats: TopicResultStat[];
  questions: ReviewedQuestion[];
}

export interface AbandonSessionResponse {
  session_id: string;
  abandoned: boolean;
}

export interface SelectedTopicSummary {
  subject?: string;
  topic?: string;
  allocated_count?: number;
}

export interface SessionSummaryItem {
  id: string;
  mode: SessionMode;
  total_questions: number;
  correct_count: number;
  incorrect_count: number;
  accuracy: number;
  selected_topics: SelectedTopicSummary[];
  completed_at: string;
}

export interface ProgressSummaryResponse {
  total_questions_practised: number;
  completed_sessions: number;
  total_correct: number;
  total_incorrect: number;
  overall_accuracy: number;
  recent_sessions: SessionSummaryItem[];
}

export interface ProgressHistoryResponse {
  items: SessionSummaryItem[];
  limit: number;
  offset: number;
  total: number;
}

export interface GenerationConfigState {
  topics: TopicSelection[];
  quantity: number;
  mode: SessionMode;
  preview: PracticePreviewResponse;
}
