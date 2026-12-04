import { Badge } from "@/components/ui/badge";
import { formatSalary, relativeDate } from "@/lib/format";
import { humanize } from "@/lib/utils";
import type { JobCard } from "@/types/jobs";

const LEVEL: Record<string, string> = {
  internship: "Internship level",
  entry: "Entry level",
  mid: "Mid level",
  senior: "Senior",
  lead: "Lead",
};

export function JobBadges({ job }: { job: JobCard }) {
  return (
    <div className="flex flex-wrap gap-1.5">
      {job.is_demo && <Badge variant="signal">Sample, not a real job</Badge>}
      {job.work_mode !== "unknown" && <Badge variant="secondary">{humanize(job.work_mode)}</Badge>}
      {job.employment_type !== "unknown" && <Badge variant="secondary">{humanize(job.employment_type)}</Badge>}
      {LEVEL[job.experience_level] && <Badge variant="outline">{LEVEL[job.experience_level]}</Badge>}
      {job.min_years != null && (
        <Badge variant="outline">
          {job.max_years != null ? `${job.min_years}–${job.max_years}` : `${job.min_years}+`} yrs
        </Badge>
      )}
    </div>
  );
}

export function JobFacts({ job }: { job: JobCard }) {
  const salary = formatSalary(job.salary);
  const posted = relativeDate(job.posted_at);
  return (
    <dl className="flex flex-wrap gap-x-5 gap-y-1 text-sm text-muted-foreground">
      {job.location && (
        <div>
          <dt className="sr-only">Location</dt>
          <dd>{job.location}</dd>
        </div>
      )}
      {salary && (
        <div>
          <dt className="sr-only">Salary</dt>
          <dd className="text-foreground">
            {salary}
            {job.salary?.is_estimated && (
              <span className="text-muted-foreground"> (estimate by {job.attribution})</span>
            )}
          </dd>
        </div>
      )}
      <div>
        <dt className="sr-only">Posted</dt>
        <dd>{posted ? `Posted ${posted}` : `Found ${relativeDate(job.retrieved_at)}`}</dd>
      </div>
      <div>
        <dt className="sr-only">Source</dt>
        <dd>via {job.attribution}</dd>
      </div>
    </dl>
  );
}

export function SkillOverlapRow({ job, limit = 6 }: { job: JobCard; limit?: number }) {
  const o = job.overlap;
  if (!o) {
    if (!job.required_skills.length) return null;
    return (
      <div className="flex flex-wrap items-center gap-1.5 text-sm">
        <span className="text-muted-foreground">Asks for</span>
        {job.required_skills.slice(0, limit).map((s) => (
          <Badge key={s} variant="outline">
            {s}
          </Badge>
        ))}
      </div>
    );
  }
  const total = o.required_matched.length + o.required_not_in_profile.length;
  if (!total) return null;
  return (
    <div className="flex flex-wrap items-center gap-1.5 text-sm">
      <span className="mr-1">
        <span className="tabular font-display text-lg font-semibold">{o.required_matched.length}</span>
        <span className="text-muted-foreground"> of {total} required skills on your profile</span>
      </span>
      {o.required_matched.slice(0, limit).map((s) => (
        <Badge key={s} variant="matched">
          {s}
        </Badge>
      ))}
      {o.required_not_in_profile.slice(0, Math.max(0, limit - o.required_matched.length)).map((s) => (
        <Badge key={s} variant="missing" title="Not on your resume or profile">
          {s}
        </Badge>
      ))}
    </div>
  );
}
