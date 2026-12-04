"use client";

import Link from "next/link";
import { Bookmark, BookmarkCheck, ChevronDown, ExternalLink } from "lucide-react";
import { toast } from "sonner";

import { JobBadges, JobFacts, SkillOverlapRow } from "@/components/jobs/job-meta";
import { Button } from "@/components/ui/button";
import { useJobFeedback } from "@/hooks/use-recommendations";
import type { JobCard, SearchExplanation } from "@/types/jobs";

function Why({ e, semantic }: { e: SearchExplanation; semantic: boolean }) {
  return (
    <details className="group text-sm">
      <summary className="inline-flex cursor-pointer list-none items-center gap-1 text-muted-foreground hover:text-foreground [&::-webkit-details-marker]:hidden">
        Why this result
        <ChevronDown className="size-3.5 transition-transform group-open:rotate-180" aria-hidden />
      </summary>
      <dl className="mt-2 grid gap-1 rounded-md bg-muted/60 p-3 text-xs sm:grid-cols-2">
        <div>
          <dt className="inline text-muted-foreground">Keyword match: </dt>
          <dd className="inline">
            {e.keyword_rank ? `#${e.keyword_rank}` : "no matching words"}
            {e.matched_terms.length > 0 && ` (${e.matched_terms.join(", ")})`}
          </dd>
        </div>
        <div>
          <dt className="inline text-muted-foreground">{semantic ? "Meaning match" : "Similarity"}: </dt>
          <dd className="inline">
            {e.semantic_rank ? `#${e.semantic_rank}, similarity ${e.similarity?.toFixed(2)}` : "not in the top matches"}
          </dd>
        </div>
        <div className="sm:col-span-2">
          <dt className="inline text-muted-foreground">Combined score: </dt>
          <dd className="inline tabular">
            {e.score.toFixed(4)} = {e.keyword_contribution.toFixed(4)} keyword + {e.semantic_contribution.toFixed(4)}{" "}
            similarity
          </dd>
        </div>
      </dl>
    </details>
  );
}

function SaveButton({ job }: { job: JobCard }) {
  const fb = useJobFeedback();
  const saved = job.feedback === "saved";
  return (
    <Button
      size="sm"
      variant={saved ? "secondary" : "ghost"}
      aria-pressed={saved}
      disabled={fb.isPending}
      onClick={() =>
        fb.mutate(
          { jobId: job.id, feedback: saved ? null : "saved" },
          {
            onSuccess: () => toast(saved ? "Removed from saved" : "Saved to your matches"),
            onError: (e) => toast.error(e instanceof Error ? e.message : "Couldn't save that."),
          },
        )
      }
    >
      {saved ? <BookmarkCheck aria-hidden /> : <Bookmark aria-hidden />}
      {saved ? "Saved" : "Save"}
    </Button>
  );
}

export function JobResult({
  job,
  explanation,
  semantic,
}: {
  job: JobCard;
  explanation?: SearchExplanation;
  semantic: boolean;
}) {
  return (
    <article className="grid gap-3 border-b py-5 first:pt-0">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="font-sans text-lg font-semibold">
            <Link href={`/jobs/${job.id}`} className="hover:text-primary hover:underline">
              {job.title}
            </Link>
          </h3>
          <p className="text-sm">{job.company}</p>
        </div>
        <div className="flex shrink-0 items-center gap-3">
          {job.match_score != null && (
            <Link
              href="/recommendations"
              className="tabular text-sm text-muted-foreground hover:text-foreground"
              title="Your match score for this job"
            >
              Match{" "}
              <span className="font-display text-xl font-semibold text-foreground">{Math.round(job.match_score)}</span>
            </Link>
          )}
          <a
            href={job.url}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex shrink-0 items-center gap-1 text-sm text-primary hover:underline"
          >
            Original posting <ExternalLink className="size-3.5" aria-hidden />
            <span className="sr-only">(opens on {job.attribution})</span>
          </a>
        </div>
      </div>
      <JobFacts job={job} />
      <JobBadges job={job} />
      <SkillOverlapRow job={job} />
      <div className="flex flex-wrap items-center justify-between gap-2">
        {explanation && explanation.score > 0 ? <Why e={explanation} semantic={semantic} /> : <span />}
        <SaveButton job={job} />
      </div>
    </article>
  );
}
