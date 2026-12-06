"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Archive, Loader2, Pencil, Plus, RefreshCw, Trash2 } from "lucide-react";
import { toast } from "sonner";

import { sourcesLine } from "@/components/career/market-panel";
import { MilestoneItem, STATUS_LABEL } from "@/components/career/milestone-item";
import { ConfirmDialog } from "@/components/common/confirm-dialog";
import { PageHeader } from "@/components/layout/app-shell";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import {
  useAddMilestone,
  useCreateRoadmap,
  useDeleteRoadmap,
  useReassess,
  useReorderMilestones,
  useRoadmaps,
  useRoles,
  useUpdateRoadmap,
} from "@/hooks/use-career";
import { ApiError } from "@/lib/api/client";
import { formatDate } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { MilestoneStatus, Roadmap } from "@/types/career";

const SELECT = "h-9 w-full rounded-md border bg-background px-2 text-sm";
const SEGMENT: Record<MilestoneStatus, string> = {
  completed: "bg-moss",
  in_progress: "bg-signal",
  not_started: "bg-muted-foreground/25",
  skipped: "bg-muted",
};

function cap(s: string) {
  return s.charAt(0).toUpperCase() + s.slice(1);
}

// ---------------------------------------------------------------- create
function CreateForm({ onCancel }: { onCancel?: () => void }) {
  const params = useSearchParams();
  const router = useRouter();
  const jobId = params.get("job") ?? undefined;
  const roles = useRoles();
  const create = useCreateRoadmap();
  const [role, setRole] = React.useState(params.get("role") ?? "");
  const [location, setLocation] = React.useState(params.get("location") ?? "");
  const [hours, setHours] = React.useState("8");
  const [deadline, setDeadline] = React.useState("");
  const [count, setCount] = React.useState("5");
  const [problem, setProblem] = React.useState<{ code: string; message: string } | null>(null);
  const firstRole = roles.data?.roles.find((r) => r.yours)?.role ?? roles.data?.roles[0]?.role ?? "";
  const chosen = role || firstRole;

  return (
    <section className="max-w-2xl" aria-labelledby="create-h">
      <h2 id="create-h" className="text-2xl font-semibold">
        Build a roadmap
      </h2>
      <p className="mt-1 text-sm text-muted-foreground">
        It starts from your most important skill gaps, orders them so foundations come first, and ends with a project
        that uses them together. You can edit everything afterwards.
      </p>
      <form
        className="mt-5 grid gap-4 sm:grid-cols-2"
        onSubmit={(e) => {
          e.preventDefault();
          setProblem(null);
          create.mutate(
            {
              ...(jobId ? { job_id: jobId } : { role: chosen || undefined, location: location || undefined }),
              weekly_hours: hours ? Number(hours) : undefined,
              deadline: deadline || undefined,
              max_skills: Number(count),
            },
            {
              onSuccess: (rm) => {
                toast.success("Roadmap created");
                router.replace(`/roadmap?id=${rm.id}`);
              },
              onError: (err) => {
                if (err instanceof ApiError) setProblem({ code: err.code, message: err.message });
                else toast.error("Couldn't create the roadmap.");
              },
            },
          );
        }}
      >
        {jobId ? (
          <p className="rounded-md border bg-card p-3 text-sm sm:col-span-2">
            For one posting.{" "}
            <Link href="/roadmap?new=1" className="text-primary hover:underline">
              Plan for a role instead
            </Link>
          </p>
        ) : (
          <>
            <div className="space-y-1.5">
              <Label htmlFor="rm-role">Target role</Label>
              <Input
                id="rm-role"
                list="rm-roles"
                value={role}
                placeholder={firstRole ? cap(firstRole) : "e.g. Backend developer"}
                onChange={(e) => setRole(e.target.value)}
              />
              <datalist id="rm-roles">
                {roles.data?.roles.map((r) => (
                  <option key={r.role} value={r.role} />
                ))}
              </datalist>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="rm-loc">Weigh demand in</Label>
              <select id="rm-loc" className={SELECT} value={location} onChange={(e) => setLocation(e.target.value)}>
                <option value="">All collected postings</option>
                {(roles.data?.preferred_locations ?? [])
                  .filter((l) => l.toLowerCase() !== "remote")
                  .map((l) => (
                    <option key={l} value={l}>
                      {l}
                    </option>
                  ))}
                <option value="India">India</option>
                <option value="remote">Remote</option>
              </select>
            </div>
          </>
        )}
        <div className="space-y-1.5">
          <Label htmlFor="rm-hours">Hours a week</Label>
          <Input
            id="rm-hours"
            type="number"
            min={1}
            max={80}
            value={hours}
            onChange={(e) => setHours(e.target.value)}
          />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="rm-deadline">Deadline (optional)</Label>
          <Input id="rm-deadline" type="date" value={deadline} onChange={(e) => setDeadline(e.target.value)} />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="rm-count">Skills to cover</Label>
          <select id="rm-count" className={SELECT} value={count} onChange={(e) => setCount(e.target.value)}>
            {[2, 3, 4, 5, 6, 8].map((n) => (
              <option key={n} value={n}>
                Up to {n}
              </option>
            ))}
          </select>
        </div>
        {problem && (
          <div role="alert" className="rounded-lg border border-signal/60 bg-signal/10 p-4 text-sm sm:col-span-2">
            <p>{problem.message}</p>
            {problem.code === "no_profile" && (
              <Button asChild size="sm" className="mt-2">
                <Link href="/resume">Upload a resume</Link>
              </Button>
            )}
          </div>
        )}
        <div className="flex flex-wrap items-center gap-3 sm:col-span-2">
          <Button type="submit" disabled={create.isPending}>
            {create.isPending && <Loader2 className="animate-spin" aria-hidden />}
            {create.isPending ? "Building roadmap…" : "Build roadmap"}
          </Button>
          {onCancel && (
            <Button type="button" variant="ghost" onClick={onCancel}>
              Cancel
            </Button>
          )}
          {create.isPending && (
            <span className="text-sm text-muted-foreground" role="status">
              If an AI provider is set up it rewrites the wording, which can take up to a minute.
            </span>
          )}
        </div>
      </form>
    </section>
  );
}

