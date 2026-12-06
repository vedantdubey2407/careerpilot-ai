"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Check, Loader2, Trash2 } from "lucide-react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/common/confirm-dialog";
import { CRITERIA, EvaluationPanel, Steps } from "@/components/interviews/evaluation-panel";
import { PageHeader } from "@/components/layout/app-shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { useRoles } from "@/hooks/use-career";
import {
  useAnswer,
  useDeleteInterview,
  useFinishInterview,
  useInterview,
  useInterviewHistory,
  useStartInterview,
} from "@/hooks/use-interviews";
import { ApiError } from "@/lib/api/client";
import { formatDate } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { InterviewResult, InterviewSession, QuestionCategory } from "@/types/interviews";

const KINDS: { value: QuestionCategory; label: string }[] = [
  { value: "technical", label: "Technical" },
  { value: "project", label: "Your projects" },
  { value: "resume", label: "Your experience" },
  { value: "behavioral", label: "Behavioral" },
  { value: "hr", label: "HR" },
  { value: "job_specific", label: "The posting" },
];

// ---------------------------------------------------------------- start + history
function StartForm() {
  const params = useSearchParams();
  const router = useRouter();
  const jobId = params.get("job") ?? undefined;
  const roles = useRoles();
  const start = useStartInterview();
  const [role, setRole] = React.useState("");
  const [count, setCount] = React.useState("6");
  const [kinds, setKinds] = React.useState<QuestionCategory[]>([]);
  const placeholder = roles.data?.roles.find((r) => r.yours)?.role ?? "Backend developer";

  return (
    <section aria-labelledby="start-h" className="max-w-2xl">
      <h2 id="start-h" className="text-2xl font-semibold">
        Start a mock interview
      </h2>
      <p className="mt-1 text-sm text-muted-foreground">
        Questions come from your resume, the role and, if you pick one, the posting. Answer one at a time; each answer
        is scored against a six-part rubric with a reason for every score.
      </p>
      <form
        className="mt-5 grid gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          start.mutate(
            {
              ...(jobId ? { job_id: jobId } : { role: role.trim() || undefined }),
              count: Number(count),
              categories: kinds.length ? kinds : undefined,
            },
            {
              onSuccess: (s) => router.replace(`/interviews?id=${s.id}`),
              onError: (err) => toast.error(err instanceof ApiError ? err.message : "Couldn't start the interview."),
            },
          );
        }}
      >
        {jobId ? (
          <p className="rounded-md border bg-card p-3 text-sm">
            For one posting.{" "}
            <Link href="/interviews" className="text-primary hover:underline">
              Practise for a role instead
            </Link>
          </p>
        ) : (
          <div className="space-y-1.5">
            <Label htmlFor="iv-role">Role</Label>
            <Input
              id="iv-role"
              list="iv-roles"
              value={role}
              onChange={(e) => setRole(e.target.value)}
              placeholder={placeholder}
            />
            <datalist id="iv-roles">
              {roles.data?.roles.map((r) => (
                <option key={r.role} value={r.role} />
              ))}
            </datalist>
          </div>
        )}
        <fieldset>
          <legend className="text-sm font-medium">Question types (leave empty for a mix)</legend>
          <div className="mt-2 flex flex-wrap gap-x-5 gap-y-2">
            {KINDS.filter((k) => k.value !== "job_specific" || jobId).map((k) => (
              <label key={k.value} className="flex items-center gap-2 text-sm">
                <Checkbox
                  checked={kinds.includes(k.value)}
                  onCheckedChange={(c) =>
                    setKinds(c === true ? [...kinds, k.value] : kinds.filter((x) => x !== k.value))
                  }
                />
                {k.label}
              </label>
            ))}
          </div>
        </fieldset>
        <div className="w-40 space-y-1.5">
          <Label htmlFor="iv-count">Questions</Label>
          <select
            id="iv-count"
            className="h-9 w-full rounded-md border bg-background px-2 text-sm"
            value={count}
            onChange={(e) => setCount(e.target.value)}
          >
            {[3, 4, 5, 6, 8, 10].map((n) => (
              <option key={n} value={n}>
                {n}
              </option>
            ))}
          </select>
        </div>
        <div className="flex items-center gap-3">
          <Button type="submit" disabled={start.isPending}>
            {start.isPending && <Loader2 className="animate-spin" aria-hidden />}
            {start.isPending ? "Preparing questions…" : "Start interview"}
          </Button>
          {start.isPending && (
            <span role="status" className="text-sm text-muted-foreground">
              With an AI provider this can take up to a minute.
            </span>
          )}
        </div>
      </form>
    </section>
  );
}

