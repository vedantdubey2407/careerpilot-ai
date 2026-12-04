"use client";

import Link from "next/link";
import { ChevronDown, ExternalLink } from "lucide-react";

import { JobBadges, JobFacts, SkillOverlapRow } from "@/components/jobs/job-meta";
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
      <JobFacts job={job} />
      <JobBadges job={job} />
      <SkillOverlapRow job={job} />
      {explanation && explanation.score > 0 && <Why e={explanation} semantic={semantic} />}
    </article>
  );
}