// ---------------------------------------------------------------- detail
function Progress({ rm }: { rm: Roadmap }) {
  const p = rm.progress;
  const total = rm.milestones.reduce((a, m) => a + (m.estimated_hours || 1), 0) || 1;
  return (
    <section aria-label="Progress" className="space-y-2">
      <p className="text-lg">
        <span className="tabular font-semibold">{p.completed}</span> of{" "}
        <span className="tabular font-semibold">{p.milestones}</span> milestones done
        <span className="text-muted-foreground">
          {" "}
          · <span className="tabular">{p.hours_completed}</span> of <span className="tabular">{p.hours_total}</span>{" "}
          estimated hours
        </span>
        {p.overdue > 0 && <span className="text-rust"> · {p.overdue} overdue</span>}
      </p>
      <div className="flex h-2.5 w-full max-w-3xl gap-0.5 overflow-hidden rounded-sm" aria-hidden>
        {rm.milestones.map((m) => (
          <span
            key={m.id}
            className={cn("h-full", SEGMENT[m.status])}
            style={{ width: `${((m.estimated_hours || 1) / total) * 100}%` }}
            title={`${m.title}: ${STATUS_LABEL[m.status]}`}
          />
        ))}
      </div>
    </section>
  );
}

function Pace({ rm }: { rm: Roadmap }) {
  const update = useUpdateRoadmap(rm.id);
  const [hours, setHours] = React.useState(rm.weekly_hours?.toString() ?? "");
  const [deadline, setDeadline] = React.useState(rm.deadline ?? "");
  React.useEffect(() => {
    setHours(rm.weekly_hours?.toString() ?? "");
    setDeadline(rm.deadline ?? "");
  }, [rm.weekly_hours, rm.deadline]);
  const dirty = hours !== (rm.weekly_hours?.toString() ?? "") || deadline !== (rm.deadline ?? "");
  const sched = rm.basis.schedule;
  return (
    <form
      className="flex flex-wrap items-end gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        update.mutate(
          { weekly_hours: hours ? Number(hours) : null, deadline: deadline || null },
          {
            onSuccess: () => toast.success("Schedule updated"),
            onError: (err) => toast.error(err instanceof Error ? err.message : "Couldn't update the schedule."),
          },
        );
      }}
    >
      <div className="w-32 space-y-1.5">
        <Label htmlFor="pace-hours">Hours a week</Label>
        <Input
          id="pace-hours"
          type="number"
          min={1}
          max={80}
          value={hours}
          onChange={(e) => setHours(e.target.value)}
        />
      </div>
      <div className="w-44 space-y-1.5">
        <Label htmlFor="pace-deadline">Deadline</Label>
        <Input id="pace-deadline" type="date" value={deadline} onChange={(e) => setDeadline(e.target.value)} />
      </div>
      <Button type="submit" variant="outline" disabled={!dirty || update.isPending}>
        Update schedule
      </Button>
      {sched?.end && (
        <p className="pb-2 text-sm text-muted-foreground">
          Finishes around <span className="font-medium text-foreground">{formatDate(sched.end)}</span>
        </p>
      )}
      {!sched?.end && sched?.hours_per_week_needed != null && (
        <p className="pb-2 text-sm text-muted-foreground">
          Needs about {sched.hours_per_week_needed} hours a week to meet the deadline.
        </p>
      )}
    </form>
  );
}

