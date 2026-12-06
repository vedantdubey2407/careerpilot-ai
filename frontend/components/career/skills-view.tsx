"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { ArrowRight, Info } from "lucide-react";

import { MarketPanel, sourcesLine, windowLine } from "@/components/career/market-panel";
import { SkillStatusMenu, StatusBadge } from "@/components/career/skill-status-menu";
import { PageHeader } from "@/components/layout/app-shell";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { useRoles, useSkillGaps } from "@/hooks/use-career";
import { ApiError } from "@/lib/api/client";
import { cn } from "@/lib/utils";
import type { Requirement, SkillGapResponse } from "@/types/career";

const PRIORITY_TONE = { high: "text-rust", medium: "text-foreground", low: "text-muted-foreground" } as const;
const SELECT = "h-9 w-full rounded-md border bg-background px-2 text-sm";
const OTHER = "__other__";

function title(s: string) {
  return s.charAt(0).toUpperCase() + s.slice(1);
}

function GapRow({ g }: { g: Requirement }) {
  return (
    <li className="grid grid-cols-[2rem_minmax(0,1fr)_auto] gap-x-3 border-t py-4">
      <span className="tabular pt-0.5 font-display text-xl font-semibold text-muted-foreground">{g.rank}</span>
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2">
          <h3 className="font-sans text-base font-semibold">{g.display}</h3>
          <StatusBadge status={g.status} />
          {g.priority_label && (
            <span className={cn("text-xs font-medium", PRIORITY_TONE[g.priority_label])}>
              {title(g.priority_label)} priority
            </span>
          )}
        </div>
        <p className="mt-1 text-sm text-muted-foreground">{g.reasons.join(" ")}</p>
        {g.exercise && (
          <details className="group mt-2 text-sm">
            <summary className="cursor-pointer text-primary hover:underline">
              Practice idea · about {g.estimated_hours} hours
            </summary>
            <p className="mt-1.5 max-w-prose">{g.exercise}</p>
          </details>
        )}
      </div>
      <SkillStatusMenu skill={g.skill} display={g.display} status={g.status} />
    </li>
  );
}

function Basis({ data }: { data: SkillGapResponse }) {
  const b = data.basis;
  if (b.mode === "job" && b.job) {
    return (
      <p className="text-sm text-muted-foreground">
        Comparing your profile with{" "}
        <Link href={`/jobs/${b.job.id}`} className="font-medium text-foreground hover:underline">
          {b.job.title} at {b.job.company}
        </Link>
        . {b.method}
        {b.note && <span className="mt-1 block text-foreground">{b.note}</span>}
      </p>
    );
  }
  const m = b.market;
  return (
    <div className="space-y-1 text-sm text-muted-foreground">
      <p>{b.method}</p>
      {m && m.sample_size > 0 && (
        <p>
          Demand measured across <span className="tabular font-medium text-foreground">{m.sample_size}</span> postings
          {windowLine(m.window) && <> from {windowLine(m.window)}</>}
          {sourcesLine(m.sources) && <> via {sourcesLine(m.sources)}</>}. Not the whole job market.
        </p>
      )}
      {!b.role_known && <p>There&apos;s no curated baseline for this role, so only posting demand is used.</p>}
    </div>
  );
}