function History() {
  const h = useInterviewHistory();
  const del = useDeleteInterview();
  if (h.isPending) return <Skeleton className="h-32 max-w-3xl" />;
  const items = h.data ?? [];
  if (!items.length) return null;
  return (
    <section aria-labelledby="hist-h" className="max-w-3xl">
      <h2 id="hist-h" className="text-2xl font-semibold">
        Past interviews
      </h2>
      <ul className="mt-3 divide-y border-y">
        {items.map((s) => {
          const r = s.result ?? s.live;
          return (
            <li key={s.id} className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm">
              <div className="min-w-0">
                <Link href={`/interviews?id=${s.id}`} className="font-medium hover:text-primary hover:underline">
                  {s.target}
                </Link>
                <span className="text-muted-foreground">
                  {" "}
                  · {formatDate(s.created_at)} · {s.progress.answered} of {s.progress.questions} answered
                  {s.status === "active" ? " · in progress" : ""}
                </span>
              </div>
              <div className="flex items-center gap-3">
                {r?.overall != null && (
                  <span className="text-muted-foreground">
                    Average <span className="tabular font-semibold text-foreground">{r.overall}</span> / 5
                  </span>
                )}
                <ConfirmDialog
                  trigger={
                    <Button size="sm" variant="ghost" aria-label={`Delete interview for ${s.target}`}>
                      <Trash2 aria-hidden />
                    </Button>
                  }
                  title="Delete this interview?"
                  description="Its questions, answers and scores will be deleted."
                  confirmLabel="Delete"
                  destructive
                  onConfirm={() => del.mutate(s.id)}
                />
              </div>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

// ---------------------------------------------------------------- session
function Summary({ r }: { r: InterviewResult }) {
  const label = (c: string | null) => CRITERIA.find((x) => x.key === c)?.label ?? c;
  return (
    <section aria-labelledby="sum-h" className="space-y-4 rounded-lg border bg-card p-5">
      <h2 id="sum-h" className="text-2xl font-semibold">
        Summary
      </h2>
      <p>
        {r.answered} of {r.questions} questions answered
        {r.scored ? `, ${r.scored} scored` : ", none scored (no AI provider)"}.
        {r.overall != null && (
          <>
            {" "}
            Average <span className="tabular font-semibold">{r.overall}</span> / 5. Strongest: {label(r.strongest)};
            weakest: {label(r.weakest)}.
          </>
        )}
      </p>
      {r.scored > 0 && (
        <table className="w-full max-w-xl text-sm">
          <caption className="sr-only">Average per criterion</caption>
          <tbody>
            {CRITERIA.map((c) => {
              const ch = r.compared_with?.change[c.key];
              return (
                <tr key={c.key} className="border-t">
                  <th scope="row" className="py-2 pr-3 text-left font-medium">
                    {c.label}
                  </th>
                  <td className="py-2">
                    <Steps score={r.criteria[c.key]} label={c.label} />
                  </td>
                  <td className="tabular py-2 text-right text-xs">
                    {ch != null && (
                      <span className={ch > 0 ? "text-moss" : ch < 0 ? "text-rust" : "text-muted-foreground"}>
                        {ch > 0 ? "+" : ""}
                        {ch} since last time
                      </span>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
      <p className="text-xs text-muted-foreground">{r.scale}.</p>
    </section>
  );
}

function Session({ s }: { s: InterviewSession }) {
  const router = useRouter();
  const answer = useAnswer(s.id);
  const finish = useFinishInterview(s.id);
  const [currentId, setCurrentId] = React.useState(s.next_question_id ?? s.questions[0]?.id);
  const [text, setText] = React.useState("");
  const [retry, setRetry] = React.useState(false);
  const q = s.questions.find((x) => x.id === currentId) ?? s.questions[0];
  const last = q.answers.at(-1);
  const showForm = s.status === "active" && (!last || retry);
  const idx = s.questions.indexOf(q);
  const go = (id: string) => {
    setCurrentId(id);
    setText("");
    setRetry(false);
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <div>
          <h2 className="text-3xl font-semibold">{s.target}</h2>
          <p className="text-sm text-muted-foreground">
            Started {formatDate(s.created_at)} · {s.progress.answered} of {s.progress.questions} answered
            {s.question_sources.includes("ai")
              ? " · questions partly written by AI and checked"
              : " · standard questions"}
          </p>
        </div>
        <Button variant="outline" onClick={() => router.replace("/interviews")}>
          All interviews
        </Button>
      </div>
      {s.notes.length > 0 && (
        <details className="text-sm">
          <summary className="cursor-pointer text-primary hover:underline">
            Notes on how these questions were made
          </summary>
          <ul className="mt-1 list-disc pl-5 text-muted-foreground">
            {s.notes.map((n) => (
              <li key={n}>{n}</li>
            ))}
          </ul>
        </details>
      )}

      {s.result && <Summary r={s.result} />}

      <div className="grid gap-6 lg:grid-cols-[15rem_minmax(0,1fr)]">
        <nav aria-label="Questions">
          <ol className="space-y-1">
            {s.questions.map((x, i) => (
              <li key={x.id}>
                <button
                  type="button"
                  onClick={() => go(x.id)}
                  aria-current={x.id === q.id ? "step" : undefined}
                  className={cn(
                    "flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-sm hover:bg-muted",
                    x.id === q.id && "bg-accent font-medium",
                  )}
                >
                  <span className="tabular w-5 text-muted-foreground">{i + 1}</span>
                  <span className="flex-1 truncate">{x.category_label}</span>
                  {x.answered && <Check className="size-4 text-moss" aria-label="answered" />}
                </button>
              </li>
            ))}
          </ol>
        </nav>

        <div className="min-w-0 space-y-5">
          <div>
            <div className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
              <span>
                Question {idx + 1} of {s.questions.length}
              </span>
              <Badge variant="secondary">{q.category_label}</Badge>
              {q.source === "ai" && <span className="text-xs">written by AI, checked against your resume</span>}
            </div>
            <p className="mt-2 font-display text-2xl leading-snug font-semibold">{q.question}</p>
          </div>

          {showForm ? (
            <form
              className="space-y-3"
              onSubmit={(e) => {
                e.preventDefault();
                answer.mutate(
                  { question_id: q.id, answer: text },
                  {
                    onSuccess: () => {
                      setText("");
                      setRetry(false);
                    },
                    onError: (err) => toast.error(err instanceof Error ? err.message : "Couldn't submit."),
                  },
                );
              }}
            >
              <Label htmlFor="iv-answer">Your answer</Label>
              <Textarea
                id="iv-answer"
                rows={8}
                value={text}
                onChange={(e) => setText(e.target.value)}
                placeholder="Answer as you would out loud. For experience questions, say what the situation was, what you did and what happened."
              />
              <div className="flex flex-wrap items-center gap-3">
                <Button type="submit" disabled={!text.trim() || answer.isPending}>
                  {answer.isPending && <Loader2 className="animate-spin" aria-hidden />}
                  {answer.isPending ? "Scoring your answer…" : "Submit answer"}
                </Button>
                {retry && (
                  <Button type="button" variant="ghost" onClick={() => setRetry(false)}>
                    Cancel
                  </Button>
                )}
                <span className="tabular text-xs text-muted-foreground">
                  {text.trim() ? text.trim().split(/\s+/).length : 0} words
                </span>
              </div>
            </form>
          ) : last ? (
            <>
              <div>
                <h3 className="text-sm font-semibold">
                  Your answer{q.answers.length > 1 ? ` (attempt ${q.answers.length})` : ""}
                </h3>
                <p className="mt-1 whitespace-pre-wrap text-sm">{last.answer}</p>
              </div>
              <EvaluationPanel ev={last} />
              {q.answers.length > 1 && (
                <p className="text-sm text-muted-foreground">
                  Earlier attempts:{" "}
                  {q.answers
                    .slice(0, -1)
                    .map((a) => (a.average != null ? `${a.average}/5` : "not scored"))
                    .join(", ")}
                  .
                </p>
              )}
              {s.status === "active" && (
                <div className="flex flex-wrap gap-2">
                  <Button variant="outline" onClick={() => setRetry(true)}>
                    Try this question again
                  </Button>
                  {s.next_question_id && <Button onClick={() => go(s.next_question_id!)}>Next question</Button>}
                </div>
              )}
            </>
          ) : (
            <p className="text-sm text-muted-foreground">Not answered.</p>
          )}

          {s.status === "active" && s.progress.answered > 0 && (
            <div className="border-t pt-4">
              <Button
                variant={s.next_question_id ? "ghost" : "default"}
                disabled={finish.isPending}
                onClick={() =>
                  finish.mutate(undefined, {
                    onSuccess: () => window.scrollTo({ top: 0, behavior: "smooth" }),
                    onError: (err) => toast.error(err instanceof Error ? err.message : "Couldn't finish."),
                  })
                }
              >
                Finish and see summary
              </Button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

export function InterviewsView() {
  const params = useSearchParams();
  const id = params.get("id");
  const session = useInterview(id);
  return (
    <>
      <PageHeader
        title="Mock interviews"
        description="Practise with questions drawn from your resume, the role and the posting. Every answer gets rubric scores with reasons, specific feedback, and a stronger version that only uses what you said."
      />
      <div className="px-6 py-8 lg:px-10">
        {id ? (
          session.isPending ? (
            <Skeleton className="h-96" />
          ) : session.isError ? (
            <p role="alert" className="text-destructive">
              Couldn&apos;t load this interview: {session.error.message}
            </p>
          ) : (
            <Session key={session.data.id} s={session.data} />
          )
        ) : (
          <div className="space-y-10">
            <StartForm />
            <History />
          </div>
        )}
      </div>
    </>
  );
}
