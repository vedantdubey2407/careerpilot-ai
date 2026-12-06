"use client";

import Link from "next/link";
import { Check, ExternalLink, ShieldCheck, ShieldX, X } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import type { Approval, Card, JobLite } from "@/types/assistant";

function JobLine({ job }: { job: JobLite }) {
  return (
    <li className="flex items-baseline justify-between gap-3 py-1.5">
      <div className="min-w-0">
        <Link href={`/jobs/${job.id}`} className="font-medium hover:text-primary hover:underline">
          {job.title}
        </Link>
        <span className="text-muted-foreground">
          {" "}
          · {job.company}
          {job.location ? ` · ${job.location}` : ""}
        </span>
        {job.is_demo && (
          <Badge variant="signal" className="ml-2">
            Sample
          </Badge>
        )}
      </div>
      {job.match_score != null && (
        <span className="tabular shrink-0 text-sm text-muted-foreground">
          Match{" "}
          <span className="font-display text-base font-semibold text-foreground">{Math.round(job.match_score)}</span>
        </span>
      )}
    </li>
  );
}

function Shell({
  title,
  subtitle,
  children,
  href,
  hrefLabel,
}: {
  title: string;
  subtitle?: string;
  children: React.ReactNode;
  href?: string;
  hrefLabel?: string;
}) {
  return (
    <section className="rounded-md border bg-card p-4 text-sm">
      <div className="mb-2 flex items-baseline justify-between gap-3">
        <div className="min-w-0">
          <h4 className="font-sans text-sm font-semibold">{title}</h4>
          {subtitle && <p className="truncate text-xs text-muted-foreground">{subtitle}</p>}
        </div>
        {href && (
          <Link href={href} className="shrink-0 text-xs text-primary hover:underline">
            {hrefLabel}
          </Link>
        )}
      </div>
      {children}
    </section>
  );
}

function List({ items, tone }: { items: string[]; tone: "have" | "missing" }) {
  if (!items.length) return <p className="text-muted-foreground">None</p>;
  return (
    <div className="flex flex-wrap gap-1.5">
      {items.map((s) => (
        <Badge key={s} variant={tone === "have" ? "matched" : "missing"}>
          {s}
        </Badge>
      ))}
    </div>
  );
}