export function SkillsView() {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const jobId = params.get("job") ?? undefined;
  const qRole = params.get("role") ?? undefined;
  const qLoc = params.get("location") ?? undefined;
  const roles = useRoles(qLoc);
  const [custom, setCustom] = React.useState("");
  const [showCustom, setShowCustom] = React.useState(false);

  const defaultRole = roles.data?.roles.find((r) => r.yours)?.role ?? roles.data?.roles[0]?.role;
  const role = jobId ? undefined : (qRole ?? defaultRole);
  const gaps = useSkillGaps({ role, jobId, location: jobId ? undefined : qLoc }, Boolean(jobId || role));
  const data = gaps.data;

  const setParam = (next: Record<string, string | undefined>) => {
    const p = new URLSearchParams(params.toString());
    for (const [k, v] of Object.entries(next)) {
      if (v) p.set(k, v);
      else p.delete(k);
    }
    router.replace(`${pathname}?${p.toString()}`, { scroll: false });
  };

  const have = React.useMemo(
    () =>
      new Set(
        (data?.requirements ?? [])
          .filter((r) => ["strong", "intermediate", "not_assessed"].includes(r.status))
          .map((r) => r.skill),
      ),
    [data],
  );
  const known = roles.data?.roles ?? [];
  const roleInList = role ? known.some((r) => r.role === role) : true;
  const planHref = jobId
    ? `/roadmap?new=1&job=${jobId}`
    : `/roadmap?new=1${role ? `&role=${encodeURIComponent(role)}` : ""}${qLoc ? `&location=${encodeURIComponent(qLoc)}` : ""}`;
  const needsRole = gaps.error instanceof ApiError && gaps.error.code === "no_target_role";

  return (
    <>
      <PageHeader
        title="Skill gaps"
        description="What a target role or posting asks for, set against what your resume shows. “Not on your resume” means just that: tell us if you already have the skill."
        actions={
          data?.profile_available && data.gaps.length > 0 ? (
            <Button asChild>
              <Link href={planHref}>
                Plan these gaps
                <ArrowRight aria-hidden />
              </Link>
            </Button>
          ) : undefined
        }
      />
      <div className="px-6 py-8 lg:px-10">
        {jobId ? (
          <div className="mb-6 flex flex-wrap items-center gap-3 rounded-lg border bg-card p-4 text-sm">
            <span>Showing gaps for one posting.</span>
            <Button variant="outline" size="sm" onClick={() => setParam({ job: undefined })}>
              Analyse a role instead
            </Button>
          </div>
        ) : (
          <form
            className="mb-6 grid max-w-3xl gap-3 sm:grid-cols-[minmax(0,1fr)_minmax(0,14rem)]"
            onSubmit={(e) => {
              e.preventDefault();
              if (custom.trim()) setParam({ role: custom.trim() });
            }}
          >
            <div className="space-y-1.5">
              <Label htmlFor="role-pick">Target role</Label>
              <select
                id="role-pick"
                className={SELECT}
                value={showCustom || !roleInList ? OTHER : (role ?? "")}
                onChange={(e) => {
                  if (e.target.value === OTHER) return setShowCustom(true);
                  setShowCustom(false);
                  setParam({ role: e.target.value });
                }}
              >
                {known.map((r) => (
                  <option key={r.role} value={r.role}>
                    {title(r.role)}
                    {r.yours ? " (your target)" : ""} · {r.postings} postings
                  </option>
                ))}
                <option value={OTHER}>{roleInList ? "Another role…" : title(role ?? "")}</option>
              </select>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="loc-pick">Location</Label>
              <select
                id="loc-pick"
                className={SELECT}
                value={qLoc ?? ""}
                onChange={(e) => setParam({ location: e.target.value || undefined })}
              >
                <option value="">Anywhere</option>
                {(roles.data?.preferred_locations ?? [])
                  .filter((l) => l.toLowerCase() !== "remote")
                  .map((l) => (
                    <option key={l} value={l}>
                      {l}
                    </option>
                  ))}
                <option value="India">India</option>
                <option value="remote">Remote</option>
                {qLoc && !["India", "remote", ...(roles.data?.preferred_locations ?? [])].includes(qLoc) && (
                  <option value={qLoc}>{qLoc}</option>
                )}
              </select>
            </div>
            {showCustom && (
              <div className="flex items-end gap-2 sm:col-span-2">
                <div className="flex-1 space-y-1.5">
                  <Label htmlFor="custom-role">Role name</Label>
                  <Input
                    id="custom-role"
                    value={custom}
                    onChange={(e) => setCustom(e.target.value)}
                    placeholder="e.g. Data engineer"
                    autoFocus
                  />
                </div>
                <Button type="submit" disabled={!custom.trim()}>
                  Analyse
                </Button>
              </div>
            )}
          </form>
        )}

        {needsRole ? (
          <p className="max-w-2xl rounded-lg border p-5">Choose a target role above to see what it asks for.</p>
        ) : gaps.isPending || roles.isPending ? (
          <Skeleton className="h-96" />
        ) : gaps.isError ? (
          <p role="alert" className="text-destructive">
            Couldn&apos;t analyse skill gaps: {gaps.error.message}
          </p>
        ) : (
          data && (
            <div className={cn("grid gap-10", !jobId && "lg:grid-cols-[minmax(0,1fr)_22rem]")}>
              <div className="min-w-0 space-y-8">
                <Basis data={data} />
                {!data.profile_available && (
                  <div role="status" className="max-w-2xl rounded-lg border border-signal/60 bg-signal/10 p-5">
                    <p className="font-medium">Upload a resume to compare.</p>
                    <p className="mt-1 text-sm text-muted-foreground">
                      Below is what this role asks for. With a resume (or skills added in your profile), each skill is
                      marked as on your profile or not.
                    </p>
                    <Button asChild size="sm" className="mt-3">
                      <Link href="/resume">Upload a resume</Link>
                    </Button>
                  </div>
                )}

                {data.profile_available && (
                  <p className="text-lg">
                    <span className="tabular font-semibold">{data.summary.high_importance_on_profile}</span> of{" "}
                    <span className="tabular font-semibold">{data.summary.high_importance}</span> high-importance skills
                    are on your profile.{" "}
                    {data.summary.gaps === 0 ? (
                      "No gaps found for this target."
                    ) : (
                      <>
                        <span className="tabular font-semibold">{data.summary.gaps}</span> gap
                        {data.summary.gaps === 1 ? "" : "s"} below, most important first.
                      </>
                    )}
                  </p>
                )}

                {data.gaps.length > 0 && (
                  <section aria-labelledby="gaps-h">
                    <h2 id="gaps-h" className="sr-only">
                      Gaps
                    </h2>
                    <ol>
                      {data.gaps.map((g) => (
                        <GapRow key={g.skill} g={g} />
                      ))}
                    </ol>
                    <p className="flex gap-2 border-t pt-4 text-xs text-muted-foreground">
                      <Info className="mt-0.5 size-3.5 shrink-0" aria-hidden />
                      Hours are rough planning estimates. Priority combines how important a skill is for the target with
                      how far it is from your profile; it isn&apos;t a measure of your chances.
                    </p>
                  </section>
                )}

                {(data.profile_available ? data.strengths : data.requirements).length > 0 && (
                  <section aria-labelledby="have-h">
                    <h2 id="have-h" className="text-2xl font-semibold">
                      {data.profile_available ? "Already on your profile" : "What this role asks for"}
                    </h2>
                    <ul className="mt-3 divide-y border-y">
                      {(data.profile_available ? data.strengths : data.requirements).map((r) => (
                        <li key={r.skill} className="flex flex-wrap items-center justify-between gap-3 py-2.5 text-sm">
                          <div className="min-w-0">
                            <span className="font-medium">{r.display}</span>{" "}
                            <span className="text-muted-foreground">· {r.evidence}</span>
                          </div>
                          <div className="flex items-center gap-2">
                            <StatusBadge status={r.status} />
                            {data.profile_available && (
                              <SkillStatusMenu skill={r.skill} display={r.display} status={r.status} />
                            )}
                          </div>
                        </li>
                      ))}
                    </ul>
                  </section>
                )}
              </div>
              {!jobId && <MarketPanel role={role} location={qLoc} have={have} />}
            </div>
          )
        )}
      </div>
    </>
  );
}
