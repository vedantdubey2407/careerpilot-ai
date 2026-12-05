"use client";

import * as React from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { FileText, BriefcaseBusiness } from "lucide-react";

import { cn } from "@/lib/utils";
import type { Source } from "@/types/assistant";

/** Assistant answer: markdown (no raw HTML) with [S#] citations linked to the sources listed below it. */
export function Answer({
  text,
  sources,
  citations,
  messageId,
  streaming,
}: {
  text: string;
  sources: Source[];
  citations: string[];
  messageId: string;
  streaming?: boolean;
}) {
  const [active, setActive] = React.useState<string | null>(null);
  const linked = text.replace(/\[S(\d+)\]/g, (_, n) => `[S${n}](#cite-S${n})`);
  const cited = sources.filter((s) => citations.includes(s.id));
  return (
    <div className="min-w-0">
      <div
        className={cn(
          "prose-answer max-w-[70ch] space-y-3 leading-relaxed",
          "[&_h2]:mt-4 [&_h2]:font-sans [&_h2]:text-base [&_h2]:font-semibold [&_h3]:font-sans [&_h3]:text-sm [&_h3]:font-semibold",
          "[&_ul]:list-disc [&_ul]:space-y-1 [&_ul]:pl-5 [&_ol]:list-decimal [&_ol]:space-y-1 [&_ol]:pl-5",
          "[&_strong]:font-semibold [&_code]:rounded [&_code]:bg-muted [&_code]:px-1 [&_code]:text-[0.9em]",
          "[&_table]:w-full [&_table]:text-sm [&_td]:border-t [&_td]:py-1 [&_td]:pr-3 [&_th]:pr-3 [&_th]:text-left",
        )}
      >
        <ReactMarkdown
          remarkPlugins={[remarkGfm]}
          components={{
            a: ({ href, children }) => {
              if (href?.startsWith("#cite-")) {
                const id = href.slice(6);
                const known = sources.some((s) => s.id === id);
                return (
                  <button
                    type="button"
                    onClick={() => {
                      setActive(id);
                      document
                        .getElementById(`${messageId}-${id}`)
                        ?.scrollIntoView({ block: "nearest", behavior: "smooth" });
                    }}
                    className={cn(
                      "tabular mx-0.5 inline-flex h-5 items-center rounded-sm px-1 align-baseline text-[0.72rem] font-semibold",
                      known ? "bg-primary/12 text-primary hover:bg-primary/20" : "bg-muted text-muted-foreground",
                    )}
                    aria-label={`Source ${id}`}
                  >
                    {children}
                  </button>
                );
              }
              const external = href?.startsWith("http");
              return (
                <a
                  href={href}
                  className="text-primary underline-offset-4 hover:underline"
                  {...(external ? { target: "_blank", rel: "noopener noreferrer" } : {})}
                >
                  {children}
                </a>
              );
            },
          }}
        >
          {linked}
        </ReactMarkdown>
        {streaming && (
          <span className="inline-block h-4 w-1.5 animate-pulse bg-foreground/60 align-middle" aria-hidden />
        )}
      </div>

      {cited.length > 0 && (
        <div className="mt-4">
          <h4 className="mb-1.5 text-xs text-muted-foreground">From your documents</h4>
          <ol className="space-y-1.5">
            {cited.map((s) => {
              const Icon = s.source_type === "job" ? BriefcaseBusiness : FileText;
              return (
                <li
                  key={s.id}
                  id={`${messageId}-${s.id}`}
                  className={cn(
                    "rounded-md border px-3 py-2 text-sm transition-colors",
                    active === s.id ? "border-primary bg-primary/5" : "border-border",
                  )}
                >
                  <details>
                    <summary className="flex cursor-pointer items-center gap-2">
                      <span className="tabular rounded-sm bg-primary/12 px-1 text-[0.72rem] font-semibold text-primary">
                        {s.id}
                      </span>
                      <Icon className="size-3.5 shrink-0 text-muted-foreground" aria-hidden />
                      <span className="truncate">{s.title}</span>
                    </summary>
                    <p className="mt-2 whitespace-pre-line text-muted-foreground">{s.snippet}</p>
                  </details>
                </li>
              );
            })}
          </ol>
        </div>
      )}
    </div>
  );
}
