import { useEffect, useMemo, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { api } from "../lib/api";
import {
  MAX_QUESTION_COUNT,
  MIN_ELIGIBLE_REFERENCES,
  QUESTION_PRESETS,
  type CatalogResponse,
  type GenerationConfigState,
  type SessionMode,
  type TopicSelection,
} from "../types/api";

function topicKey(subject: string, topic: string): string {
  return `${subject}::${topic}`;
}

export function SetupPage() {
  const navigate = useNavigate();
  const location = useLocation();
  const initialTopics =
    (location.state as { topics?: TopicSelection[]; mode?: SessionMode; quantity?: number } | null)
      ?.topics ?? [];
  const initialMode =
    (location.state as { mode?: SessionMode } | null)?.mode ?? "practice";
  const initialQuantity =
    (location.state as { quantity?: number } | null)?.quantity ?? 10;

  const [catalog, setCatalog] = useState<CatalogResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [search, setSearch] = useState("");
  const [openSubjects, setOpenSubjects] = useState<Set<string>>(() => new Set());
  const [selectedMap, setSelectedMap] = useState<Map<string, TopicSelection>>(() => {
    const map = new Map<string, TopicSelection>();
    for (const item of initialTopics) {
      map.set(topicKey(item.subject, item.topic), item);
    }
    return map;
  });

  const [quantity, setQuantity] = useState<number>(
    Math.min(Math.max(initialQuantity, 1), MAX_QUESTION_COUNT)
  );
  const [customInput, setCustomInput] = useState<string>(String(initialQuantity));
  const [mode, setMode] = useState<SessionMode>(initialMode);

  const [previewing, setPreviewing] = useState(false);
  const [previewError, setPreviewError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setLoadError(null);

    void api
      .getCatalog()
      .then((data) => {
        if (!active) return;
        setCatalog(data);
        if (data.subjects.length > 0) {
          setOpenSubjects(new Set([data.subjects[0].subject]));
        }
      })
      .catch((err: unknown) => {
        if (!active) return;
        setLoadError(
          err instanceof Error ? err.message : "Failed to load topic catalog."
        );
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, []);

  const filteredSubjects = useMemo(() => {
    if (!catalog) return [];
    const q = search.trim().toLowerCase();
    if (!q) return catalog.subjects;
    return catalog.subjects
      .map((subj) => {
        const subjectMatch = subj.subject.toLowerCase().includes(q);
        const chapters = subjectMatch
          ? subj.chapters
          : subj.chapters.filter((ch) =>
              (ch.topic || ch.chapter).toLowerCase().includes(q)
            );
        return { ...subj, chapters };
      })
      .filter((subj) => subj.chapters.length > 0);
  }, [catalog, search]);

  const toggleSubjectAccordion = (subject: string) => {
    setOpenSubjects((prev) => {
      const next = new Set(prev);
      if (next.has(subject)) {
        next.delete(subject);
      } else {
        next.add(subject);
      }
      return next;
    });
  };

  const toggleTopic = (subject: string, topic: string) => {
    setPreviewError(null);
    const key = topicKey(subject, topic);
    setSelectedMap((prev) => {
      const next = new Map(prev);
      if (next.has(key)) {
        next.delete(key);
      } else {
        next.set(key, { subject, topic });
      }
      return next;
    });
  };

  const toggleAllInSubject = (subject: string, topics: string[]) => {
    setPreviewError(null);
    setSelectedMap((prev) => {
      const next = new Map(prev);
      const allSelected = topics.every((t) => next.has(topicKey(subject, t)));
      if (allSelected) {
        for (const t of topics) {
          next.delete(topicKey(subject, t));
        }
      } else {
        for (const t of topics) {
          next.set(topicKey(subject, t), { subject, topic: t });
        }
      }
      return next;
    });
  };

  const handlePresetClick = (preset: number) => {
    setQuantity(preset);
    setCustomInput(String(preset));
    setPreviewError(null);
  };

  const handleCustomChange = (raw: string) => {
    setCustomInput(raw);
    setPreviewError(null);
    const parsed = Number.parseInt(raw, 10);
    if (!Number.isNaN(parsed)) {
      setQuantity(Math.min(Math.max(parsed, 1), MAX_QUESTION_COUNT));
    }
  };

  const parsedCustom = Number.parseInt(customInput, 10);
  const quantityValid =
    !Number.isNaN(parsedCustom) &&
    parsedCustom >= 1 &&
    parsedCustom <= MAX_QUESTION_COUNT;

  const selectedTopics = useMemo(
    () => Array.from(selectedMap.values()),
    [selectedMap]
  );

  const handlePreview = async () => {
    if (selectedTopics.length === 0) {
      setPreviewError("Select at least one topic to continue.");
      return;
    }
    if (!quantityValid) {
      setPreviewError(`Enter a question count between 1 and ${MAX_QUESTION_COUNT}.`);
      return;
    }

    setPreviewing(true);
    setPreviewError(null);
    try {
      const preview = await api.previewPractice({
        topics: selectedTopics,
        quantity,
      });
      const state: GenerationConfigState = {
        topics: selectedTopics,
        quantity,
        mode,
        preview,
      };
      navigate("/preview", { state });
    } catch (err: unknown) {
      setPreviewError(
        err instanceof Error ? err.message : "Failed to preview practice set."
      );
    } finally {
      setPreviewing(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-2">
        <div className="space-y-1">
          <h1 className="text-2xl font-semibold tracking-tight text-ink">
            Configure Practice Set
          </h1>
          <p className="text-sm text-gray-500">
            Select topics from {catalog ? catalog.total_subjects : 13} subjects and{" "}
            {catalog ? catalog.total_chapters : 59} chapters to generate novel
            single-correct MCQs.
          </p>
        </div>
        {selectedTopics.length > 0 && (
          <button
            type="button"
            onClick={() => setSelectedMap(new Map())}
            className="text-xs font-medium text-gray-500 hover:text-ink self-start sm:self-auto"
          >
            Clear selection ({selectedTopics.length})
          </button>
        )}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 items-start">
        {/* Left: Subject/Chapter catalog selector */}
        <section className="lg:col-span-2 space-y-3">
          <div className="bg-white border border-line rounded-xl p-3">
            <input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search subjects or chapters…"
              className="w-full rounded-lg border border-line px-3 py-2 text-sm text-ink placeholder:text-gray-400 focus:outline-none focus:ring-2 focus:ring-accent/30 focus:border-accent"
            />
          </div>

          {loading ? (
            <div className="bg-white border border-line rounded-xl p-8 text-center text-sm text-gray-500">
              Loading subject catalog…
            </div>
          ) : loadError ? (
            <div className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700">
              {loadError}
            </div>
          ) : filteredSubjects.length === 0 ? (
            <div className="bg-white border border-line rounded-xl p-8 text-center text-sm text-gray-500">
              No subjects or chapters match “{search}”.
            </div>
          ) : (
            <div className="space-y-2.5">
              {filteredSubjects.map((subj) => {
                const isOpen =
                  search.trim().length > 0 || openSubjects.has(subj.subject);
                const topicNames = subj.chapters.map((c) => c.topic || c.chapter);
                const selectedInSubject = topicNames.filter((t) =>
                  selectedMap.has(topicKey(subj.subject, t))
                ).length;

                return (
                  <div
                    key={subj.subject_slug}
                    className="bg-white border border-line rounded-xl overflow-hidden"
                  >
                    <button
                      type="button"
                      onClick={() => toggleSubjectAccordion(subj.subject)}
                      className="w-full px-4 py-3.5 flex items-center justify-between gap-3 text-left hover:bg-gray-50 transition-colors"
                    >
                      <div className="min-w-0 flex items-center gap-2.5">
                        <span className="text-sm font-semibold text-ink truncate">
                          {subj.subject}
                        </span>
                        {selectedInSubject > 0 && (
                          <span className="shrink-0 rounded-full bg-accent-soft text-accent px-2 py-0.5 text-xs font-medium">
                            {selectedInSubject} selected
                          </span>
                        )}
                      </div>
                      <div className="shrink-0 flex items-center gap-3 text-xs text-gray-500">
                        <span>{subj.eligible_reference_count} refs</span>
                        <span aria-hidden="true">{isOpen ? "−" : "+"}</span>
                      </div>
                    </button>

                    {isOpen && (
                      <div className="border-t border-line px-4 py-3 space-y-2 bg-gray-50/40">
                        <div className="flex justify-end">
                          <button
                            type="button"
                            onClick={() =>
                              toggleAllInSubject(subj.subject, topicNames)
                            }
                            className="text-xs font-medium text-accent hover:text-accent-hover"
                          >
                            {selectedInSubject === topicNames.length
                              ? "Deselect all"
                              : "Select all"}
                          </button>
                        </div>

                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                          {subj.chapters.map((chapter) => {
                            const name = chapter.topic || chapter.chapter;
                            const key = topicKey(subj.subject, name);
                            const checked = selectedMap.has(key);
                            const lowRefs =
                              chapter.eligible_reference_count <
                              MIN_ELIGIBLE_REFERENCES;

                            return (
                              <label
                                key={chapter.chapter_slug}
                                className={`flex items-start justify-between gap-2 rounded-lg border px-3 py-2.5 cursor-pointer transition-colors ${
                                  checked
                                    ? "border-accent bg-accent-soft/60"
                                    : lowRefs
                                      ? "border-amber-200 bg-amber-50/50 hover:bg-amber-50"
                                      : "border-line bg-white hover:bg-gray-50"
                                }`}
                              >
                                <div className="flex items-start gap-2.5 min-w-0">
                                  <input
                                    type="checkbox"
                                    checked={checked}
                                    onChange={() =>
                                      toggleTopic(subj.subject, name)
                                    }
                                    className="mt-0.5 h-4 w-4 rounded border-gray-300 text-accent focus:ring-accent"
                                  />
                                  <span className="text-sm text-ink leading-snug break-words">
                                    {name}
                                  </span>
                                </div>
                                <span
                                  className={`shrink-0 text-xs px-1.5 py-0.5 rounded font-medium ${
                                    lowRefs
                                      ? "bg-amber-100 text-amber-800"
                                      : "bg-gray-100 text-gray-600"
                                  }`}
                                >
                                  {chapter.eligible_reference_count}
                                </span>
                              </label>
                            );
                          })}
                        </div>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </section>

        {/* Right: Sticky configuration panel */}
        <aside className="lg:sticky lg:top-20 bg-white border border-line rounded-xl p-5 space-y-5">
          <div className="space-y-1">
            <h2 className="text-sm font-semibold text-ink">Set Options</h2>
            <p className="text-xs text-gray-500">
              {selectedTopics.length === 0
                ? "No topics selected yet."
                : `${selectedTopics.length} topic${
                    selectedTopics.length === 1 ? "" : "s"
                  } selected`}
            </p>
          </div>

          <div className="space-y-2">
            <label className="block text-xs font-medium uppercase tracking-wide text-gray-500">
              Question Count (max {MAX_QUESTION_COUNT})
            </label>
            <div className="grid grid-cols-3 gap-2">
              {QUESTION_PRESETS.map((preset) => (
                <button
                  key={preset}
                  type="button"
                  onClick={() => handlePresetClick(preset)}
                  className={`py-2 rounded-lg border text-sm font-medium transition-colors ${
                    quantity === preset && customInput === String(preset)
                      ? "border-accent bg-accent-soft text-accent"
                      : "border-line text-gray-700 hover:bg-gray-50"
                  }`}
                >
                  {preset}
                </button>
              ))}
            </div>
            <div className="flex items-center gap-2 pt-1">
              <label htmlFor="custom-qty" className="text-xs text-gray-600">
                Custom:
              </label>
              <input
                id="custom-qty"
                type="number"
                min={1}
                max={MAX_QUESTION_COUNT}
                value={customInput}
                onChange={(e) => handleCustomChange(e.target.value)}
                className="w-24 rounded-lg border border-line px-2.5 py-1.5 text-sm text-ink focus:outline-none focus:ring-2 focus:ring-accent/30 focus:border-accent"
              />
              <span className="text-xs text-gray-400">
                1–{MAX_QUESTION_COUNT}
              </span>
            </div>
          </div>

          <div className="space-y-2">
            <span className="block text-xs font-medium uppercase tracking-wide text-gray-500">
              Mode
            </span>
            <div className="space-y-2">
              {(
                [
                  {
                    id: "practice",
                    title: "Practice Mode",
                    desc: "Instant answer check & explanation after each question.",
                  },
                  {
                    id: "test",
                    title: "Test Mode",
                    desc: "No timer. Answers and explanations revealed after submit.",
                  },
                ] as const
              ).map((option) => (
                <label
                  key={option.id}
                  className={`block rounded-lg border px-3 py-2.5 cursor-pointer transition-colors ${
                    mode === option.id
                      ? "border-accent bg-accent-soft/60"
                      : "border-line hover:bg-gray-50"
                  }`}
                >
                  <div className="flex items-start gap-2.5">
                    <input
                      type="radio"
                      name="mode"
                      value={option.id}
                      checked={mode === option.id}
                      onChange={() => setMode(option.id)}
                      className="mt-0.5 text-accent focus:ring-accent"
                    />
                    <div className="space-y-0.5">
                      <div className="text-sm font-medium text-ink">
                        {option.title}
                      </div>
                      <div className="text-xs text-gray-500 leading-snug">
                        {option.desc}
                      </div>
                    </div>
                  </div>
                </label>
              ))}
            </div>
          </div>

          {previewError && (
            <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
              {previewError}
            </div>
          )}

          <button
            type="button"
            disabled={previewing || selectedTopics.length === 0}
            onClick={() => void handlePreview()}
            className="w-full rounded-lg bg-accent px-4 py-2.5 text-sm font-medium text-white hover:bg-accent-hover disabled:opacity-50 transition-colors"
          >
            {previewing ? "Checking coverage…" : "Review Configuration"}
          </button>

          <p className="text-[11px] text-gray-400 leading-relaxed">
            Topics with fewer than {MIN_ELIGIBLE_REFERENCES} eligible references
            are highlighted and blocked during preview.
          </p>
        </aside>
      </div>
    </div>
  );
}
