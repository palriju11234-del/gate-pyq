import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { ConfirmModal } from "../components/ConfirmModal";
import { QuestionText } from "../components/QuestionText";
import { api } from "../lib/api";
import {
  OPTION_KEYS,
  type GenerateSessionResponse,
  type OptionKey,
  type PracticeAnswerResponse,
  type PublicQuestion,
  type SessionMode,
  type TopicSelection,
} from "../types/api";

interface SessionRouteState {
  session?: GenerateSessionResponse;
  sourceConfig?: {
    topics: TopicSelection[];
    quantity: number;
    mode: SessionMode;
  };
}

export function PracticeSessionPage() {
  const { id } = useParams<{ id: string }>();
  const location = useLocation();
  const navigate = useNavigate();
  const routeState = location.state as SessionRouteState | null;

  const [questions, setQuestions] = useState<PublicQuestion[]>(
    routeState?.session?.questions ?? []
  );
  const [loading, setLoading] = useState(!routeState?.session);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [currentIndex, setCurrentIndex] = useState(0);
  const [selectedDraft, setSelectedDraft] = useState<Record<number, OptionKey>>({});
  const [checkedMap, setCheckedMap] = useState<Record<number, PracticeAnswerResponse>>({});

  const [checking, setChecking] = useState(false);
  const [completing, setCompleting] = useState(false);
  const [abandonOpen, setAbandonOpen] = useState(false);
  const [abandoning, setAbandoning] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  useEffect(() => {
    if (!id || routeState?.session) return;
    let active = true;
    setLoading(true);
    setLoadError(null);

    void api
      .getSession(id)
      .then((data) => {
        if (!active) return;
        if (data.mode === "test") {
          navigate(`/session/test/${id}`, { replace: true });
          return;
        }
        setQuestions(data.questions);
        const restored: Record<number, OptionKey> = {};
        for (const [k, v] of Object.entries(data.user_answers)) {
          restored[Number(k)] = v;
        }
        setSelectedDraft(restored);
      })
      .catch((err: unknown) => {
        if (!active) return;
        setLoadError(
          err instanceof Error
            ? err.message
            : "This session could not be loaded or has expired."
        );
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [id, routeState?.session, navigate]);

  if (loading) {
    return (
      <div className="max-w-3xl mx-auto bg-white border border-line rounded-xl p-8 text-center text-sm text-gray-500">
        Loading practice session…
      </div>
    );
  }

  if (loadError || !id || questions.length === 0) {
    return (
      <div className="max-w-lg mx-auto bg-white border border-line rounded-xl p-6 space-y-4 text-center">
        <h1 className="text-lg font-semibold text-ink">Session unavailable</h1>
        <p className="text-sm text-gray-500">
          {loadError || "No questions were found for this session."}
        </p>
        <Link
          to="/"
          className="inline-block rounded-lg bg-accent px-4 py-2 text-sm font-medium text-white hover:bg-accent-hover"
        >
          Start New Practice Set
        </Link>
      </div>
    );
  }

  const question = questions[currentIndex];
  const checked = checkedMap[question.index];
  const selected = selectedDraft[question.index];
  const isLast = currentIndex === questions.length - 1;
  const checkedCount = Object.keys(checkedMap).length;

  const handleSelectOption = (option: OptionKey) => {
    if (checked) return;
    setActionError(null);
    setSelectedDraft((prev) => ({ ...prev, [question.index]: option }));
  };

  const handleCheckAnswer = async () => {
    if (!selected || checked) return;
    setChecking(true);
    setActionError(null);
    try {
      const res = await api.submitAnswer(id, {
        question_index: question.index,
        selected_option: selected,
      });
      if (res.mode === "practice") {
        setCheckedMap((prev) => ({ ...prev, [question.index]: res }));
      }
    } catch (err: unknown) {
      setActionError(
        err instanceof Error ? err.message : "Failed to submit answer."
      );
    } finally {
      setChecking(false);
    }
  };

  const handleComplete = async () => {
    setCompleting(true);
    setActionError(null);
    try {
      const results = await api.completeSession(id);
      navigate(`/results/${id}`, {
        replace: true,
        state: {
          results,
          sourceConfig: routeState?.sourceConfig,
        },
      });
    } catch (err: unknown) {
      setActionError(
        err instanceof Error ? err.message : "Failed to complete session."
      );
    } finally {
      setCompleting(false);
    }
  };

  const handleAbandon = async () => {
    setAbandoning(true);
    try {
      await api.abandonSession(id);
      navigate("/", { replace: true });
    } catch (err: unknown) {
      setActionError(
        err instanceof Error ? err.message : "Failed to abandon session."
      );
      setAbandonOpen(false);
    } finally {
      setAbandoning(false);
    }
  };

  return (
    <div className="max-w-3xl mx-auto space-y-5">
      {/* Progress bar & header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="space-y-0.5">
          <div className="text-xs font-medium uppercase tracking-wide text-gray-500">
            Practice Mode · Question {currentIndex + 1} of {questions.length}
          </div>
          <div className="text-xs text-gray-500">
            {checkedCount} of {questions.length} answered
          </div>
        </div>
        <button
          type="button"
          onClick={() => setAbandonOpen(true)}
          className="text-xs font-medium text-gray-500 hover:text-red-600 transition-colors"
        >
          Abandon Session
        </button>
      </div>

      <div className="h-1.5 w-full rounded-full bg-gray-200 overflow-hidden">
        <div
          className="h-full bg-accent transition-all duration-200"
          style={{
            width: `${((currentIndex + 1) / questions.length) * 100}%`,
          }}
        />
      </div>

      {/* Question card */}
      <article className="bg-white border border-line rounded-xl p-5 sm:p-7 space-y-6">
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className="rounded-md bg-gray-100 px-2 py-0.5 font-medium text-gray-700">
            {question.subject}
          </span>
          <span className="rounded-md bg-accent-soft px-2 py-0.5 font-medium text-accent">
            {question.topic}
          </span>
          <span className="ml-auto text-gray-400">Single-correct MCQ</span>
        </div>

        <QuestionText
          text={question.question}
          className="text-[15px] sm:text-base text-ink"
        />

        <div className="space-y-2.5">
          {OPTION_KEYS.map((key) => {
            const isSelected = selected === key;
            const isCorrectOption = checked?.correct_option === key;
            const isWrongSelected =
              checked !== undefined && isSelected && !checked.is_correct;

            let cardStyle =
              "border-line bg-white hover:bg-gray-50 text-ink";
            if (isCorrectOption) {
              cardStyle =
                "border-emerald-500 bg-emerald-50 text-emerald-950";
            } else if (isWrongSelected) {
              cardStyle = "border-red-400 bg-red-50 text-red-950";
            } else if (isSelected) {
              cardStyle = "border-accent bg-accent-soft/70 text-ink";
            }

            return (
              <button
                key={key}
                type="button"
                disabled={checked !== undefined}
                onClick={() => handleSelectOption(key)}
                className={`w-full text-left rounded-lg border px-4 py-3 flex items-start gap-3 transition-colors disabled:cursor-default ${cardStyle}`}
              >
                <span
                  className={`mt-0.5 shrink-0 h-6 w-6 rounded-full border text-xs font-semibold flex items-center justify-center ${
                    isCorrectOption
                      ? "border-emerald-600 bg-emerald-600 text-white"
                      : isWrongSelected
                        ? "border-red-500 bg-red-500 text-white"
                        : isSelected
                          ? "border-accent bg-accent text-white"
                          : "border-gray-300 text-gray-600"
                  }`}
                >
                  {key}
                </span>
                <span className="text-sm leading-relaxed break-words">
                  {question.options[key]}
                </span>
              </button>
            );
          })}
        </div>

        {actionError && (
          <div className="rounded-lg border border-red-200 bg-red-50 px-3.5 py-2.5 text-sm text-red-700">
            {actionError}
          </div>
        )}

        {/* Instant feedback & explanation */}
        {checked && (
          <div
            className={`rounded-xl border p-4 space-y-2 ${
              checked.is_correct
                ? "border-emerald-200 bg-emerald-50/70"
                : "border-red-200 bg-red-50/70"
            }`}
          >
            <div className="flex flex-wrap items-center gap-2 text-sm font-semibold">
              <span
                className={
                  checked.is_correct ? "text-emerald-800" : "text-red-800"
                }
              >
                {checked.is_correct ? "Correct" : "Incorrect"}
              </span>
              <span className="text-xs font-normal text-gray-600">
                Correct option: <strong>{checked.correct_option}</strong>
              </span>
            </div>
            <QuestionText
              text={checked.explanation}
              className="text-sm text-gray-800"
            />
          </div>
        )}

        {/* Actions */}
        <div className="pt-2 flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-t border-line">
          <div className="flex items-center gap-2">
            {!checked && (
              <button
                type="button"
                disabled={!selected || checking}
                onClick={() => void handleCheckAnswer()}
                className="rounded-lg bg-accent px-4 py-2.5 text-sm font-medium text-white hover:bg-accent-hover disabled:opacity-50 transition-colors"
              >
                {checking ? "Checking…" : "Check Answer"}
              </button>
            )}
          </div>

          <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2">
            {!isLast ? (
              <button
                type="button"
                onClick={() => {
                  setActionError(null);
                  setCurrentIndex((prev) => Math.min(prev + 1, questions.length - 1));
                }}
                className={`rounded-lg px-4 py-2.5 text-sm font-medium transition-colors ${
                  checked
                    ? "bg-accent text-white hover:bg-accent-hover"
                    : "border border-line bg-white text-gray-700 hover:bg-gray-50"
                }`}
              >
                Next Question →
              </button>
            ) : (
              <button
                type="button"
                disabled={completing}
                onClick={() => void handleComplete()}
                className="rounded-lg bg-accent px-5 py-2.5 text-sm font-medium text-white hover:bg-accent-hover disabled:opacity-50 transition-colors"
              >
                {completing ? "Saving…" : "Complete Session"}
              </button>
            )}
            {!isLast && (
              <button
                type="button"
                disabled={completing}
                onClick={() => void handleComplete()}
                className="rounded-lg border border-line bg-white px-3.5 py-2.5 text-sm font-medium text-gray-600 hover:bg-gray-50 disabled:opacity-50 transition-colors"
              >
                {completing ? "Saving…" : "Finish Early"}
              </button>
            )}
          </div>
        </div>
      </article>

      <ConfirmModal
        open={abandonOpen}
        title="Abandon this session?"
        message="Your generated questions and answers will be discarded and nothing will be saved to your progress history."
        confirmLabel="Abandon Session"
        destructive
        busy={abandoning}
        onConfirm={() => void handleAbandon()}
        onCancel={() => setAbandonOpen(false)}
      />
    </div>
  );
}
