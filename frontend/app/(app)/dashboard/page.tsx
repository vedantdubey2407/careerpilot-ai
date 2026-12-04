"use client";

import Link from "next/link";
import { CheckCircle2, CircleDashed, Clock3, Pencil } from "lucide-react";

import { PageHeader } from "@/components/layout/app-shell";
import { DEFAULT_WEIGHTS, WeightBar } from "@/components/dashboard/weight-bar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useProfile, useSkills, useSystemStatus } from "@/hooks/use-profile";
import { useResumes } from "@/hooks/use-resume";
import { humanize } from "@/lib/utils";
import type { ExperienceLevel, SystemStatus } from "@/types/api";

function greeting() {
  const h = new Date().getHours();
  return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
}

const LEVEL_PHRASE: Record<ExperienceLevel, string> = {
  internship: "student / intern level",
  entry: "entry level",
  mid: "mid level",
  senior: "senior level",
  lead: "lead level",
  unknown: "no experience level set",
};

type StepState = "done" | "todo" | "unavailable";

function PlanStep({
  n,
  title,
  body,
  state,
  action,
}: {
  n: number;
  title: string;
  body: React.ReactNode;
  state: StepState;
  action?: React.ReactNode;
}) {
  const Icon = state === "done" ? CheckCircle2 : state === "todo" ? CircleDashed : Clock3;
  const stateLabel = state === "done" ? "Done" : state === "todo" ? "To do" : "Not available yet";
  return (
    <li className="grid grid-cols-[2.5rem_1fr] gap-4 py-5 first:pt-0 last:pb-0">
      <span className="tabular font-display text-3xl leading-none font-semibold text-muted-foreground">{n}</span>
      <div className="grid gap-1.5">
        <div className="flex flex-wrap items-center gap-2">
          <h3 className="font-sans text-base font-medium">{title}</h3>
          <span
            className={`inline-flex items-center gap-1 text-xs ${state === "done" ? "text-moss" : "text-muted-foreground"}`}
          >
            <Icon className="size-3.5" aria-hidden />
            {stateLabel}
          </span>
        </div>
        <p className="text-sm text-muted-foreground">{body}</p>
        {action && <div className="pt-1">{action}</div>}
      </div>
    </li>
  );
}

function jobSourceCount(s?: SystemStatus) {
  if (!s) return 0;
  const p = s.integrations.job_providers;
  return [p.adzuna, p.remotive, p.arbeitnow, p.greenhouse, p.lever].filter(Boolean).length;
}

function PrefRow({ label, values }: { label: string; values: string[] }) {
  return (
    <div className="grid gap-1.5 py-3 sm:grid-cols-[8rem_1fr]">
      <dt className="text-sm text-muted-foreground">{label}</dt>
      <dd className="flex flex-wrap gap-1.5">
        {values.length ? (
          values.map((v) => (
            <Badge key={v} variant="secondary">
              {v}
            </Badge>
          ))
        ) : (
          <span className="text-sm text-muted-foreground">Any</span>
        )}
      </dd>
    </div>
  );
}

