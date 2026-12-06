"use client";

import * as React from "react";
import Link from "next/link";

import { BarList, ColumnChart, Legend, LineChart, TableView, type Series } from "@/components/analytics/charts";
import { PageHeader } from "@/components/layout/app-shell";
import { Skeleton } from "@/components/ui/skeleton";
import { useAIUsage, useAnalytics } from "@/hooks/use-analytics";
import { formatDate } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { AIUsage, Analytics, Rate } from "@/types/analytics";

const STATUS: Record<string, string> = {
  saved: "Saved",
  interested: "Interested",
  applied: "Applied",
  assessment: "Assessment",
  interview: "Interview",
  offer: "Offer",
  rejected: "Rejected",
  withdrawn: "Withdrawn",
};
const FEATURE: Record<string, string> = {
  resume_parse: "Resume reading",
  resume_improve: "Resume rewrites",
  assistant_routing: "Assistant: planning",
  assistant_agents: "Assistant: specialists",
  memory_extraction: "Memory",
  roadmap_wording: "Roadmap wording",
  interview_questions: "Interview questions",
  interview_evaluation: "Interview scoring",
  documents: "Documents",
  eval_routing: "Evaluation runs",
  other: "Other",
};
const ERR: Record<string, string> = {
  rate_limit: "rate limit",
  timeout: "timeout",
  auth: "API key rejected",
  model_not_found: "model not found",
  provider_error: "provider error",
  rejected: "request rejected",
  invalid_output: "invalid output",
  bad_response: "bad response",
  unavailable: "unavailable",
};

