import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import type {
  ProgressHistoryResponse,
  ProgressSummaryResponse,
  SessionSummaryItem,
} from "../types/api";

const PAGE_SIZE = 10;

function formatDate(iso: string): string {
  try {
    return new Date(iso).toLocaleDateString(undefined, {
      year: "numeric",
      month: "short",
      day: "numeric",
    });
  } catch {
    return iso;
  }
}

function summarizeTopics(session: SessionSummaryItem): string {
  const names = session.selected_topics
    .map((t) => t.topic || t.subject || "")
    .filter(Boolean);
  if (names.length === 0) return "—";
  if (names.length <= 2) return names.join(", ");
  return `${names.slice(0, 2).join(", ")} +${names.length - 2}`;
}

export function ProgressPage() {
  const [summary, setSummary] = useState<ProgressSummaryResponse | null>(null);
  const [history, setHistory] = useState<ProgressHistoryResponse | null>(null);
  const [offset, setOffset] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);

    void Promise.all([
      api.getProgressSummary(),
      api.getProgressHistory(PAGE_SIZE, offset),
    ])
      .then(([summaryData, historyData]) => {
        if (!active) return;
        setSummary(summaryData);
        setHistory(historyData);
      })
      .catch((err: unknown) => {
        if (!active) return;
        setError(
          err instanceof Error
            ? err.message
            : "Failed to load progress data."
        );
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [offset]);

  const topicBreakdown = useMemo(() => {
    if (!history) return [];
    const map = new Map<string, { subject: string; topic: string; count: number }>();
    for (const item of history.items) {
      for (const t of item.selected_topics) {
        const subject = t.subject || "Unknown";
        const topic = t.topic || subject;
        const key = `${subject}::${topic}`;
        const existing = map.get(key);
        const add = typeof t.allocated_count === "number" ? t.allocated_count : 0;
        if (existing) {
          existing.count += add;
        } else {
          map.set(key, { subject, topic, count: add });
        }
      }
    }
    return Array.from(map.values()).sort((a, b) => b.count - a.count);
  }, [history]);

  const hasPrev = offset > 0;
  const hasNext = history !== null && offset + PAGE_SIZE < history.total;

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-3">
        <div className="space-y-1">
          <h1 className="text-2xl font-semibold tracking-tight text-ink">
            Progress
          </h1>
          <p className="text-sm text-gray-500">
            Summary stats and history from your completed sessions.
          </p>
        </div>
        <Link
          to="/"
          className="rounded-lg bg-accent px-4 py-2 text-sm font-medium text-white hover:bg-accent-hover transition-colors self-start sm:self-auto"
        >
          Start New Practice Set
        </Link>
      </div>

      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          {error}
        </div>
      )}

      {loading && !summary ? (
        <div className="bg-white border border-line rounded-xl p-8 text-center text-sm text-gray-500">
          Loading progress…
        </div>
      ) : summary ? (
        <>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <div className="bg-white border border-line rounded-xl p-4">
              <div className="text-xs text-gray-500">Questions Practised</div>
              <div className="mt-1 text-2xl font-semibold text-ink">
                {summary.total_questions_practised}
              </div>
            </div>
            <div className="bg-white border border-line rounded-xl p-4">
              <div className="text-xs text-gray-500">Completed Sessions</div>
              <div className="mt-1 text-2xl font-semibold text-ink">
                {summary.completed_sessions}
              </div>
            </div>
            <div className="bg-white border border-line rounded-xl p-4">
              <div className="text-xs text-gray-500">Overall Accuracy</div>
              <div className="mt-1 text-2xl font-semibold text-accent">
                {summary.overall_accuracy.toFixed(1)}%
              </div>
            </div>
            <div className="bg-white border border-line rounded-xl p-4">
              <div className="text-xs text-gray-500">Correct / Incorrect</div>
              <div className="mt-1 text-2xl font-semibold text-ink">
                {summary.total_correct}{" "}
                <span className="text-gray-300 font-normal">/</span>{" "}
                <span className="text-red-600">{summary.total_incorrect}</span>
              </div>
            </div>
          </div>

          {topicBreakdown.length > 0 && (
            <section className="bg-white border border-line rounded-xl overflow-hidden">
              <div className="px-4 py-3 border-b border-line text-xs font-medium uppercase tracking-wide text-gray-500">
                Topics Practised (Current Page)
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-sm text-left">
                  <thead className="bg-gray-50 text-xs text-gray-500 border-b border-line">
                    <tr>
                      <th className="px-4 py-2.5 font-medium">Topic</th>
                      <th className="px-4 py-2.5 font-medium">Subject</th>
                      <th className="px-4 py-2.5 font-medium text-right">
                        Questions
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {topicBreakdown.map((row) => (
                      <tr key={`${row.subject}::${row.topic}`}>
                        <td className="px-4 py-2.5 font-medium text-ink">
                          {row.topic}
                        </td>
                        <td className="px-4 py-2.5 text-gray-500">
                          {row.subject}
                        </td>
                        <td className="px-4 py-2.5 text-right text-gray-700">
                          {row.count}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}

          <section className="bg-white border border-line rounded-xl overflow-hidden">
            <div className="px-4 py-3 border-b border-line flex items-center justify-between">
              <span className="text-xs font-medium uppercase tracking-wide text-gray-500">
                Past Sessions
              </span>
              {history && (
                <span className="text-xs text-gray-400">
                  {history.total} total
                </span>
              )}
            </div>

            {!history || history.items.length === 0 ? (
              <div className="p-8 text-center text-sm text-gray-500">
                No completed sessions yet. Start your first practice set!
              </div>
            ) : (
              <>
                <div className="overflow-x-auto">
                  <table className="w-full text-sm text-left">
                    <thead className="bg-gray-50 text-xs text-gray-500 border-b border-line">
                      <tr>
                        <th className="px-4 py-2.5 font-medium">Date</th>
                        <th className="px-4 py-2.5 font-medium">Topics</th>
                        <th className="px-4 py-2.5 font-medium">Mode</th>
                        <th className="px-4 py-2.5 font-medium text-right">
                          Score
                        </th>
                        <th className="px-4 py-2.5 font-medium text-right">
                          Accuracy
                        </th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-line">
                      {history.items.map((session) => (
                        <tr key={session.id}>
                          <td className="px-4 py-3 text-gray-600 whitespace-nowrap">
                            {formatDate(session.completed_at)}
                          </td>
                          <td className="px-4 py-3 text-ink font-medium">
                            {summarizeTopics(session)}
                          </td>
                          <td className="px-4 py-3 capitalize text-gray-600">
                            {session.mode}
                          </td>
                          <td className="px-4 py-3 text-right text-gray-700 whitespace-nowrap">
                            {session.correct_count} / {session.total_questions}
                          </td>
                          <td className="px-4 py-3 text-right font-medium text-ink whitespace-nowrap">
                            {session.accuracy.toFixed(1)}%
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                {(hasPrev || hasNext) && (
                  <div className="px-4 py-3 border-t border-line flex items-center justify-between text-sm">
                    <button
                      type="button"
                      disabled={!hasPrev || loading}
                      onClick={() =>
                        setOffset((prev) => Math.max(prev - PAGE_SIZE, 0))
                      }
                      className="rounded-md border border-line px-3 py-1.5 text-gray-700 hover:bg-gray-50 disabled:opacity-40"
                    >
                      Previous
                    </button>
                    <span className="text-xs text-gray-500">
                      Showing {offset + 1}–
                      {Math.min(offset + PAGE_SIZE, history.total)} of{" "}
                      {history.total}
                    </span>
                    <button
                      type="button"
                      disabled={!hasNext || loading}
                      onClick={() => setOffset((prev) => prev + PAGE_SIZE)}
                      className="rounded-md border border-line px-3 py-1.5 text-gray-700 hover:bg-gray-50 disabled:opacity-40"
                    >
                      Next
                    </button>
                  </div>
                )}
              </>
            )}
          </section>
        </>
      ) : null}
    </div>
  );
}
