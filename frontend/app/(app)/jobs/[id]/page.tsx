"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft, ExternalLink } from "lucide-react";

import { JobBadges, JobFacts } from "@/components/jobs/job-meta";
import { FeedbackActions } from "@/components/matches/feedback-actions";
import { band } from "@/components/matches/score-bar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useJob } from "@/hooks/use-jobs";
import { relativeDate } from "@/lib/format";
import type { JobDetail } from "@/types/jobs";

function SkillBlock({
  title,
  matched,
  missing,
  plain,
}: {
  title: string;
  matched: string[];
  missing: string[];
  plain: string[];
}) {
  if (!matched.length && !missing.length && !plain.length) return null;
  return (
    <div>
      <h3 className="font-sans text-sm font-medium">{title}</h3>
      <div className="mt-2 flex flex-wrap gap-1.5">
        {matched.map((s) => (
          <Badge key={s} variant="matched" title="On your profile">
            {s}
          </Badge>
        ))}
        {missing.map((s) => (
          <Badge key={s} variant="missing" title="Not on your resume or profile">
            {s}
          </Badge>
        ))}
        {plain.map((s) => (
          <Badge key={s} variant="outline">
            {s}
          </Badge>
        ))}
      </div>
    </div>
  );
}

function Skills({ job }: { job: JobDetail }) {
  const o = job.overlap;
  return (
    <section aria-labelledby="skills-h" className="space-y-4">
      <h2 id="skills-h" className="text-2xl font-semibold">
        Skills this posting asks for
      </h2>
      {o ? (
        <p className="text-sm text-muted-foreground">
          Green: on your profile. Red: not on your resume or profile, which doesn&apos;t mean you don&apos;t have it.
        </p>
      ) : (
        <p className="text-sm text-muted-foreground">Upload your resume to see which of these are on your profile.</p>
      )}
      <SkillBlock
        title="Required"
        matched={o?.required_matched ?? []}
        missing={o?.required_not_in_profile ?? []}
        plain={o ? [] : job.required_skills}
      />
      <SkillBlock
        title="Nice to have"
        matched={o?.preferred_matched ?? []}
        missing={o?.preferred_not_in_profile ?? []}
        plain={o ? [] : job.preferred_skills}
      />
      <SkillBlock title="Also mentioned" matched={[]} missing={[]} plain={job.mentioned_skills} />
      {o && (o.required_not_in_profile.length > 0 || o.preferred_not_in_profile.length > 0) && (
        <div className="flex flex-wrap gap-2">
          <Button asChild size="sm" variant="outline">
            <Link href={`/skills?job=${job.id}`}>Rank these gaps</Link>
          </Button>
          <Button asChild size="sm" variant="ghost">
            <Link href={`/roadmap?new=1&job=${job.id}`}>Plan for this posting</Link>
          </Button>
        </div>
      )}
      {job.description_is_snippet && (
        <p className="text-xs text-muted-foreground">
          {job.attribution} only provides part of the description, so some skills may be missing here. Open the original
          posting for the full list.
        </p>
      )}
    </section>
  );
}

export default function JobDetailPage() {
  const { id } = useParams<{ id: string }>();
  const { data: job, isPending, isError, error } = useJob(id);

  return (
    <div className="px-6 py-8 lg:px-10">
      <Button asChild variant="ghost" size="sm" className="-ml-3 mb-4">
        <Link href="/jobs">
          <ArrowLeft /> Back to search
        </Link>
      </Button>
      {isPending ? (
        <div className="space-y-4">
          <Skeleton className="h-10 w-2/3" />
          <Skeleton className="h-64" />
        </div>
      ) : isError ? (
        <p role="alert" className="text-destructive">
          {error.message}
        </p>
      ) : job ? (
        <div className="grid gap-12 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
          <article className="min-w-0 space-y-8">
            <header className="space-y-3 border-b pb-6">
              {!job.is_active && (
                <p className="rounded-md bg-rust/10 px-3 py-2 text-sm text-rust">
                  This posting is no longer listed by {job.attribution}
                  {job.expires_at ? ` (removed ${relativeDate(job.expires_at)})` : ""}.
                </p>
              )}
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div className="min-w-0">
                  <h1 className="text-4xl font-semibold">{job.title}</h1>
                  <p className="text-lg">{job.company}</p>
                </div>
                {job.match_score != null && (
                  <Link href="/recommendations" className="text-right hover:text-primary">
                    <span className="tabular block font-display text-5xl leading-none font-semibold">
                      {Math.round(job.match_score)}
                    </span>
                    <span className="text-sm text-muted-foreground">{band(job.match_score).word} match</span>
                  </Link>
                )}
              </div>
              <JobFacts job={job} />
              <JobBadges job={job} />
              <div className="flex flex-wrap gap-2 pt-2">
                <Button asChild>
                  <a href={job.url} target="_blank" rel="noopener noreferrer">
                    {job.is_demo ? "View sample posting" : `View original posting on ${job.attribution}`}{" "}
                    <ExternalLink aria-hidden />
                  </a>
                </Button>
              </div>
              <FeedbackActions jobId={job.id} current={job.feedback} className="pt-1" />
            </header>
            <Skills job={job} />
            <section aria-labelledby="desc-h">
              <h2 id="desc-h" className="text-2xl font-semibold">
                Description
              </h2>
              <div className="mt-3 max-w-[75ch] text-[15px] leading-relaxed whitespace-pre-line">{job.description}</div>
            </section>
          </article>
          <aside className="space-y-8">
            <section aria-labelledby="similar-h">
              <h2 id="similar-h" className="text-xl font-semibold">
                Similar postings
              </h2>
              {job.similar.length === 0 ? (
                <p className="mt-2 text-sm text-muted-foreground">None found yet.</p>
              ) : (
                <ul className="mt-2 divide-y border-y">
                  {job.similar.map(([j]) => (
                    <li key={j.id} className="py-3">
                      <Link href={`/jobs/${j.id}`} className="font-medium hover:text-primary hover:underline">
                        {j.title}
                      </Link>
                      <p className="text-sm text-muted-foreground">
                        {j.company}
                        {j.location ? `, ${j.location}` : ""}
                      </p>
                    </li>
                  ))}
                </ul>
              )}
            </section>
            <p className="text-xs text-muted-foreground">
              Retrieved {relativeDate(job.retrieved_at)} from {job.attribution}. CareerPilot doesn&apos;t edit postings;
              details can change on the original site.
            </p>
          </aside>
        </div>
      ) : null}
    </div>
  );
}
