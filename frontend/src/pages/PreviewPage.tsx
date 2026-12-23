import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import type { GenerationConfigState } from "../types/api";

export function PreviewPage() {
  const location = useLocation();
  const navigate = useNavigate();
  const state = location.state as GenerationConfigState | null;

  if (!state) {
    return <Navigate to="/" replace />;
  }

  const { preview, mode, topics, quantity } = state;

  return (
    <div className="max-w-2xl mx-auto space-y-6">
      <div className="space-y-1">
        <Link
          to="/"
          state={{ topics, mode, quantity }}
          className="text-xs font-medium text-gray-500 hover:text-ink"
        >
          ← Back to Setup
        </Link>
        <h1 className="text-2xl font-semibold tracking-tight text-ink">
          Review Practice Set
        </h1>
        <p className="text-sm text-gray-500">{preview.difficulty_note}</p>
      </div>

      <div className="grid grid-cols-3 gap-3">
        <div className="bg-white border border-line rounded-xl p-4">
          <div className="text-xs text-gray-500">Total Questions</div>
          <div className="mt-1 text-xl font-semibold text-ink">
            {preview.total_questions}
          </div>
        </div>
        <div className="bg-white border border-line rounded-xl p-4">
          <div className="text-xs text-gray-500">Selected Topics</div>
          <div className="mt-1 text-xl font-semibold text-ink">
            {preview.allocations.length}
          </div>
        </div>
        <div className="bg-white border border-line rounded-xl p-4">
          <div className="text-xs text-gray-500">Mode</div>
          <div className="mt-1 text-xl font-semibold text-ink capitalize">
            {mode}
          </div>
        </div>
      </div>

      {!preview.can_generate && (
        <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900 space-y-1">
          <div className="font-medium">Insufficient reference coverage</div>
          <p className="text-xs text-amber-800">
            Remove these topics or select chapters with at least 2 eligible
            references before generating: {preview.insufficient_topics.join(", ")}.
          </p>
        </div>
      )}

      <div className="bg-white border border-line rounded-xl overflow-hidden">
        <div className="px-4 py-3 border-b border-line text-xs font-medium uppercase tracking-wide text-gray-500">
          Per-Topic Allocation
        </div>
        <ul className="divide-y divide-line">
          {preview.allocations.map((alloc) => (
            <li
              key={`${alloc.subject}::${alloc.topic}`}
              className="px-4 py-3.5 flex items-start justify-between gap-4"
            >
              <div className="min-w-0 space-y-0.5">
                <div className="text-sm font-medium text-ink break-words">
                  {alloc.topic}
                </div>
                <div className="text-xs text-gray-500">
                  {alloc.subject} · {alloc.eligible_reference_count} eligible ref
                  {alloc.eligible_reference_count === 1 ? "" : "s"}
                </div>
                {alloc.warning && (
                  <div className="text-xs text-amber-700 pt-0.5">
                    {alloc.warning}
                  </div>
                )}
              </div>
              <span
                className={`shrink-0 rounded-full px-2.5 py-1 text-xs font-semibold ${
                  alloc.sufficient
                    ? "bg-accent-soft text-accent"
                    : "bg-amber-100 text-amber-800"
                }`}
              >
                {alloc.allocated_count} Q
              </span>
            </li>
          ))}
        </ul>
      </div>

      <div className="flex flex-col-reverse sm:flex-row sm:justify-end gap-3">
        <Link
          to="/"
          state={{ topics, mode, quantity }}
          className="px-4 py-2.5 text-center rounded-lg border border-line bg-white text-sm font-medium text-gray-700 hover:bg-gray-50 transition-colors"
        >
          Modify Selection
        </Link>
        <button
          type="button"
          disabled={!preview.can_generate}
          onClick={() => navigate("/generating", { state })}
          className="px-5 py-2.5 rounded-lg bg-accent text-sm font-medium text-white hover:bg-accent-hover disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
        >
          Generate Practice Set
        </button>
      </div>
    </div>
  );
}