function Reassess({ rm }: { rm: Roadmap }) {
  const [on, setOn] = React.useState(false);
  const q = useReassess(rm.id, on);
  const add = useAddMilestone(rm.id);
  return (
    <section aria-labelledby="reassess-h" className="rounded-lg border p-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 id="reassess-h" className="font-sans text-base font-semibold">
            Check against your profile now
          </h2>
          <p className="text-sm text-muted-foreground">
            Re-runs the gap analysis. It only suggests changes; your roadmap stays as it is unless you edit it.
          </p>
        </div>
        <Button variant="outline" onClick={() => (on ? q.refetch() : setOn(true))} disabled={q.isFetching}>
          {q.isFetching ? <Loader2 className="animate-spin" aria-hidden /> : <RefreshCw aria-hidden />}
          Check now
        </Button>
      </div>
      {q.data && (
        <div className="mt-4 space-y-3 text-sm">
          {!q.data.available ? (
            <p>{q.data.reason}</p>
          ) : (
            <>
              {q.data.now_on_profile!.length > 0 ? (
                <p>
                  <span className="font-medium">Now on your profile:</span>{" "}
                  {q.data.now_on_profile!.map((s) => s.display).join(", ")}. You could mark those milestones done or
                  skip them.
                </p>
              ) : (
                <p className="text-muted-foreground">None of the planned skills is on your profile yet.</p>
              )}
              {q.data.new_gaps!.length > 0 ? (
                <div>
                  <p className="font-medium">Important gaps not in this roadmap:</p>
                  <ul className="mt-1 space-y-1">
                    {q.data.new_gaps!.map((g) => (
                      <li key={g.skill} className="flex flex-wrap items-center justify-between gap-2">
                        <span>
                          {g.display} <span className="text-muted-foreground">· {g.priority_label} priority</span>
                        </span>
                        <Button
                          size="sm"
                          variant="ghost"
                          disabled={add.isPending}
                          onClick={() =>
                            add.mutate({ skill: g.skill }, { onSuccess: () => toast.success(`Added ${g.display}`) })
                          }
                        >
                          <Plus aria-hidden />
                          Add as milestone
                        </Button>
                      </li>
                    ))}
                  </ul>
                </div>
              ) : (
                <p className="text-muted-foreground">No new important gaps.</p>
              )}
            </>
          )}
        </div>
      )}
    </section>
  );
}

