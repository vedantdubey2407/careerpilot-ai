"use client";

import { Skeleton } from "@/components/ui/skeleton";
import { useMarket } from "@/hooks/use-career";
import { formatDate } from "@/lib/format";
import { cn } from "@/lib/utils";

const MODE: Record<string, string> = { remote: "Remote", hybrid: "Hybrid", onsite: "On-site", unknown: "Not stated" };

export function sourcesLine(sources: Record<string, number>): string {
  const names = Object.keys(sources);
  if (!names.length) return "";
  return names.length <= 3 ? names.join(", ") : `${names.slice(0, 3).join(", ")} and ${names.length - 3} more`;
}

export function windowLine(w: { from: string | null; to: string | null }): string {
  if (!w.from || !w.to) return "";
  return w.from === w.to ? formatDate(w.from) : `${formatDate(w.from)} – ${formatDate(w.to)}`;
}

/** What collected postings ask for. Every number is "k of n postings"; n is always on screen. */
export function MarketPanel({
  role,
  location,
  have,
}: {
  role?: string;
  location?: string;
  /** Canonical names of skills on the user's profile, to mark in the list. */
  have: Set<string>;
}) {
  const m = useMarket(role, location);
  if (m.isPending) return <Skeleton className="h-96" />;
  if (m.isError)
    return (
      <p role="alert" className="text-sm text-destructive">
        Couldn&apos;t load market data: {m.error.message}
      </p>
    );
  const d = m.data;
  const max = Math.max(...d.skills.map((s) => s.share), 0.0001);
  const modes = Object.entries(d.work_modes).filter(([, n]) => n > 0);

  return (
    <section aria-labelledby="market-h" className="space-y-6">
      <div>
        <h2 id="market-h" className="text-2xl font-semibold">
          In the postings
        </h2>
        <p className="mt-1 text-sm text-muted-foreground">
          <span className="tabular font-medium text-foreground">{d.sample_size}</span> matching postings
          {windowLine(d.window) && <> from {windowLine(d.window)}</>}
          {sourcesLine(d.sources) && <> via {sourcesLine(d.sources)}</>}.
        </p>
        <p
          className={cn(
            "mt-2 text-xs",
            d.sufficient ? "text-muted-foreground" : "rounded-md bg-signal/12 p-2 text-foreground",
          )}
        >
          {d.caveat}
        </p>
      </div>

      {d.skills.length > 0 && (
        <div>
          <h3 className="font-sans text-sm font-semibold">Most requested skills</h3>
          <ul className="mt-3 space-y-2" aria-label="Most requested skills">
            {d.skills.slice(0, 15).map((s) => {
              const mine = have.has(s.skill);
              return (
                <li key={s.skill} className="grid grid-cols-[7.5rem_minmax(0,1fr)_4.5rem] items-center gap-2 text-sm">
                  <span className={cn("truncate", mine && "text-moss")} title={mine ? "On your profile" : undefined}>
                    {mine && <span className="sr-only">On your profile: </span>}
                    {s.display}
                  </span>
                  <span className="h-2 rounded-sm bg-muted" aria-hidden>
                    <span
                      className={cn("block h-full rounded-sm", mine ? "bg-moss" : "bg-[#3b5288] dark:bg-[#7a8db5]")}
                      style={{ width: `${(s.share / max) * 100}%` }}
                    />
                  </span>
                  <span className="tabular text-right text-xs text-muted-foreground">
                    {s.postings} of {d.sample_size}
                  </span>
                </li>
              );
            })}
          </ul>
          <p className="mt-2 text-xs text-muted-foreground">
            <span className="mr-1 inline-block size-2 rounded-sm bg-moss align-middle" aria-hidden />
            Green: already on your profile.
          </p>
        </div>
      )}

      {d.combinations.length > 0 && (
        <div>
          <h3 className="font-sans text-sm font-semibold">Often asked for together</h3>
          <ul className="mt-2 space-y-1 text-sm">
            {d.combinations.slice(0, 5).map((c) => (
              <li key={c.skills.join("+")} className="flex justify-between gap-3">
                <span>{c.skills.join(" + ")}</span>
                <span className="tabular text-xs text-muted-foreground">{c.postings} postings</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {(d.locations.length > 0 || modes.length > 0) && (
        <div className="grid grid-cols-2 gap-4">
          {d.locations.length > 0 && (
            <div>
              <h3 className="font-sans text-sm font-semibold">Where</h3>
              <ul className="mt-2 space-y-1 text-sm">
                {d.locations.slice(0, 5).map((l) => (
                  <li key={l.location} className="flex justify-between gap-2">
                    <span className="truncate">{l.location}</span>
                    <span className="tabular text-xs text-muted-foreground">{l.postings}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {modes.length > 0 && (
            <div>
              <h3 className="font-sans text-sm font-semibold">Work mode</h3>
              <ul className="mt-2 space-y-1 text-sm">
                {modes.map(([k, n]) => (
                  <li key={k} className="flex justify-between gap-2">
                    <span>{MODE[k] ?? k}</span>
                    <span className="tabular text-xs text-muted-foreground">{n}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}

      <div>
        <h3 className="font-sans text-sm font-semibold">Trends</h3>
        {d.trends.available ? (
          <div className="mt-2 text-sm">
            <p className="text-xs text-muted-foreground">
              Last {d.trends.window_days} days ({d.trends.recent?.postings} postings) against the {d.trends.window_days}{" "}
              days before ({d.trends.previous?.postings}).
            </p>
            {d.trends.rising?.length ? (
              <ul className="mt-2 space-y-1">
                {d.trends.rising.map((t) => (
                  <li key={t.skill} className="flex justify-between gap-2">
                    <span>{t.display} ↑</span>
                    <span className="tabular text-xs text-muted-foreground">
                      {t.previous_postings} → {t.recent_postings} postings
                    </span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="mt-1 text-muted-foreground">No skill rose clearly between the two windows.</p>
            )}
          </div>
        ) : (
          <p className="mt-1 text-sm text-muted-foreground">{d.trends.reason}</p>
        )}
      </div>
    </section>
  );
}
