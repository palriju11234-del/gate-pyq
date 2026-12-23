import { Link, useLocation, useNavigate } from "react-router-dom";
import { QuestionText } from "../components/QuestionText";
import {
  OPTION_KEYS,
  type CompleteSessionResponse,
  type SessionMode,
  type TopicSelection,
} from "../types/api";

interface ResultsRouteState {
  results?: CompleteSessionResponse;
  sourceConfig?: {
    topics: TopicSelection[];
    quantity: number;
    mode: SessionMode;
  };
}

export function ResultsPage() {
  const location = useLocation();
  const navigate = useNavigate();
  const state = location.state as ResultsRouteState | null;
  const results = state?.results;

  if (!results) {
    return (
      <div className="max-w-lg mx-auto bg-white border border-line rounded-xl p-6 space-y-4 text-center">
        <h1 className="text-lg font-semibold text-ink">Results cleared</h1>
        <p className="text-sm text-gray-500">
          Generated questions are transient and only displayed right after
          completing a session. Your summary stats are saved in Progress.
        </p>
        <div className="flex flex-col sm:flex-row justify-center gap-2.5">
          <Link
            to="/progress"
            className="rounded-lg border border-line bg-white px-4 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50"
          >
            View Progress
          </Link>
          <Link
            to="/"
            className="rounded-lg bg-accent px-4 py-2 text-sm font-medium text-white hover:bg-accent-hover"
          >
            Practice Again
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div className="max-w-3xl mx-auto space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4">
        <div className="space-y-1">
          <div className="text-xs font-medium uppercase tracking-wide text-gray-500 capitalize">
            {results.mode} Session Complete
          </div>
          <h1 className="text-2xl font-semibold tracking-tight text-ink">
            Session Summary
          </h1>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link
            to="/progress"
            className="rounded-lg border border-line bg-white px-4 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50 transition-colors"
          >
            View Progress
          </Link>
          <button
            type="button"
            onClick={() =>
              navigate("/", {
                state: state?.sourceConfig,
              })
            }
            className="rounded-lg bg-accent px-4 py-2 text-sm font-medium text-white hover:bg-accent-hover transition-colors"
          >
            Practice Again
          </button>
        </div>
      </div>

      {/* Summary metric cards */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        <div className="bg-white border border-line rounded-xl p-4">
          <div className="text-xs text-gray-500">Score</div>
          <div className="mt-1 text-xl font-semibold text-ink">
            {results.correct_count} / {results.total_questions}
          </div>
        </div>
        <div className="bg-white border border-line rounded-xl p-4">
          <div className="text-xs text-gray-500">Accuracy</div>
          <div className="mt-1 text-xl font-semibold text-accent">
            {results.accuracy.toFixed(1)}%
          </div>
        </div>
        <div className="bg-white border border-line rounded-xl p-4">
          <div className="text-xs text-gray-500">Incorrect</div>
          <div className="mt-1 text-xl font-semibold text-red-600">
            {results.incorrect_count}
          </div>
        </div>
        <div className="bg-white border border-line rounded-xl p-4">
          <div className="text-xs text-gray-500">Unanswered</div>
          <div className="mt-1 text-xl font-semibold text-gray-600">
            {results.unanswered_count}
          </div>
        </div>
      </div>

      {/* Per-topic breakdown */}
      {results.topic_stats.length > 0 && (
        <section className="bg-white border border-line rounded-xl overflow-hidden">
          <div className="px-4 py-3 border-b border-line text-xs font-medium uppercase tracking-wide text-gray-500">
            Per-Topic Breakdown
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-sm text-left">
              <thead className="bg-gray-50 text-xs text-gray-500 border-b border-line">
                <tr>
                  <th className="px-4 py-2.5 font-medium">Topic</th>
                  <th className="px-4 py-2.5 font-medium">Subject</th>
                  <th className="px-4 py-2.5 font-medium text-right">
                    Attempted
                  </th>
                  <th className="px-4 py-2.5 font-medium text-right">
                    Correct
                  </th>
                  <th className="px-4 py-2.5 font-medium text-right">
                    Accuracy
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {results.topic_stats.map((stat) => (
                  <tr key={`${stat.subject}::${stat.topic}`}>
                    <td className="px-4 py-3 font-medium text-ink">
                      {stat.topic}
                    </td>
                    <td className="px-4 py-3 text-gray-500">{stat.subject}</td>
                    <td className="px-4 py-3 text-right text-gray-700">
                      {stat.questions_attempted}
                    </td>
                    <td className="px-4 py-3 text-right text-gray-700">
                      {stat.correct_count}
                    </td>
                    <td className="px-4 py-3 text-right font-medium text-ink">
                      {stat.accuracy.toFixed(1)}%
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {/* Question-by-question review */}
      <section className="space-y-4">
        <h2 className="text-sm font-semibold text-ink">Question Review</h2>
        {results.questions.map((item) => (
          <article
            key={item.index}
            className="bg-white border border-line rounded-xl p-5 space-y-4"
          >
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-semibold text-ink">
                  Q{item.index + 1}
                </span>
                <span className="rounded bg-gray-100 px-2 py-0.5 text-gray-600">
                  {item.topic}
                </span>
              </div>
              <span
                className={`rounded-full px-2.5 py-0.5 font-medium ${
                  item.is_correct
                    ? "bg-emerald-100 text-emerald-800"
                    : item.selected_option === null
                      ? "bg-gray-100 text-gray-600"
                      : "bg-red-100 text-red-700"
                }`}
              >
                {item.is_correct
                  ? "Correct"
                  : item.selected_option === null
                    ? "Unanswered"
                    : "Incorrect"}
              </span>
            </div>

            <QuestionText text={item.question} className="text-sm text-ink" />

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-sm">
              {OPTION_KEYS.map((key) => {
                const isCorrect = key === item.correct_option;
                const isWrongPick =
                  key === item.selected_option && !item.is_correct;
                return (
                  <div
                    key={key}
                    className={`rounded-lg border px-3 py-2 flex items-start gap-2 ${
                      isCorrect
                        ? "border-emerald-400 bg-emerald-50 text-emerald-950"
                        : isWrongPick
                          ? "border-red-300 bg-red-50 text-red-950"
                          : "border-line text-gray-700"
                    }`}
                  >
                    <span className="font-semibold shrink-0">{key}.</span>
                    <span className="break-words">{item.options[key]}</span>
                  </div>
                );
              })}
            </div>

            <div className="rounded-lg bg-gray-50 border border-line p-3.5 space-y-1">
              <div className="text-xs font-medium text-gray-600">
                Explanation (Correct option: {item.correct_option})
              </div>
              <QuestionText
                text={item.explanation}
                className="text-sm text-gray-800"
              />
            </div>
          </article>
        ))}
      </section>
    </div>
  );
}
