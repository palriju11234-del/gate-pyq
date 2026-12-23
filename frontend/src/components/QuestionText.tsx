import type { ReactNode } from "react";

interface TextBlock {
  kind: "text" | "code";
  content: string;
  lang?: string;
}

function parseBlocks(input: string): TextBlock[] {
  const blocks: TextBlock[] = [];
  const fenceRegex = /```([a-zA-Z0-9_+-]*)\n?([\s\S]*?)```/g;
  let lastIndex = 0;
  let match: RegExpExecArray | null = fenceRegex.exec(input);

  while (match !== null) {
    if (match.index > lastIndex) {
      blocks.push({ kind: "text", content: input.slice(lastIndex, match.index) });
    }
    blocks.push({
      kind: "code",
      lang: match[1] || undefined,
      content: match[2].replace(/\n$/, ""),
    });
    lastIndex = fenceRegex.lastIndex;
    match = fenceRegex.exec(input);
  }

  if (lastIndex < input.length) {
    blocks.push({ kind: "text", content: input.slice(lastIndex) });
  }
  return blocks;
}

function renderInlineCode(text: string): ReactNode[] {
  const parts = text.split(/(`[^`]+`)/g);
  return parts.map((part, idx) => {
    if (part.startsWith("`") && part.endsWith("`") && part.length > 2) {
      return (
        <code
          key={idx}
          className="px-1.5 py-0.5 rounded bg-gray-100 border border-gray-200 text-[0.9em] text-ink font-mono"
        >
          {part.slice(1, -1)}
        </code>
      );
    }
    return <span key={idx}>{part}</span>;
  });
}

export function QuestionText({
  text,
  className = "",
}: {
  text: string;
  className?: string;
}) {
  const blocks = parseBlocks(text);

  return (
    <div className={`space-y-3 leading-relaxed ${className}`}>
      {blocks.map((block, idx) => {
        if (block.kind === "code") {
          return (
            <pre
              key={idx}
              className="overflow-x-auto rounded-lg bg-slate-900 text-slate-100 px-4 py-3 text-sm leading-6 border border-slate-800"
            >
              <code className="font-mono">{block.content}</code>
            </pre>
          );
        }

        const paragraphs = block.content.split(/\n{2,}/);
        return (
          <div key={idx} className="space-y-2">
            {paragraphs.map((para, pIdx) => {
              const trimmed = para.trim();
              if (!trimmed) return null;
              return (
                <p key={pIdx} className="whitespace-pre-wrap break-words">
                  {renderInlineCode(trimmed)}
                </p>
              );
            })}
          </div>
        );
      })}
    </div>
  );
}
