"use client";

import * as React from "react";
import Link from "next/link";
import { Info, Loader2, RefreshCw } from "lucide-react";
import { toast } from "sonner";

import { PARTS, SHADES } from "@/components/dashboard/weight-bar";
import { PageHeader } from "@/components/layout/app-shell";
import { MatchCard } from "@/components/matches/match-card";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useGenerateMatches, useRecommendations } from "@/hooks/use-recommendations";
import { ApiError } from "@/lib/api/client";
import { relativeDate } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { GenerateResponse, MatchStatus } from "@/types/recommendations";

const TABS: { value: MatchStatus; label: string; empty: string }[] = [
  { value: "active", label: "For you", empty: "No matches yet." },
  { value: "new", label: "Not reviewed", empty: "You've given feedback on every match." },
  { value: "saved", label: "Saved", empty: "Jobs you save appear here." },
  { value: "interested", label: "Interested", empty: "Jobs you mark as interested appear here." },
  { value: "applied", label: "Applied", empty: "Jobs you mark as applied appear here." },
  { value: "dismissed", label: "Dismissed", empty: "Nothing dismissed. Dismissed jobs aren't recommended again." },
];

export function MatchesView() {
  const [status, setStatus] = React.useState<MatchStatus>("active");
  const [page, setPage] = React.useState(1);
  const [lastRun, setLastRun] = React.useState<GenerateResponse | null>(null);
  const [needsProfile, setNeedsProfile] = React.useState(false);
  const list = useRecommendations(status, page);
  const gen = useGenerateMatches();
  const data = list.data;
  const neverGenerated = data && !data.generated_at;

  const generate = () =>
    gen.mutate(undefined, {
      onSuccess: (r) => {
        setLastRun(r);
        setNeedsProfile(false);
        setStatus("active");
        setPage(1);
        toast.success(
          r.generated ? `Scored ${r.scored} postings and kept your top ${r.generated}.` : "No matching postings found.",
        );
      },
      onError: (e) => {
        if (e instanceof ApiError && e.code === "profile_incomplete") setNeedsProfile(true);
        else toast.error(e instanceof Error ? e.message : "Couldn't generate matches.");
      },
    });

  const tab = TABS.find((t) => t.value === status)!;

  return (
    <>
      <PageHeader
        title="Matches"
        description="Jobs ranked against your resume and preferences. Every score shows how it was calculated, and your feedback changes what comes next."
        actions={
          !neverGenerated && (
            <Button onClick={generate} disabled={gen.isPending}>
              {gen.isPending ? <Loader2 className="animate-spin" aria-hidden /> : <RefreshCw aria-hidden />}
              Refresh matches
            </Button>
          )
        }
      />
      <div className="px-6 py-8 lg:px-10">
        {needsProfile && (
          <div role="alert" className="mb-8 max-w-2xl rounded-lg border border-signal/60 bg-signal/10 p-5">
            <p className="font-medium">Matches need your resume first.</p>
            <p className="mt-1 text-sm text-muted-foreground">
              Upload a resume (or add skills to your profile) so there&apos;s something to compare postings against.
            </p>
            <Button asChild size="sm" className="mt-3">
              <Link href="/resume">Upload a resume</Link>
            </Button>
          </div>
        )}

        {list.isPending ? (
          <div className="space-y-4">
            {[0, 1, 2].map((i) => (
              <Skeleton key={i} className="h-36" />
            ))}
          </div>
        ) : list.isError ? (
          <p role="alert" className="text-destructive">
            Couldn&apos;t load your matches: {list.error.message}
          </p>
        ) : neverGenerated ? (
          <section className="max-w-2xl rounded-lg border border-dashed p-6">
            <h2 className="text-2xl font-semibold">Find your matches</h2>
            <p className="mt-2 text-muted-foreground">
              CareerPilot will score the open postings against your resume, skills and preferences, keep the best 50,
              and show exactly how each score adds up. It takes a few seconds.
            </p>
            <Button className="mt-4" onClick={generate} disabled={gen.isPending}>
              {gen.isPending && <Loader2 className="animate-spin" aria-hidden />}
              Find my matches
            </Button>
          </section>
        ) : (
          <>
            <div className="mb-6 flex flex-wrap items-end justify-between gap-x-8 gap-y-4">
              <p className="text-sm text-muted-foreground">
                Updated {relativeDate(data!.generated_at)}. Scores use version {data!.scoring_version}.
              </p>
              <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground" aria-label="Score bar key">
                {PARTS.map((p, i) => (
                  <li key={p.key} className="flex items-center gap-1.5">
                    <span className={cn("size-2 rounded-[2px]", SHADES[i])} aria-hidden />
                    {p.label} {Math.round((data!.weights[p.key] ?? 0) * 100)}%
                  </li>
                ))}
              </ul>
            </div>
            {lastRun?.notes.map((n) => (
              <p key={n} className="mb-3 flex max-w-3xl gap-2 text-sm text-muted-foreground">
                <Info className="mt-0.5 size-4 shrink-0" aria-hidden />
                {n}
              </p>
            ))}

            <Tabs
              value={status}
              onValueChange={(v) => {
                setStatus(v as MatchStatus);
                setPage(1);
              }}
            >
              <TabsList className="mb-6 overflow-x-auto">
                {TABS.map((t) => (
                  <TabsTrigger key={t.value} value={t.value} className="whitespace-nowrap">
                    {t.label}
                    {t.value === status && data && (
                      <span className="tabular ml-1.5 text-muted-foreground">{data.total}</span>
                    )}
                  </TabsTrigger>
                ))}
              </TabsList>
            </Tabs>

            <section aria-label={`${tab.label} matches`} aria-busy={list.isFetching} className="max-w-5xl">
              {data!.items.length === 0 ? (
                <div className="rounded-lg border border-dashed p-6 text-sm">
                  <p className="font-medium">{tab.empty}</p>
                  {status === "active" && (
                    <p className="mt-1 text-muted-foreground">
                      There may be no open postings yet. See{" "}
                      <Link href="/jobs" className="text-primary underline-offset-4 hover:underline">
                        Job search
                      </Link>{" "}
                      for where jobs come from.
                    </p>
                  )}
                </div>
              ) : (
                data!.items.map((rec) => <MatchCard key={rec.id} rec={rec} />)
              )}
              {data && data.total > data.page * data.page_size && (
                <div className="flex justify-between pt-4">
                  <Button variant="outline" disabled={page === 1} onClick={() => setPage((p) => p - 1)}>
                    Previous
                  </Button>
                  <Button variant="outline" onClick={() => setPage((p) => p + 1)}>
                    Next
                  </Button>
                </div>
              )}
              {data && page > 1 && data.total <= data.page * data.page_size && (
                <div className="pt-4">
                  <Button variant="outline" onClick={() => setPage((p) => p - 1)}>
                    Previous
                  </Button>
                </div>
              )}
            </section>
          </>
        )}
      </div>
    </>
  );
}
