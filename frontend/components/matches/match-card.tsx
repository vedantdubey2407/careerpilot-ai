"use client";

import * as React from "react";
import Link from "next/link";
import { ChevronDown, ExternalLink } from "lucide-react";

import { JobBadges, JobFacts } from "@/components/jobs/job-meta";
import { FeedbackActions } from "@/components/matches/feedback-actions";
import { MatchBreakdown } from "@/components/matches/match-breakdown";
import { band, ScoreBar } from "@/components/matches/score-bar";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";
import type { Recommendation } from "@/types/recommendations";

export function MatchCard({ rec }: { rec: Recommendation }) {
  const [open, setOpen] = React.useState(false);
  const { job, explanation: e } = rec;
  const b = band(rec.score);
  return (
    <article className="grid gap-x-6 gap-y-3 border-b py-6 first:pt-0 sm:grid-cols-[5.5rem_minmax(0,1fr)]">
      <div className="flex items-baseline gap-2 sm:block">
        <p
          className="tabular font-display text-5xl leading-none font-semibold"
          aria-label={`Match score ${Math.round(rec.score)} out of 100`}
        >
          {Math.round(rec.score)}
        </p>
        <p className={cn("text-sm font-medium sm:mt-1", b.tone)}>{b.word} match</p>
      </div>

      <div className="grid min-w-0 gap-3">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <h3 className="font-sans text-lg font-semibold">
              <Link href={`/jobs/${job.id}`} className="hover:text-primary hover:underline">
                {job.title}
              </Link>
            </h3>
            <p className="text-sm">{job.company}</p>
          </div>
          <a
            href={job.url}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex shrink-0 items-center gap-1 text-sm text-primary hover:underline"
          >
            {job.is_demo ? "View sample posting" : "Original posting"} <ExternalLink className="size-3.5" aria-hidden />
            <span className="sr-only">(opens on {job.attribution})</span>
          </a>
        </div>
        <JobFacts job={job} />
        <JobBadges job={job} />

        <p className="max-w-[70ch]">{e.summary}</p>
        <ScoreBar components={rec.components} score={rec.score} weighted={rec.weighted_score} className="max-w-xl" />
        {rec.caps_applied.map((c) => (
          <p key={c.rule} className="-mt-1 text-sm text-rust">
            Capped at {c.cap}: {c.reason}
          </p>
        ))}

        {(e.skills_matched.length > 0 || e.skills_missing_required.length > 0) && (
          <div className="flex flex-wrap items-center gap-1.5 text-sm">
            {e.skills_matched.slice(0, 8).map((s) => (
              <Badge key={s} variant="matched">
                {s}
              </Badge>
            ))}
            {e.skills_missing_required.slice(0, 5).map((s) => (
              <Badge key={s} variant="missing" title="Required by the posting, not on your profile">
                {s}
              </Badge>
            ))}
          </div>
        )}

        <div className="flex flex-wrap items-center justify-between gap-3">
          <FeedbackActions jobId={job.id} current={rec.feedback} />
          <button
            type="button"
            onClick={() => setOpen((o) => !o)}
            aria-expanded={open}
            aria-controls={`calc-${rec.id}`}
            className="inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground"
          >
            How this score was calculated
            <ChevronDown className={cn("size-3.5 transition-transform", open && "rotate-180")} aria-hidden />
          </button>
        </div>
        <div id={`calc-${rec.id}`} hidden={!open}>
          {open && <MatchBreakdown rec={rec} open={open} />}
        </div>
      </div>
    </article>
  );
}
