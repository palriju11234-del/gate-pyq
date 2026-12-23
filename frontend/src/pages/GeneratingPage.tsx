import { useCallback, useEffect, useRef, useState } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { api } from "../lib/api";
import type { GenerationConfigState } from "../types/api";

const STAGES = [
  "Retrieving GATE PYQ references…",
  "Generating novel MCQs…",
  "Validating question format…",
] as const;

export function GeneratingPage() {
  const location = useLocation();
  const navigate = useNavigate();
  const state = location.state as GenerationConfigState | null;

  const startedRef = useRef(false);
  const [stageIndex, setStageIndex] = useState(0);
  const [error, setError] = useState<string | null>(null);

  const runGeneration = useCallback(async (config: GenerationConfigState) => {
    setError(null);
    setStageIndex(0);

    const t1 = window.setTimeout(() => setStageIndex(1), 2000);
    const t2 = window.setTimeout(() => setStageIndex(2), 7500);

    try {
      const response = await api.generateSession({
        topics: config.topics,
        quantity: config.quantity,
        mode: config.mode,
      });
      navigate(`/session/${response.mode}/${response.session_id}`, {
        replace: true,
        state: {
          session: response,
          sourceConfig: {
            topics: config.topics,
            quantity: config.quantity,
            mode: config.mode,
          },
        },
      });
    } catch (err: unknown) {
      setError(
        err instanceof Error
          ? err.message
          : "Generation failed. Please try again."
      );
    } finally {
      window.clearTimeout(t1);
      window.clearTimeout(t2);
    }
  }, [navigate]);

  useEffect(() => {
    if (!state || startedRef.current) return;
    startedRef.current = true;
    void runGeneration(state);
  }, [state, runGeneration]);

  if (!state) {
    return <Navigate to="/" replace />;
  }

  return (
    <div className="max-w-lg mx-auto py-12">
      <div className="bg-white border border-line rounded-xl p-6 sm:p-8 space-y-6">
        {error ? (
          <div className="space-y-4">
            <div className="space-y-1">
              <h1 className="text-lg font-semibold text-ink">
                Could not generate practice set
              </h1>
              <p className="text-sm text-gray-500">
                No partial session was created. Review the error and retry
                manually.
              </p>
            </div>
            <div className="rounded-lg border border-red-200 bg-red-50 px-3.5 py-2.5 text-sm text-red-700 break-words">
              {error}
            </div>
            <div className="flex flex-col sm:flex-row gap-2.5">
              <button
                type="button"
                onClick={() => void runGeneration(state)}
                className="flex-1 rounded-lg bg-accent px-4 py-2.5 text-sm font-medium text-white hover:bg-accent-hover transition-colors"
              >
                Try Again
              </button>
              <Link
                to="/"
                state={{
                  topics: state.topics,
                  quantity: state.quantity,
                  mode: state.mode,
                }}
                className="flex-1 text-center rounded-lg border border-line bg-white px-4 py-2.5 text-sm font-medium text-gray-700 hover:bg-gray-50 transition-colors"
              >
                Back to Setup
              </Link>
            </div>
          </div>
        ) : (
          <div className="space-y-6">
            <div className="flex items-center gap-3">
              <div
                className="h-5 w-5 rounded-full border-2 border-accent border-t-transparent animate-spin shrink-0"
                aria-hidden="true"
              />
              <div>
                <h1 className="text-base font-semibold text-ink">
                  Preparing your {state.quantity}-question set
                </h1>
                <p className="text-xs text-gray-500">
                  This typically takes 10–25 seconds across parallel topic calls.
                </p>
              </div>
            </div>

            <ol className="space-y-2.5">
              {STAGES.map((label, idx) => {
                const done = idx < stageIndex;
                const current = idx === stageIndex;
                return (
                  <li
                    key={label}
                    className={`flex items-center gap-2.5 text-sm ${
                      done
                        ? "text-emerald-700"
                        : current
                          ? "text-ink font-medium"
                          : "text-gray-400"
                    }`}
                  >
                    <span className="w-4 text-center text-xs">
                      {done ? "✓" : current ? "•" : "○"}
                    </span>
                    <span>{label}</span>
                  </li>
                );
              })}
            </ol>
          </div>
        )}
      </div>
    </div>
  );
}
