"use client";

import * as React from "react";
import { Info, Loader2, Search, SlidersHorizontal, X } from "lucide-react";

import { PageHeader } from "@/components/layout/app-shell";
import { EMPTY_CRITERIA, Filters } from "@/components/jobs/filters";
import { JobResult } from "@/components/jobs/job-result";
import { SourcesPanel } from "@/components/jobs/sources-panel";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useJobSearch, type SearchParams } from "@/hooks/use-jobs";
import { humanize } from "@/lib/utils";
import type { SearchCriteria } from "@/types/jobs";

const LEVEL_CHIP: Record<string, string> = {
  internship: "Internship level",
  entry: "Entry level",
  mid: "Mid level",
  senior: "Senior",
  lead: "Lead",
};

const EXAMPLES = [
  "Entry-level Python backend internships in Bangalore or remote India requiring FastAPI and SQL",
  "Remote machine learning engineer posted this week",
  "Frontend React developer in Pune",
];

function criteriaChips(
  c: SearchCriteria,
): { key: string; label: string; remove: (c: SearchCriteria) => SearchCriteria }[] {
  const chips: { key: string; label: string; remove: (c: SearchCriteria) => SearchCriteria }[] = [];
  c.locations.forEach((l) =>
    chips.push({ key: `loc-${l}`, label: l, remove: (x) => ({ ...x, locations: x.locations.filter((y) => y !== l) }) }),
  );
  if (c.remote_ok && c.locations.length)
    chips.push({ key: "remote_ok", label: "or remote there", remove: (x) => ({ ...x, remote_ok: false }) });
  c.work_modes.forEach((m) =>
    chips.push({
      key: `wm-${m}`,
      label: humanize(m),
      remove: (x) => ({ ...x, work_modes: x.work_modes.filter((y) => y !== m) }),
    }),
  );
  c.employment_types.forEach((m) =>
    chips.push({
      key: `et-${m}`,
      label: humanize(m),
      remove: (x) => ({ ...x, employment_types: x.employment_types.filter((y) => y !== m) }),
    }),
  );
  c.experience_levels
    .filter((m) => !(m === "internship" && c.employment_types.includes("internship")))
    .forEach((m) =>
      chips.push({
        key: `lv-${m}`,
        label: LEVEL_CHIP[m] ?? humanize(m),
        remove: (x) => ({ ...x, experience_levels: x.experience_levels.filter((y) => y !== m) }),
      }),
    );
  c.skills.forEach((s) =>
    chips.push({
      key: `sk-${s}`,
      label: `mentions ${s}`,
      remove: (x) => ({ ...x, skills: x.skills.filter((y) => y !== s) }),
    }),
  );
  if (c.posted_within_days)
    chips.push({
      key: "posted",
      label: `last ${c.posted_within_days} day${c.posted_within_days > 1 ? "s" : ""}`,
      remove: (x) => ({ ...x, posted_within_days: null }),
    });
  return chips;
}