export function ResultCard({ card }: { card: Card }) {
  switch (card.type) {
    case "jobs":
      return (
        <Shell
          title={`${card.total} posting${card.total === 1 ? "" : "s"} found`}
          subtitle={card.query.replace(/^User request:\s*/i, "")}
          href="/jobs"
          hrefLabel="Open job search"
        >
          {card.items.length === 0 ? (
            <p className="text-muted-foreground">No postings matched.</p>
          ) : (
            <ul className="divide-y">
              {card.items.slice(0, 5).map((j) => (
                <JobLine key={j.id} job={j} />
              ))}
            </ul>
          )}
        </Shell>
      );
    case "job":
      return (
        <Shell title="Posting">
          <ul>
            <JobLine job={card.item} />
          </ul>
        </Shell>
      );
    case "match":
      return (
        <Shell title={`Fit for ${card.job.title}`} href="/recommendations" hrefLabel="See all matches">
          <p>
            <span className="tabular font-display text-2xl font-semibold">{Math.round(card.job.match_score ?? 0)}</span>
            <span className="text-muted-foreground"> / 100. {card.explanation.summary}</span>
          </p>
          {card.explanation.concerns.length > 0 && (
            <ul className="mt-2 list-disc pl-5 text-muted-foreground">
              {card.explanation.concerns.slice(0, 3).map((c) => (
                <li key={c}>{c}</li>
              ))}
            </ul>
          )}
        </Shell>
      );
    case "skill_gap":
      return (
        <Shell title={`Skills for ${card.job.title}`}>
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <p className="mb-1 text-xs text-muted-foreground">Required, on your profile</p>
              <List items={card.have_required} tone="have" />
            </div>
            <div>
              <p className="mb-1 text-xs text-muted-foreground">Required, not on your profile</p>
              <List items={card.missing_required} tone="missing" />
            </div>
          </div>
          <p className="mt-2 text-xs text-muted-foreground">
            “Not on your profile” means your resume doesn&apos;t mention it, not that you don&apos;t have it.
          </p>
        </Shell>
      );
    case "skill_priorities":
      return (
        <Shell title={`Skills your top ${card.analysed_postings} matches ask for most`}>
          <ol className="list-decimal space-y-0.5 pl-5">
            {card.items.slice(0, 6).map((i) => (
              <li key={i.skill}>
                {i.skill} <span className="text-muted-foreground">· {i.postings} postings</span>
              </li>
            ))}
          </ol>
        </Shell>
      );
    case "skill_gaps":
      return (
        <Shell
          title={`Skill gaps for ${card.target}`}
          subtitle={
            card.market && card.market.sample_size
              ? `Weighed against ${card.market.sample_size} collected postings`
              : undefined
          }
          href={card.href}
          hrefLabel="Open skill gaps"
        >
          {card.gaps.length === 0 ? (
            <p className="text-muted-foreground">No gaps found.</p>
          ) : (
            <ol className="space-y-1">
              {card.gaps.slice(0, 6).map((g) => (
                <li key={g.skill} className="flex items-baseline justify-between gap-3">
                  <span>
                    <span className="tabular mr-1.5 text-muted-foreground">{g.rank}.</span>
                    {g.skill} <span className="text-xs text-muted-foreground">· {g.status}</span>
                  </span>
                  <span className="shrink-0 text-xs text-muted-foreground">{g.priority} priority</span>
                </li>
              ))}
            </ol>
          )}
          <p className="mt-2 text-xs text-muted-foreground">
            {card.summary.high_importance_on_profile} of {card.summary.high_importance} high-importance skills are on
            your profile.
          </p>
        </Shell>
      );
    case "market":
      return (
        <Shell
          title={`Most requested skills${card.role ? ` for ${card.role}` : ""}${card.location ? ` (${card.location})` : ""}`}
          subtitle={`${card.sample_size} collected postings`}
          href={`/skills${card.role ? `?role=${encodeURIComponent(card.role)}` : ""}`}
          hrefLabel="See all"
        >
          <ul className="space-y-0.5">
            {card.top_skills.slice(0, 6).map((s) => (
              <li key={s.skill} className="flex justify-between gap-3">
                <span>{s.skill}</span>
                <span className="tabular text-xs text-muted-foreground">
                  {s.postings} of {card.sample_size}
                </span>
              </li>
            ))}
          </ul>
          <p className={cn("mt-2 text-xs", card.enough_data ? "text-muted-foreground" : "text-foreground")}>
            {card.caveat}
          </p>
        </Shell>
      );
    case "document":
      return (
        <Shell title={card.title} subtitle={card.kind_label} href={card.href} hrefLabel="Edit and export">
          {card.needs_review && (
            <p className="mb-2 text-xs font-medium text-rust">Failed some fact checks: review before using.</p>
          )}
          <p className="line-clamp-4 whitespace-pre-wrap text-muted-foreground">{card.excerpt}</p>
        </Shell>
      );
    case "interview":
      return (
        <Shell
          title={`Mock interview: ${card.target}`}
          subtitle={`${card.questions.length} questions`}
          href={card.href}
          hrefLabel="Start answering"
        >
          <ol className="list-decimal space-y-0.5 pl-5">
            {card.questions.slice(0, 5).map((q) => (
              <li key={q.question}>
                <span className="text-muted-foreground">{q.category}: </span>
                {q.question}
              </li>
            ))}
          </ol>
        </Shell>
      );
    case "roadmap":
      return (
        <Shell
          title={card.title}
          subtitle={`${card.progress.completed} of ${card.progress.milestones} milestones done · about ${card.progress.hours_total} hours`}
          href={card.href}
          hrefLabel="Open roadmap"
        >
          <ol className="list-decimal space-y-0.5 pl-5">
            {card.milestones.slice(0, 7).map((m) => (
              <li key={m.title} className={cn(m.status === "completed" && "text-muted-foreground")}>
                {m.title}
                {m.status === "completed" && " ✓"}
              </li>
            ))}
          </ol>
          {card.warnings.map((w) => (
            <p key={w} className="mt-2 text-xs">
              {w}
            </p>
          ))}
        </Shell>
      );
    case "resume_analysis":
      return (
        <Shell title="Resume review" href="/resume" hrefLabel="Open resume">
          <p>
            <span className="tabular font-display text-2xl font-semibold">{card.overall_score}</span>
            <span className="text-muted-foreground"> / 100 on CareerPilot&apos;s rubric</span>
          </p>
          {card.top_actions.length > 0 && (
            <ul className="mt-2 list-disc pl-5">
              {card.top_actions.map((a) => (
                <li key={a}>{a}</li>
              ))}
            </ul>
          )}
        </Shell>
      );
    case "rewrite":
      return (
        <Shell title="Suggested rewrite">
          <p className="text-muted-foreground line-through decoration-muted-foreground/50">{card.original}</p>
          {card.improved && card.passed_integrity_check ? (
            <p className="mt-1">{card.improved}</p>
          ) : (
            <p className="mt-1 text-rust">Withheld: the rewrite added facts that aren&apos;t in your resume.</p>
          )}
          <p className="mt-2 flex items-center gap-1 text-xs text-muted-foreground">
            {card.passed_integrity_check ? (
              <ShieldCheck className="size-3.5 text-moss" aria-hidden />
            ) : (
              <ShieldX className="size-3.5 text-rust" aria-hidden />
            )}
            {card.passed_integrity_check
              ? "Checked: adds no new numbers, skills or names."
              : "Failed the integrity check."}
          </p>
        </Shell>
      );
    case "applications":
      return (
        <Shell title="Your application tracker" href="/applications" hrefLabel="Open tracker">
          {card.items.length === 0 ? (
            <p className="text-muted-foreground">Nothing tracked yet.</p>
          ) : (
            <ul className="divide-y">
              {card.items.map((j) => (
                <li key={j.application_id ?? j.id} className="flex justify-between gap-3 py-1.5">
                  {j.id ? (
                    <Link href={`/jobs/${j.id}`} className="hover:underline">
                      {j.title} · {j.company}
                    </Link>
                  ) : (
                    <span>
                      {j.title} · {j.company}
                    </span>
                  )}
                  <span className="text-muted-foreground capitalize">{j.status}</span>
                </li>
              ))}
            </ul>
          )}
        </Shell>
      );
    case "action":
      return (
        <p className={cn("flex items-center gap-2 text-sm", card.done ? "text-moss" : "text-muted-foreground")}>
          {card.done ? <Check className="size-4" aria-hidden /> : <X className="size-4" aria-hidden />}
          {card.done ? `Marked “${card.job.title}” as ${card.status}.` : `Didn't change “${card.job.title}”.`}
        </p>
      );
  }
}

export function ApprovalCard({
  approval,
  onDecide,
  busy,
}: {
  approval: Approval;
  onDecide?: (approved: boolean) => void;
  busy?: boolean;
}) {
  return (
    <section
      className="rounded-md border border-signal/70 bg-signal/10 p-4 text-sm"
      aria-label="Action waiting for your approval"
    >
      <p className="font-medium">{approval.summary}</p>
      {approval.job && (
        <a
          href={approval.job.url}
          target="_blank"
          rel="noopener noreferrer"
          className="mt-1 inline-flex items-center gap-1 text-primary hover:underline"
        >
          {approval.job.is_demo ? "View sample posting" : "View posting"}{" "}
          <ExternalLink className="size-3.5" aria-hidden />
        </a>
      )}
      <p className="mt-1 text-muted-foreground">Nothing changes until you choose.</p>
      {onDecide && (
        <div className="mt-3 flex gap-2">
          <Button size="sm" onClick={() => onDecide(true)} disabled={busy}>
            Approve
          </Button>
          <Button size="sm" variant="outline" onClick={() => onDecide(false)} disabled={busy}>
            Decline
          </Button>
        </div>
      )}
    </section>
  );
}
