"use client";

import * as React from "react";
import { Check, ChevronRight, CircleAlert, Loader2 } from "lucide-react";

import { cn } from "@/lib/utils";

export interface ToolStep {
  id: string;
  name: string;
  state: "running" | "done" | "failed";
  summary?: string;
}

export interface AgentStep {
  agent: string;
  label: string;
  state: "waiting" | "working" | "done" | "failed";
  tools: ToolStep[];
}

const TOOL_LABEL: Record<string, string> = {
  get_candidate_profile: "Read your profile",
  analyze_resume: "Scored your resume",
  improve_resume_section: "Drafted a rewrite",
  extract_skills: "Picked out skills",
  search_jobs: "Searched postings",
  fetch_job_details: "Opened a posting",
  verify_job_freshness: "Checked the posting is open",
  rank_job_opportunities: "Ranked your matches",
  explain_job_match: "Explained a match score",
  compare_candidate_skills: "Compared skills",
  prioritize_skill_gaps: "Ranked skill gaps",
  search_my_documents: "Searched your documents",
  get_remembered_preferences: "Checked remembered preferences",
  get_application_history: "Read your job list",
  save_job: "Asked to update your job list",
};

function Icon({ state }: { state: AgentStep["state"] | ToolStep["state"] }) {
  if (state === "done") return <Check className="size-3.5 text-moss" aria-hidden />;
  if (state === "failed") return <CircleAlert className="size-3.5 text-rust" aria-hidden />;
  if (state === "waiting")
    return <span className="size-3.5 rounded-full border border-muted-foreground/40" aria-hidden />;
  return <Loader2 className="size-3.5 animate-spin text-primary" aria-hidden />;
}

/** What the assistant did, step by step: specialists and the tools they used. Never its reasoning. */
export function WorkLog({ steps, status, finished }: { steps: AgentStep[]; status?: string; finished: boolean }) {
  const [open, setOpen] = React.useState(false);
  const tools = steps.reduce((n, s) => n + s.tools.length, 0);
  if (!steps.length && !status) return null;
  if (finished && !open) {
    if (!steps.length) return null;
    const failed = steps.filter((s) => s.state === "failed").length;
    return (
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="mb-2 inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground"
        aria-expanded={false}
      >
        <ChevronRight className="size-3.5" aria-hidden />
        {steps.map((s) => s.label.replace(" Agent", "")).join(", ")}: {tools} step{tools === 1 ? "" : "s"}
        {failed > 0 && <span className="text-rust"> · {failed} failed</span>}
      </button>
    );
  }
  return (
    <div className="mb-3 border-l-2 border-primary/30 pl-3 text-sm" aria-live="polite">
      {finished && (
        <button
          type="button"
          onClick={() => setOpen(false)}
          className="mb-1 text-xs text-muted-foreground hover:text-foreground"
          aria-expanded
        >
          Hide steps
        </button>
      )}
      <ol className="space-y-1.5">
        {steps.map((s) => (
          <li key={s.agent}>
            <div className="flex items-center gap-2">
              <Icon state={s.state} />
              <span className={cn(s.state === "waiting" && "text-muted-foreground")}>{s.label}</span>
            </div>
            {s.tools.length > 0 && (
              <ul className="mt-1 ml-5.5 space-y-0.5 text-muted-foreground">
                {s.tools.map((t) => (
                  <li key={t.id} className="flex items-center gap-2">
                    <Icon state={t.state} />
                    <span>
                      {TOOL_LABEL[t.name] ?? t.name}
                      {t.summary ? `: ${t.summary}` : ""}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </li>
        ))}
      </ol>
      {!finished && status && (
        <p className="mt-1.5 flex items-center gap-2 text-muted-foreground">
          <Loader2 className="size-3.5 animate-spin" aria-hidden />
          {status}
        </p>
      )}
    </div>
  );
}