export default function JobSearchPage() {
  const [draft, setDraft] = React.useState("");
  const [params, setParams] = React.useState<SearchParams>({ query: "", criteria: null, page: 1 });
  const [showFilters, setShowFilters] = React.useState(false);
  const search = useJobSearch(params);
  const data = search.data;
  const criteria = data?.criteria ?? EMPTY_CRITERIA;
  const chips = criteriaChips(criteria);

  const runQuery = (q: string) => {
    setDraft(q);
    setParams({ query: q, criteria: null, page: 1 });
  };
  const applyCriteria = (c: SearchCriteria) => setParams((p) => ({ query: p.query, criteria: c, page: 1 }));

  return (
    <>
      <PageHeader
        title="Job search"
        description="Describe the job you want in your own words. CareerPilot turns it into filters you can adjust, and searches by meaning as well as keywords."
      />
      <div className="px-6 py-8 lg:px-10">
        <form
          role="search"
          className="flex max-w-4xl gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            runQuery(draft.trim());
          }}
        >
          <div className="relative flex-1">
            <Search
              className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground"
              aria-hidden
            />
            <Input
              aria-label="Describe the job you're looking for"
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              placeholder="e.g. Python backend internship in Bangalore or remote"
              className="h-12 pl-9 text-base"
              maxLength={500}
            />
          </div>
          <Button type="submit" size="lg" className="h-12" disabled={search.isFetching}>
            {search.isFetching && <Loader2 className="animate-spin" aria-hidden />}
            Search
          </Button>
        </form>

        {!params.query && !params.criteria && (
          <div className="mt-3 flex flex-wrap gap-2 text-sm">
            <span className="text-muted-foreground">Try</span>
            {EXAMPLES.map((ex) => (
              <button
                key={ex}
                type="button"
                onClick={() => runQuery(ex)}
                className="text-primary underline-offset-4 hover:underline"
              >
                {ex}
              </button>
            ))}
          </div>
        )}

        {(chips.length > 0 || criteria.text) && (
          <div className="mt-4 flex max-w-4xl flex-wrap items-center gap-2" aria-label="Search criteria">
            {criteria.text && (
              <span className="text-sm text-muted-foreground">
                Matching <span className="font-medium text-foreground">“{criteria.text}”</span>
              </span>
            )}
            {chips.map((c) => (
              <span
                key={c.key}
                className="inline-flex items-center gap-1 rounded-md border bg-card py-0.5 pr-1 pl-2 text-sm"
              >
                {c.label}
                <button
                  type="button"
                  aria-label={`Remove ${c.label}`}
                  onClick={() => applyCriteria(c.remove(criteria))}
                  className="rounded p-0.5 text-muted-foreground hover:bg-muted hover:text-foreground"
                >
                  <X className="size-3" />
                </button>
              </span>
            ))}
          </div>
        )}

        <div className="mt-8 grid gap-10 xl:grid-cols-[16rem_minmax(0,1fr)_18rem]">
          <aside aria-label="Filters" className="xl:block">
            <Button
              variant="outline"
              size="sm"
              className="mb-4 xl:hidden"
              onClick={() => setShowFilters((s) => !s)}
              aria-expanded={showFilters}
            >
              <SlidersHorizontal /> Filters
            </Button>
            <div className={showFilters ? "block" : "hidden xl:block"}>
              <Filters value={criteria} onChange={applyCriteria} />
            </div>
          </aside>

          <section aria-labelledby="results-heading" aria-busy={search.isFetching} className="min-w-0">
            <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2">
              <h2 id="results-heading" className="text-2xl font-semibold">
                {data ? `${data.total} ${data.total === 1 ? "job" : "jobs"}` : "Jobs"}
              </h2>
              {data && data.query && (
                <span className="text-xs text-muted-foreground">
                  {data.mode_used === "hybrid"
                    ? `Keyword and meaning search combined (${Math.round(data.weights.keyword * 100)}/${Math.round(data.weights.semantic * 100)})`
                    : data.mode_used === "keyword"
                      ? "Keyword search"
                      : "Meaning search"}
                </span>
              )}
            </div>
            {data?.notes.map((n) => (
              <p key={n} className="mb-3 flex gap-2 text-sm text-muted-foreground">
                <Info className="mt-0.5 size-4 shrink-0" aria-hidden />
                {n}
              </p>
            ))}
            {search.isPending ? (
              <div className="space-y-4">
                {[0, 1, 2].map((i) => (
                  <Skeleton key={i} className="h-28" />
                ))}
              </div>
            ) : search.isError ? (
              <p role="alert" className="text-destructive">
                Search didn&apos;t work: {search.error.message}
              </p>
            ) : data && data.hits.length === 0 ? (
              <div className="rounded-lg border border-dashed p-6 text-sm">
                <p className="font-medium">No jobs match.</p>
                <p className="mt-1 text-muted-foreground">
                  {chips.length
                    ? "Try removing a filter above, or describing the role more broadly."
                    : "There are no open postings yet. See where jobs come from on the right."}
                </p>
              </div>
            ) : (
              <div>
                {data?.hits.map((h) => (
                  <JobResult
                    key={h.job.id}
                    job={h.job}
                    explanation={h.explanation}
                    semantic={!data.notes.some((n) => n.includes("lexical"))}
                  />
                ))}
                {data && data.total > data.page * data.page_size && (
                  <div className="flex justify-between pt-4">
                    <Button
                      variant="outline"
                      disabled={params.page === 1}
                      onClick={() =>
                        setParams((p) => ({ ...p, criteria: p.criteria ?? data.criteria, page: p.page - 1 }))
                      }
                    >
                      Previous
                    </Button>
                    <Button
                      variant="outline"
                      onClick={() =>
                        setParams((p) => ({ ...p, criteria: p.criteria ?? data.criteria, page: p.page + 1 }))
                      }
                    >
                      Next
                    </Button>
                  </div>
                )}
              </div>
            )}
          </section>

          <aside className="xl:border-l xl:pl-8">
            <SourcesPanel />
          </aside>
        </div>
      </div>
    </>
  );
}
