"use client";

import * as React from "react";
import {
  AlertTriangle,
  Check,
  ChevronDown,
  CircleAlert,
  Copy,
  Info,
  Loader2,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useAnalyze, useImprove, useOptimize } from "@/hooks/use-resume";
import { useProfile, useSystemStatus } from "@/hooks/use-profile";
import { ApiError } from "@/lib/api/client";
import { cn } from "@/lib/utils";
import type { AnalysisReport, CategoryScore, Finding, Improvement, VersionDetail, WeakBullet } from "@/types/resume";

const SEVERITY_ICON = { good: Check, info: Info, warning: AlertTriangle, issue: CircleAlert } as const;
const SEVERITY_CLASS = {
  good: "text-moss",
  info: "text-muted-foreground",
  warning: "text-[#9a6b00] dark:text-signal",
  issue: "text-rust",
} as const;

function FindingRow({ f }: { f: Finding }) {
  const Icon = SEVERITY_ICON[f.severity];
  return (
    <li className="flex gap-2 text-sm">
      <Icon className={cn("mt-0.5 size-4 shrink-0", SEVERITY_CLASS[f.severity])} aria-label={f.severity} />
      <div className="min-w-0">
        <p>{f.message}</p>
        {f.evidence.length > 0 && <p className="mt-0.5 text-muted-foreground">{f.evidence.join(", ")}</p>}
      </div>
    </li>
  );
}

function CategoryRow({ c }: { c: CategoryScore }) {
  return (
    <details className="group border-b py-4 last:border-b-0">
      <summary className="flex cursor-pointer list-none items-center gap-4 [&::-webkit-details-marker]:hidden">
        <span className="min-w-0 flex-1">
          <span className="block font-medium">{c.label}</span>
          <span className="text-xs text-muted-foreground">
            {c.applicable ? `${Math.round(c.weight * 100)}% of the total` : "Not counted"}
          </span>
        </span>
        {c.applicable ? (
          <>
            <span className="hidden h-1.5 w-32 overflow-hidden rounded-full bg-muted sm:block" aria-hidden>
              <span className="block h-full rounded-full bg-foreground/70" style={{ width: `${c.score}%` }} />
            </span>
            <span className="tabular w-10 text-right font-display text-2xl font-semibold">{c.score}</span>
          </>
        ) : (
          <span className="text-sm text-muted-foreground">Skipped</span>
        )}
        <ChevronDown className="size-4 text-muted-foreground transition-transform group-open:rotate-180" aria-hidden />
      </summary>
      <div className="mt-3 space-y-3 pl-0 sm:pr-14">
        <p className="text-sm text-muted-foreground">{c.explanation}</p>
        {c.findings.length > 0 && (
          <ul className="space-y-2">
            {c.findings.map((f, i) => (
              <FindingRow key={i} f={f} />
            ))}
          </ul>
        )}
      </div>
    </details>
  );
}

function CopyButton({ text }: { text: string }) {
  return (
    <Button
      size="sm"
      variant="ghost"
      onClick={async () => {
        await navigator.clipboard.writeText(text);
        toast.success("Copied");
      }}
    >
      <Copy /> Copy
    </Button>
  );
}

function RewriteResult({ r }: { r: Improvement }) {
  if (!r.improved) {
    return (
      <div className="mt-3 rounded-md border border-rust/30 bg-rust/5 p-3 text-sm">
        <p className="font-medium text-rust">Rewrite blocked</p>
        <p className="mt-1 text-muted-foreground">
          The AI&apos;s suggestion added details that aren&apos;t in your resume, so it wasn&apos;t shown.
        </p>
        <ul className="mt-1 list-disc pl-5 text-muted-foreground">
          {r.guard.issues.map((i) => (
            <li key={i}>{i}</li>
          ))}
        </ul>
      </div>
    );
  }
  return (
    <div className="mt-3 space-y-2 rounded-md border bg-card p-3 text-sm">
      <div className="flex items-start justify-between gap-2">
        <p className="font-medium">{r.improved}</p>
        <CopyButton text={r.improved} />
      </div>
      {r.what_changed && <p className="text-muted-foreground">{r.what_changed}</p>}
      {r.suggestion_for_user && (
        <p className="text-muted-foreground">
          <span className="font-medium text-foreground">Could you add a fact? </span>
          {r.suggestion_for_user}
        </p>
      )}
      <p className="flex items-center gap-1.5 text-xs text-moss">
        <ShieldCheck className="size-3.5" aria-hidden /> Checked: no new numbers, skills or names were added.
      </p>
    </div>
  );
}