export default function DashboardPage() {
  const { data, isPending } = useProfile();
  const skills = useSkills();
  const system = useSystemStatus();
  const resumes = useResumes();

  if (isPending || !data)
    return (
      <div className="space-y-6 px-6 py-8 lg:px-10" aria-busy>
        <Skeleton className="h-10 w-72" />
        <Skeleton className="h-5 w-96" />
        <Skeleton className="h-64 w-full max-w-3xl" />
      </div>
    );

  const { user, profile } = data;
  const firstName = user.full_name?.trim().split(/\s+/)[0];
  const sources = jobSourceCount(system.data);
  const llm = system.data?.integrations.llm.configured;
  const sampleOnly = sources === 0 && !!system.data?.integrations.job_providers.demo_dataset;
  const primary = resumes.data?.find((r) => r.is_primary);
  const score = primary?.versions.filter((v) => !v.is_optimized).at(-1)?.overall_score;
  const resumeStep: { state: StepState; body: string; cta: string } = !primary
    ? {
        state: "todo",
        body: "Upload a PDF or Word resume. Your skills are pulled from it, each linked to the project or role that shows it.",
        cta: "Upload resume",
      }
    : primary.status === "parsed"
      ? {
          state: "done",
          body: `${primary.original_filename} scores ${score ?? "–"}/100 on the resume review.`,
          cta: "Open review",
        }
      : primary.status === "failed"
        ? { state: "todo", body: primary.error ?? "We couldn't read your resume.", cta: "Try another file" }
        : { state: "todo", body: `Reading ${primary.original_filename}…`, cta: "View progress" };

  return (
    <>
      <PageHeader
        title={`${greeting()}${firstName ? `, ${firstName}` : ""}`}
        description={
          profile.career_goal || "Add a career goal in Settings so recommendations know what you're aiming for."
        }
        actions={
          <Button asChild variant="outline">
            <Link href="/settings">
              <Pencil /> Edit preferences
            </Link>
          </Button>
        }
      />

      <div className="grid gap-12 px-6 py-8 lg:px-10 xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <div className="space-y-12">
          <section aria-labelledby="plan-heading" className="space-y-5">
            <h2 id="plan-heading" className="text-2xl font-semibold">
              Your plan
            </h2>
            <ol className="max-w-2xl divide-y">
              <PlanStep
                n={1}
                title="Set your heading"
                state={profile.onboarding_completed ? "done" : "todo"}
                body={`Targeting ${profile.target_roles.join(", ") || "no roles yet"} at ${LEVEL_PHRASE[profile.experience_level]}.`}
              />
              <PlanStep
                n={2}
                title="Upload your resume"
                state={resumeStep.state}
                body={resumeStep.body}
                action={
                  <Button asChild size="sm" variant={resumeStep.state === "done" ? "outline" : "default"}>
                    <Link href="/resume">{resumeStep.cta}</Link>
                  </Button>
                }
              />
              <PlanStep
                n={3}
                title="Find jobs that fit"
                state={sources === 0 && !sampleOnly ? "unavailable" : "todo"}
                body={
                  sampleOnly
                    ? "Only invented sample jobs are loaded on this server (for demos). Real postings appear once a job source is connected."
                    : sources === 0
                      ? "No job sources are connected on this server yet, so there are no live postings to search. Sample jobs won't be shown in their place."
                      : `${sources} job source${sources > 1 ? "s" : ""} connected. Search in plain words, or open Matches for jobs ranked against your resume.`
                }
                action={
                  sources > 0 || sampleOnly ? (
                    <div className="flex gap-2">
                      <Button asChild size="sm">
                        <Link href="/recommendations">See matches</Link>
                      </Button>
                      <Button asChild size="sm" variant="outline">
                        <Link href="/jobs">Search jobs</Link>
                      </Button>
                    </div>
                  ) : undefined
                }
              />
              <PlanStep
                n={4}
                title="Close your skill gaps"
                state="unavailable"
                body="Once you have matches, the missing skills become a roadmap with milestones you can tick off."
              />
            </ol>
          </section>

          <section aria-labelledby="score-heading" className="max-w-2xl">
            <h2 id="score-heading" className="text-2xl font-semibold">
              How matches are scored
            </h2>
            <p className="mt-1 mb-5 text-sm text-muted-foreground">
              Each match score is a weighted sum of five parts, and you can open any score on the Matches page to see
              all five. These are the weights this server uses.
            </p>
            <WeightBar weights={system.data?.scoring_weights ?? DEFAULT_WEIGHTS} compact />
          </section>
        </div>

        <aside className="space-y-10">
          <section aria-labelledby="prefs-heading">
            <h2 id="prefs-heading" className="text-2xl font-semibold">
              What you&apos;re looking for
            </h2>
            <dl className="mt-3 divide-y border-y">
              <PrefRow label="Roles" values={profile.target_roles} />
              <PrefRow label="Locations" values={profile.preferred_locations} />
              <PrefRow label="Work mode" values={profile.work_modes.map(humanize)} />
              <PrefRow label="Job type" values={profile.employment_types.map(humanize)} />
            </dl>
          </section>

          <section aria-labelledby="skills-heading">
            <h2 id="skills-heading" className="text-2xl font-semibold">
              Skills on record
            </h2>
            {skills.isPending ? (
              <Skeleton className="mt-3 h-8 w-full" />
            ) : skills.data && skills.data.length > 0 ? (
              <div className="mt-3 flex flex-wrap gap-1.5">
                {skills.data.map((s) => (
                  <Badge key={s.skill} variant="matched">
                    {s.skill}
                  </Badge>
                ))}
              </div>
            ) : (
              <p className="mt-2 text-sm text-muted-foreground">
                None yet. Upload your resume and they&apos;ll be added with the evidence behind each one.
              </p>
            )}
          </section>

          <section aria-labelledby="status-heading">
            <h2 id="status-heading" className="text-2xl font-semibold">
              Server status
            </h2>
            <dl className="mt-3 divide-y border-y text-sm">
              <div className="flex justify-between py-2.5">
                <dt className="text-muted-foreground">AI assistant</dt>
                <dd>{system.isPending ? "Checking" : llm ? "Connected" : "Not configured"}</dd>
              </div>
              <div className="flex justify-between py-2.5">
                <dt className="text-muted-foreground">Job sources</dt>
                <dd className="tabular">
                  {system.isPending ? "Checking" : sources === 0 ? "None connected" : sources}
                </dd>
              </div>
            </dl>
          </section>
        </aside>
      </div>
    </>
  );
}