const week = (iso: string) => new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short" });
const n = (v: number) => v.toLocaleString("en-IN");
const cap = (v: string) => v.charAt(0).toUpperCase() + v.slice(1);
const secs = (ms: number | null) => (ms == null ? "–" : ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`);

function Panel({
  title,
  sub,
  children,
  className,
}: {
  title: string;
  sub?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
}) {
  const id = React.useId();
  return (
    <section aria-labelledby={id} className={cn("rounded-lg border bg-card p-5", className)}>
      <h2 id={id} className="font-sans text-base font-semibold">
        {title}
      </h2>
      {sub && <p className="mt-0.5 text-xs text-muted-foreground">{sub}</p>}
      <div className="mt-4">{children}</div>
    </section>
  );
}

function Empty({ children }: { children: React.ReactNode }) {
  return <p className="py-6 text-center text-sm text-muted-foreground">{children}</p>;
}

function RateLine({ label, r }: { label: string; r: Rate }) {
  return (
    <li className="flex items-baseline justify-between gap-3 border-t py-2 text-sm">
      <span>{label}</span>
      {r.den === 0 ? (
        <span className="text-muted-foreground">not enough yet</span>
      ) : (
        <span>
          <span className="tabular font-semibold">{r.num}</span>
          <span className="text-muted-foreground"> of {r.den}</span>
        </span>
      )}
    </li>
  );
}

function Funnel({ a }: { a: Analytics }) {
  const f = a.funnel;
  const tiles = [
    { label: "Postings collected", value: f.discovered, note: "active, across all sources" },
    { label: "Your matches", value: f.matched, note: `${f.strong_matches} scoring 75 or more` },
    { label: "Tracked", value: f.tracked, note: "on your application board" },
    { label: "Applied", value: f.applied },
    { label: "Interviews", value: f.interviews },
    { label: "Offers", value: f.offers },
  ];
  return (
    <section
      aria-label="Totals"
      className="grid grid-cols-2 gap-px overflow-hidden rounded-lg border bg-border sm:grid-cols-3 xl:grid-cols-6"
    >
      {tiles.map((t) => (
        <div key={t.label} className="bg-card p-4">
          <p className="text-xs text-muted-foreground">{t.label}</p>
          <p className="tabular font-display text-3xl font-semibold">{n(t.value)}</p>
          {t.note && <p className="text-xs text-muted-foreground">{t.note}</p>}
        </div>
      ))}
    </section>
  );
}

function AIUsagePanel({ u }: { u: AIUsage }) {
  if (u.totals.calls === 0)
    return (
      <Panel title="AI usage" sub={`Last ${u.days} days`}>
        <Empty>No AI calls yet. Resume reading, the assistant, interviews and documents show up here.</Empty>
      </Panel>
    );
  const t = u.totals;
  return (
    <Panel
      title="AI usage"
      sub={
        <>
          Last {u.days} days · {n(t.calls)} calls, {n(t.failed)} failed · {n(t.input_tokens + t.output_tokens)} tokens ·{" "}
          {t.cost_configured ? `about $${(t.cost_usd ?? 0).toFixed(4)}` : "cost not configured"}
        </>
      }
    >
      <div className="overflow-x-auto">
        <table className="w-full min-w-[36rem] text-sm">
          <caption className="sr-only">AI calls by feature</caption>
          <thead>
            <tr className="text-left text-xs text-muted-foreground">
              <th scope="col" className="py-1.5 font-medium">
                Feature
              </th>
              <th scope="col" className="py-1.5 text-right font-medium">
                Calls
              </th>
              <th scope="col" className="py-1.5 text-right font-medium">
                Failed
              </th>
              <th scope="col" className="py-1.5 text-right font-medium">
                Typical time
              </th>
              <th scope="col" className="py-1.5 text-right font-medium">
                Slowest 5%
              </th>
              <th scope="col" className="py-1.5 text-right font-medium">
                Tokens
              </th>
            </tr>
          </thead>
          <tbody>
            {u.features.map((f) => (
              <tr key={f.feature} className="border-t align-top">
                <th scope="row" className="py-2 text-left font-medium">
                  {FEATURE[f.feature] ?? f.feature}
                  {Object.keys(f.errors).length > 0 && (
                    <span className="block text-xs font-normal text-muted-foreground">
                      {Object.entries(f.errors)
                        .map(([k, v]) => `${v} × ${ERR[k] ?? k}`)
                        .join(", ")}
                    </span>
                  )}
                </th>
                <td className="tabular py-2 text-right">{n(f.calls)}</td>
                <td className={cn("tabular py-2 text-right", f.failed > 0 && "text-rust")}>{n(f.failed)}</td>
                <td className="tabular py-2 text-right">{secs(f.p50_ms)}</td>
                <td className="tabular py-2 text-right">{secs(f.p95_ms)}</td>
                <td className="tabular py-2 text-right">{n(f.input_tokens + f.output_tokens)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {u.assistant.runs > 0 && (
        <p className="mt-3 text-sm text-muted-foreground">
          Assistant: {u.assistant.runs} answers, {u.assistant.tool_calls} tool calls
          {u.assistant.runs_with_failures ? `, ${u.assistant.runs_with_failures} with a failed step` : ""}.
        </p>
      )}
      <p className="mt-2 text-xs text-muted-foreground">{u.note}</p>
    </Panel>
  );
}

export function AnalyticsView() {
  const [weeks, setWeeks] = React.useState(12);
  const q = useAnalytics(weeks);
  const ai = useAIUsage(30);
  const a = q.data;

  return (
    <>
      <PageHeader
        title="Analytics"
        description="Your search in numbers, from your own records: what you've tracked and applied to, how matches and interviews are going, and what you're learning."
        actions={
          <div className="flex items-center gap-2">
            <label htmlFor="range" className="text-sm text-muted-foreground">
              Period
            </label>
            <select
              id="range"
              className="h-9 rounded-md border bg-background px-2 text-sm"
              value={weeks}
              onChange={(e) => setWeeks(Number(e.target.value))}
            >
              <option value={4}>Last 4 weeks</option>
              <option value={12}>Last 12 weeks</option>
              <option value={26}>Last 26 weeks</option>
              <option value={52}>Last year</option>
            </select>
          </div>
        }
      />
      <div className="space-y-6 px-6 py-8 lg:px-10">
        {q.isPending ? (
          <Skeleton className="h-96" />
        ) : q.isError ? (
          <p role="alert" className="text-destructive">
            Couldn&apos;t load analytics: {q.error.message}
          </p>
        ) : (
          a && <Body a={a} />
        )}
        {ai.data && <AIUsagePanel u={ai.data} />}
      </div>
    </>
  );
}

function Body({ a }: { a: Analytics }) {
  const appSeries: Series[] = [
    { key: "added", label: "Added to tracker", color: "chart-1" },
    { key: "applied", label: "Applied", color: "chart-2" },
  ];
  const anyApps = a.funnel.tracked > 0;
  const statuses = a.status_distribution.filter((s) => s.count > 0);
  const activityTotals = a.activity.map((w) => ({
    week: w.week,
    total: w.application_updates + w.interview_answers + w.documents + w.milestones_completed + w.assistant_messages,
  }));
  const anyActivity = activityTotals.some((w) => w.total > 0);
  const sk = a.skills;

  return (
    <>
      <Funnel a={a} />

      <div className="grid gap-6 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <Panel title="Applications over time" sub="Per week, by the date each was added and the date you applied">
          {anyApps ? (
            <>
              <Legend series={appSeries} />
              <div className="mt-3">
                <ColumnChart
                  data={a.applications_over_time}
                  x="week"
                  xLabel={week}
                  series={appSeries}
                  ariaLabel="Applications added and applied per week"
                />
              </div>
              <TableView
                caption="Applications per week"
                head={["Week of", "Added", "Applied"]}
                rows={a.applications_over_time.map((w) => [week(w.week), w.added, w.applied])}
              />
            </>
          ) : (
            <Empty>
              Nothing tracked yet.{" "}
              <Link href="/recommendations" className="text-primary hover:underline">
                Save a match
              </Link>{" "}
              or{" "}
              <Link href="/applications" className="text-primary hover:underline">
                add an application
              </Link>
              .
            </Empty>
          )}
        </Panel>

        <Panel title="Where your applications are" sub="Current status of every tracked job">
          {statuses.length ? (
            <>
              <BarList
                ariaLabel="Applications by status"
                items={a.status_distribution.map((s) => ({ label: STATUS[s.status] ?? s.status, value: s.count }))}
              />
              <ul className="mt-4">
                <RateLine label="Tracked → applied" r={a.conversion.tracked_to_applied} />
                <RateLine label="Applied → interview" r={a.conversion.applied_to_interview} />
                <RateLine label="Interview → offer" r={a.conversion.interview_to_offer} />
              </ul>
            </>
          ) : (
            <Empty>No applications yet.</Empty>
          )}
        </Panel>
      </div>

      <div className="grid gap-6 xl:grid-cols-2">
        <Panel
          title="Skill demand for your target role"
          sub={
            sk.available
              ? `${cap(sk.role)} · ${sk.sample_size} collected postings${sk.sufficient ? "" : " (a small sample)"}`
              : undefined
          }
        >
          {sk.available ? (
            sk.demand.length ? (
              <>
                <Legend
                  series={[
                    { key: "have", label: "On your profile", color: "chart-1" },
                    { key: "not", label: "Not on your resume", color: "chart-2" },
                  ]}
                />
                <div className="mt-3">
                  <BarList
                    ariaLabel="Most requested skills"
                    max={sk.sample_size}
                    format={(v) => `${v} of ${sk.sample_size}`}
                    items={sk.demand.map((d) => ({
                      label: d.skill,
                      value: d.postings,
                      color: d.on_profile ? "chart-1" : "chart-2",
                      note: d.on_profile ? "on your profile" : "not on your resume",
                    }))}
                  />
                </div>
                <p className="mt-3 text-xs text-muted-foreground">{sk.caveat}</p>
                {sk.top_gaps.length > 0 && (
                  <p className="mt-3 text-sm">
                    Top gaps: {sk.top_gaps.map((g) => g.skill).join(", ")}.{" "}
                    <Link href="/skills" className="text-primary hover:underline">
                      See skill gaps
                    </Link>
                  </p>
                )}
              </>
            ) : (
              <Empty>No collected postings match this role yet.</Empty>
            )
          ) : (
            <Empty>
              {sk.reason}{" "}
              <Link href="/settings" className="text-primary hover:underline">
                Open settings
              </Link>
            </Empty>
          )}
        </Panel>

        <Panel title="Your matches" sub="By role, with the average match score">
          {a.top_roles.length ? (
            <>
              <BarList
                ariaLabel="Average match score by role"
                max={100}
                format={(v) => `${v} avg`}
                items={a.top_roles.map((r) => ({ label: `${cap(r.role)} (${r.matches})`, value: r.avg_score }))}
              />
              {a.job_categories.length > 1 && (
                <>
                  <h3 className="mt-5 text-sm font-semibold">By posting category</h3>
                  <div className="mt-2">
                    <BarList
                      ariaLabel="Matches by posting category"
                      items={a.job_categories.map((c) => ({ label: c.category, value: c.count }))}
                    />
                  </div>
                </>
              )}
            </>
          ) : (
            <Empty>
              No matches yet.{" "}
              <Link href="/recommendations" className="text-primary hover:underline">
                Find your matches
              </Link>
            </Empty>
          )}
        </Panel>
      </div>

      <div className="grid gap-6 xl:grid-cols-3">
        <Panel title="Match quality over time" sub="Average score of the matches kept each time they were refreshed">
          {a.recommendation_trend.length >= 2 ? (
            <>
              <LineChart
                ariaLabel="Average match score per refresh"
                yMax={100}
                points={a.recommendation_trend
                  .filter((r) => r.avg_score != null)
                  .map((r) => ({
                    x: formatDate(r.at),
                    y: r.avg_score!,
                    label: `${formatDate(r.at)} · ${r.kept} kept, ${r.strong} strong`,
                  }))}
                format={(v) => `average ${v}`}
              />
              <TableView
                caption="Match refreshes"
                head={["Date", "Kept", "Average", "Top", "75+"]}
                rows={a.recommendation_trend.map((r) => [
                  formatDate(r.at),
                  r.kept,
                  r.avg_score ?? "–",
                  r.top_score ?? "–",
                  r.strong,
                ])}
              />
            </>
          ) : (
            <Empty>Refresh your matches at least twice to see a trend.</Empty>
          )}
        </Panel>

        <Panel title="Interview practice" sub="Average rubric score (1–5) of each finished mock interview">
          {a.interviews.scored_sessions.length ? (
            <>
              <LineChart
                ariaLabel="Average interview score per session"
                yMax={5}
                points={a.interviews.scored_sessions.map((s) => ({
                  x: formatDate(s.at),
                  y: s.overall,
                  label: `${formatDate(s.at)} · ${s.target}`,
                }))}
                format={(v) => `${v} of 5`}
              />
              <p className="mt-2 text-xs text-muted-foreground">
                {a.interviews.sessions} sessions, {a.interviews.answers} answers. Scores are AI judgements against a
                rubric, not a measurement.
              </p>
            </>
          ) : (
            <Empty>
              Finish a scored{" "}
              <Link href="/interviews" className="text-primary hover:underline">
                mock interview
              </Link>{" "}
              to see your progress.
            </Empty>
          )}
        </Panel>

        <Panel title="Learning" sub="Milestones across your active roadmaps">
          {a.learning.milestones ? (
            <>
              <p className="text-lg">
                <span className="tabular font-semibold">{a.learning.completed}</span> of{" "}
                <span className="tabular font-semibold">{a.learning.milestones}</span> milestones done
              </p>
              <p className="text-sm text-muted-foreground">
                {a.learning.hours_completed} of {a.learning.hours_total} estimated hours
              </p>
              <div className="mt-3">
                <ColumnChart
                  height={110}
                  data={a.learning.completions_by_week}
                  x="week"
                  xLabel={week}
                  series={[{ key: "completed", label: "Milestones completed", color: "chart-1" }]}
                  ariaLabel="Milestones completed per week"
                />
              </div>
            </>
          ) : (
            <Empty>
              No roadmap yet.{" "}
              <Link href="/roadmap" className="text-primary hover:underline">
                Build one
              </Link>
            </Empty>
          )}
        </Panel>
      </div>

      <Panel
        title="Career activity"
        sub="Everything you did each week: application updates, interview answers, documents, milestones and assistant messages"
      >
        {anyActivity ? (
          <>
            <ColumnChart
              height={130}
              data={activityTotals}
              x="week"
              xLabel={week}
              series={[{ key: "total", label: "Actions", color: "chart-1" }]}
              ariaLabel="Actions per week"
            />
            <TableView
              caption="Activity per week"
              head={["Week of", "Applications", "Interview answers", "Documents", "Milestones", "Assistant"]}
              rows={a.activity.map((w) => [
                week(w.week),
                w.application_updates,
                w.interview_answers,
                w.documents,
                w.milestones_completed,
                w.assistant_messages,
              ])}
            />
          </>
        ) : (
          <Empty>No activity in this period yet.</Empty>
        )}
      </Panel>
    </>
  );
}