function WeakBulletItem({
  w,
  resumeId,
  role,
  aiReady,
}: {
  w: WeakBullet;
  resumeId: string;
  role: string | null;
  aiReady: boolean;
}) {
  const improve = useImprove();
  const [result, setResult] = React.useState<Improvement | null>(null);
  return (
    <li className="border-b py-4 last:border-b-0">
      <p className="text-xs text-muted-foreground">{w.location}</p>
      <p className="mt-1">{w.text}</p>
      <ul className="mt-2 space-y-1">
        {w.reasons.map((r) => (
          <li key={r} className="flex gap-2 text-sm text-muted-foreground">
            <AlertTriangle className="mt-0.5 size-3.5 shrink-0 text-[#9a6b00] dark:text-signal" aria-hidden />
            {r}
          </li>
        ))}
      </ul>
      <div className="mt-3">
        <Button
          size="sm"
          variant="outline"
          disabled={!aiReady || improve.isPending}
          title={aiReady ? undefined : "AI rewriting isn't configured on this server."}
          onClick={async () => {
            try {
              setResult(
                await improve.mutateAsync({ resume_id: resumeId, kind: "bullet", text: w.text, target_role: role }),
              );
            } catch (err) {
              toast.error(err instanceof Error ? err.message : "Couldn't suggest a rewrite.");
            }
          }}
        >
          {improve.isPending ? <Loader2 className="animate-spin" aria-hidden /> : <Sparkles aria-hidden />}
          Suggest a rewrite
        </Button>
      </div>
      {result && <RewriteResult r={result} />}
    </li>
  );
}