function AddMilestone({ rm }: { rm: Roadmap }) {
  const add = useAddMilestone(rm.id);
  const [title, setTitle] = React.useState("");
  return (
    <form
      className="flex flex-wrap items-end gap-2 border-t pt-5"
      onSubmit={(e) => {
        e.preventDefault();
        if (!title.trim()) return;
        add.mutate(
          { title: title.trim() },
          {
            onSuccess: () => {
              setTitle("");
              toast.success("Milestone added");
            },
            onError: (err) => toast.error(err instanceof Error ? err.message : "Couldn't add it."),
          },
        );
      }}
    >
      <div className="min-w-64 flex-1 space-y-1.5">
        <Label htmlFor="add-ms">Add a milestone</Label>
        <Input
          id="add-ms"
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          placeholder="e.g. Mock system design interview"
        />
      </div>
      <Button type="submit" variant="outline" disabled={!title.trim() || add.isPending}>
        <Plus aria-hidden />
        Add
      </Button>
    </form>
  );
}

function Title({ rm }: { rm: Roadmap }) {
  const update = useUpdateRoadmap(rm.id);
  const [editing, setEditing] = React.useState(false);
  const [v, setV] = React.useState(rm.title);
  if (editing)
    return (
      <form
        className="flex max-w-2xl gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (!v.trim()) return;
          update.mutate({ title: v.trim() }, { onSuccess: () => setEditing(false) });
        }}
      >
        <Label htmlFor="rm-title" className="sr-only">
          Roadmap title
        </Label>
        <Input id="rm-title" value={v} onChange={(e) => setV(e.target.value)} autoFocus />
        <Button type="submit" size="sm">
          Save
        </Button>
        <Button type="button" size="sm" variant="ghost" onClick={() => setEditing(false)}>
          Cancel
        </Button>
      </form>
    );
  return (
    <div className="flex items-center gap-2">
      <h2 className="text-3xl font-semibold">{rm.title}</h2>
      <Button size="sm" variant="ghost" aria-label="Rename roadmap" onClick={() => (setV(rm.title), setEditing(true))}>
        <Pencil aria-hidden />
      </Button>
    </div>
  );
}

