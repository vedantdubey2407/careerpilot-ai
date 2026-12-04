"use client";

import { useJobSources } from "@/hooks/use-jobs";
import { relativeDate } from "@/lib/format";

export function SourcesPanel() {
  const { data } = useJobSources();
  if (!data) return null;
  const enabled = data.filter((s) => s.enabled);
  return (
    <section aria-labelledby="sources-heading" className="text-sm">
      <h2 id="sources-heading" className="text-xl font-semibold">
        Where these jobs come from
      </h2>
      {enabled.length === 0 ? (
        <p className="mt-2 text-muted-foreground">
          No job sources are connected on this server yet. An administrator can enable Remotive, Arbeitnow, Greenhouse
          or Lever boards, or add an Adzuna key (see the project&apos;s .env.example).
        </p>
      ) : (
        <ul className="mt-2 divide-y border-y">
          {enabled.map((s) => (
            <li key={s.source} className="grid gap-0.5 py-2.5">
              <div className="flex justify-between gap-3">
                <span className="font-medium">{s.attribution}</span>
                <span className="tabular text-muted-foreground">{s.active_jobs} open</span>
              </div>
              <span className="text-xs text-muted-foreground">
                {s.last_run
                  ? s.last_run.status === "failed"
                    ? `Last fetch failed ${relativeDate(s.last_run.started_at)}`
                    : `Updated ${relativeDate(s.last_run.finished_at ?? s.last_run.started_at)}`
                  : "Not fetched yet"}
              </span>
              <span className="text-xs text-muted-foreground">{s.terms}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