function ChangesList({ version }: { version: VersionDetail }) {
  const changes = version.parsed.optimization?.changes ?? [];
  if (!changes.length) return null;
  const accepted = changes.filter((c) => !c.blocked).length;
  return (
    <section aria-labelledby="changes-heading" className="space-y-3">
      <h3 id="changes-heading" className="text-2xl font-semibold">
        What changed in this version
      </h3>
      <p className="text-sm text-muted-foreground">
        {accepted} of {changes.length} suggested rewrites were applied. Rewrites that added facts not in your resume
        were blocked, and the original text was kept.
      </p>
      <ul className="divide-y border-y">
        {changes.map((c, i) => (
          <li key={i} className="grid gap-2 py-4 text-sm md:grid-cols-2 md:gap-6">
            <div>
              <p className="text-xs text-muted-foreground">{c.location}: before</p>
              <p className="mt-1">{c.original || <span className="text-muted-foreground">(empty)</span>}</p>
            </div>
            <div>
              <p className="text-xs text-muted-foreground">After</p>
              {c.blocked ? (
                <p className="mt-1 text-rust">Kept the original. {c.issues.join(" ")}</p>
              ) : (
                <p className="mt-1 font-medium">{c.improved}</p>
              )}
              {c.suggestion_for_user && <p className="mt-1 text-muted-foreground">{c.suggestion_for_user}</p>}
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}

function RolePicker({ report, resumeId, versionId }: { report: AnalysisReport; resumeId: string; versionId: string }) {
  const { data } = useProfile();
  const analyze = useAnalyze();
  const [role, setRole] = React.useState(report.target_role ?? "");
  React.useEffect(() => setRole(report.target_role ?? ""), [report.target_role]);
  const options = data?.profile.target_roles ?? [];
  return (
    <form
      className="flex flex-wrap items-end gap-2"
      onSubmit={async (e) => {
        e.preventDefault();
        try {
          await analyze.mutateAsync({ resume_id: resumeId, version_id: versionId, target_role: role.trim() });
          toast.success("Review updated");
        } catch (err) {
          toast.error(err instanceof Error ? err.message : "Couldn't update the review.");
        }
      }}
    >
      <div className="grid gap-1.5">
        <label htmlFor="review-role" className="text-sm font-medium">
          Check keywords for
        </label>
        <Input
          id="review-role"
          list="review-role-options"
          value={role}
          onChange={(e) => setRole(e.target.value)}
          placeholder="e.g. Backend Developer"
          className="w-60"
        />
        <datalist id="review-role-options">
          {options.map((o) => (
            <option key={o} value={o} />
          ))}
        </datalist>
      </div>
      <Button type="submit" variant="outline" disabled={analyze.isPending}>
        {analyze.isPending && <Loader2 className="animate-spin" aria-hidden />}
        Update review
      </Button>
    </form>
  );
}

function TailorForm({
  resumeId,
  aiReady,
  onCreated,
}: {
  resumeId: string;
  aiReady: boolean;
  onCreated: (v: VersionDetail) => void;
}) {
  const { data } = useProfile();
  const optimize = useOptimize();
  const [role, setRole] = React.useState(data?.profile.target_roles[0] ?? "");
  return (
    <section aria-labelledby="tailor-heading" className="space-y-3 rounded-lg border bg-card p-5">
      <h3 id="tailor-heading" className="text-2xl font-semibold">
        Make a version for a specific role
      </h3>
      <p className="text-sm text-muted-foreground">
        Creates a new version with a rewritten summary, tightened weak bullets and skills ordered for the role. Your
        original stays as it is. Every rewrite is checked so no new facts are added.
      </p>
      <form
        className="flex flex-wrap gap-2"
        onSubmit={async (e) => {
          e.preventDefault();
          if (!role.trim()) return;
          try {
            const v = await optimize.mutateAsync({ resume_id: resumeId, target_role: role.trim() });
            toast.success(`Created “${v.label}”`);
            onCreated(v);
          } catch (err) {
            toast.error(
              err instanceof ApiError && err.code === "llm_not_configured"
                ? "AI rewriting isn't configured on this server."
                : err instanceof Error
                  ? err.message
                  : "Couldn't create the version.",
            );
          }
        }}
      >
        <Input
          aria-label="Target role"
          value={role}
          onChange={(e) => setRole(e.target.value)}
          placeholder="e.g. Backend Developer"
          className="w-64"
        />
        <Button type="submit" disabled={!aiReady || optimize.isPending || !role.trim()}>
          {optimize.isPending ? <Loader2 className="animate-spin" aria-hidden /> : <Sparkles aria-hidden />}
          {optimize.isPending ? "Writing version" : "Create version"}
        </Button>
      </form>
      {!aiReady && (
        <p className="text-sm text-muted-foreground">
          Needs an AI provider. The server admin can set LLM_PROVIDER, LLM_API_KEY and LLM_MODEL to enable it.
        </p>
      )}
    </section>
  );
}

export function ReviewPanel({
  version,
  resumeId,
  onVersionCreated,
}: {
  version: VersionDetail;
  resumeId: string;
  onVersionCreated: (v: VersionDetail) => void;
}) {
  const system = useSystemStatus();
  const aiReady = !!system.data?.integrations.llm.configured;
  const report = version.analysis;
  if (!report) return <p className="text-muted-foreground">This version hasn&apos;t been reviewed yet.</p>;

  return (
    <div className="space-y-12">
      <section aria-labelledby="score-heading" className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,2fr)]">
        <div>
          <h2 id="score-heading" className="sr-only">
            Overall score
          </h2>
          <p className="text-sm text-muted-foreground">Resume score</p>
          <p className="tabular font-display text-8xl leading-none font-semibold">
            {report.overall_score}
            <span className="text-3xl text-muted-foreground">/100</span>
          </p>
          <div className="mt-3 h-2 w-full max-w-xs overflow-hidden rounded-full bg-muted" aria-hidden>
            <div className="h-full rounded-full bg-signal" style={{ width: `${report.overall_score}%` }} />
          </div>
          <p className="mt-3 max-w-xs text-xs text-muted-foreground">{report.disclaimer}</p>
        </div>
        <div className="space-y-6">
          <RolePicker report={report} resumeId={resumeId} versionId={version.id} />
          {report.top_actions.length > 0 && (
            <div>
              <h3 className="font-sans text-base font-medium">Fix these first</h3>
              <ol className="mt-2 space-y-1.5 text-sm">
                {report.top_actions.map((a, i) => (
                  <li key={a} className="flex gap-3">
                    <span className="tabular font-display text-lg leading-5 font-semibold text-muted-foreground">
                      {i + 1}
                    </span>
                    {a}
                  </li>
                ))}
              </ol>
            </div>
          )}
        </div>
      </section>

      <ChangesList version={version} />

      <section aria-labelledby="breakdown-heading">
        <h2 id="breakdown-heading" className="text-2xl font-semibold">
          How the score was worked out
        </h2>
        <p className="mt-1 text-sm text-muted-foreground">Open a category to see the checks and evidence.</p>
        <div className="mt-3 border-t">
          {report.categories.map((c) => (
            <CategoryRow key={c.key} c={c} />
          ))}
        </div>
      </section>

      <section aria-labelledby="weak-heading">
        <h2 id="weak-heading" className="text-2xl font-semibold">
          Bullets to strengthen
        </h2>
        {report.weak_bullets.length === 0 ? (
          <p className="mt-2 text-sm text-muted-foreground">No weak bullets found.</p>
        ) : (
          <>
            <p className="mt-1 text-sm text-muted-foreground">
              Suggested rewrites only rephrase what you wrote. If a number would help, you&apos;ll be asked for it
              rather than given a made-up one.
            </p>
            <ul className="mt-3 border-t">
              {report.weak_bullets.map((w) => (
                <WeakBulletItem key={w.text} w={w} resumeId={resumeId} role={report.target_role} aiReady={aiReady} />
              ))}
            </ul>
          </>
        )}
      </section>

      {!version.is_optimized && <TailorForm resumeId={resumeId} aiReady={aiReady} onCreated={onVersionCreated} />}
    </div>
  );
}