function Detail({ rm, all, onNew }: { rm: Roadmap; all: Roadmap[]; onNew: () => void }) {
  const router = useRouter();
  const update = useUpdateRoadmap(rm.id);
  const del = useDeleteRoadmap();
  const reorder = useReorderMilestones(rm.id);
  const today = new Date().toISOString().slice(0, 10);
  const b = rm.basis;
  const move = (i: number, dir: -1 | 1) => {
    const ids = rm.milestones.map((m) => m.id);
    const j = i + dir;
    [ids[i], ids[j]] = [ids[j], ids[i]];
    reorder.mutate(ids);
  };

  return (
    <div className="max-w-4xl space-y-8">
      <div className="space-y-3">
        {all.length > 1 && (
          <div className="w-full max-w-sm space-y-1.5">
            <Label htmlFor="rm-pick">Roadmap</Label>
            <select
              id="rm-pick"
              className={SELECT}
              value={rm.id}
              onChange={(e) => router.replace(`/roadmap?id=${e.target.value}`)}
            >
              {all.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.title}
                  {r.status !== "active" ? ` (${r.status})` : ""}
                </option>
              ))}
            </select>
          </div>
        )}
        <Title rm={rm} />
        <p className="text-sm text-muted-foreground">
          For <span className="font-medium text-foreground">{cap(rm.target_role)}</span> · created{" "}
          {formatDate(rm.created_at)} ·{" "}
          {rm.generated_by === "template"
            ? "standard wording"
            : rm.generated_by === "ai"
              ? "wording by AI, checked against your profile"
              : "wording partly by AI (some milestones kept the standard text)"}
          {rm.status !== "active" && <> · {rm.status}</>}
        </p>
        {b.market && b.market.sample_size > 0 && (
          <p className="text-xs text-muted-foreground">
            Gaps weighed against {b.market.sample_size} postings
            {sourcesLine(b.market.sources) && <> via {sourcesLine(b.market.sources)}</>}. {b.estimates_note}
          </p>
        )}
      </div>

      {(b.ai_notes ?? []).length > 0 && (
        <details className="text-sm">
          <summary className="cursor-pointer text-primary hover:underline">
            Why some milestones use the standard wording
          </summary>
          <ul className="mt-2 list-disc space-y-0.5 pl-5 text-muted-foreground">
            {b.ai_notes!.map((n) => (
              <li key={n}>{n}</li>
            ))}
          </ul>
        </details>
      )}

      {(b.warnings ?? []).length > 0 && (
        <div role="status" className="rounded-lg border border-signal/60 bg-signal/10 p-4 text-sm">
          {b.warnings!.map((w) => (
            <p key={w}>{w}</p>
          ))}
        </div>
      )}

      <Progress rm={rm} />
      <Pace rm={rm} />

      <section aria-labelledby="ms-h">
        <h2 id="ms-h" className="sr-only">
          Milestones
        </h2>
        <ol>
          {rm.milestones.map((m, i) => (
            <MilestoneItem
              key={m.id}
              m={m}
              index={i}
              count={rm.milestones.length}
              roadmapId={rm.id}
              overdue={
                !!m.target_date && m.target_date < today && (m.status === "not_started" || m.status === "in_progress")
              }
              onMove={(dir) => move(i, dir)}
            />
          ))}
        </ol>
        <AddMilestone rm={rm} />
      </section>

      <Reassess rm={rm} />

      <div className="flex flex-wrap gap-2 border-t pt-5">
        <Button variant="outline" onClick={onNew}>
          <Plus aria-hidden />
          New roadmap
        </Button>
        <Button
          variant="ghost"
          onClick={() =>
            update.mutate(
              { status: rm.status === "archived" ? "active" : "archived" },
              { onSuccess: (r) => toast(r.status === "archived" ? "Roadmap archived" : "Roadmap restored") },
            )
          }
        >
          <Archive aria-hidden />
          {rm.status === "archived" ? "Restore" : "Archive"}
        </Button>
        <ConfirmDialog
          trigger={
            <Button variant="ghost" className="text-muted-foreground hover:text-rust">
              <Trash2 aria-hidden />
              Delete roadmap
            </Button>
          }
          title="Delete this roadmap?"
          description="Its milestones and progress will be deleted. This can't be undone."
          confirmLabel="Delete roadmap"
          destructive
          onConfirm={() =>
            del.mutate(rm.id, {
              onSuccess: () => {
                toast("Roadmap deleted");
                router.replace("/roadmap");
              },
            })
          }
        />
      </div>
    </div>
  );
}

export function RoadmapView() {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const list = useRoadmaps();
  const wantsNew = params.get("new") === "1";
  const id = params.get("id");
  const items = list.data ?? [];
  const current = items.find((r) => r.id === id) ?? items[0];

  return (
    <>
      <PageHeader
        title="Roadmap"
        description="A learning plan built from your skill gaps: ordered milestones with a practice project each, official docs, and rough hour estimates. Edit it, reorder it, and tick things off."
      />
      <div className="px-6 py-8 lg:px-10">
        {list.isPending ? (
          <Skeleton className="h-96 max-w-4xl" />
        ) : list.isError ? (
          <p role="alert" className="text-destructive">
            Couldn&apos;t load your roadmaps: {list.error.message}
          </p>
        ) : wantsNew || !current ? (
          <CreateForm onCancel={current ? () => router.replace(pathname) : undefined} />
        ) : (
          <Detail rm={current} all={items} onNew={() => router.replace("/roadmap?new=1")} />
        )}
      </div>
    </>
  );
}
