"use client";

import * as React from "react";
import { ArrowDown, ArrowUp, ExternalLink, Pencil, Trash2 } from "lucide-react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/common/confirm-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { type MilestonePatch, useDeleteMilestone, useSetSkillStatus, useUpdateMilestone } from "@/hooks/use-career";
import { formatDate } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { Milestone, MilestoneStatus } from "@/types/career";

export const STATUS_LABEL: Record<MilestoneStatus, string> = {
  not_started: "Not started",
  in_progress: "In progress",
  completed: "Completed",
  skipped: "Skipped",
};

function EditForm({ m, onDone, save }: { m: Milestone; onDone: () => void; save: (p: MilestonePatch) => void }) {
  const [f, setF] = React.useState({
    title: m.title,
    objective: m.objective ?? "",
    topics: m.topics.join(", "),
    project: m.project ?? "",
    hours: m.estimated_hours?.toString() ?? "",
    date: m.target_date ?? "",
    notes: m.notes ?? "",
  });
  const id = (k: string) => `ms-${m.id}-${k}`;
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
    setF({ ...f, [k]: e.target.value });
  return (
    <form
      className="grid gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        if (!f.title.trim()) return toast.error("A milestone needs a title.");
        save({
          title: f.title.trim(),
          objective: f.objective.trim() || null,
          topics: f.topics
            .split(",")
            .map((t) => t.trim())
            .filter(Boolean),
          project: f.project.trim() || null,
          estimated_hours: f.hours ? Number(f.hours) : null,
          target_date: f.date || null,
          notes: f.notes.trim() || null,
        });
        onDone();
      }}
    >
      <div className="space-y-1.5">
        <Label htmlFor={id("title")}>Title</Label>
        <Input id={id("title")} value={f.title} onChange={set("title")} autoFocus />
      </div>
      <div className="space-y-1.5">
        <Label htmlFor={id("objective")}>Objective</Label>
        <Textarea id={id("objective")} rows={2} value={f.objective} onChange={set("objective")} />
      </div>
      <div className="space-y-1.5">
        <Label htmlFor={id("topics")}>Topics (comma-separated)</Label>
        <Input id={id("topics")} value={f.topics} onChange={set("topics")} />
      </div>
      <div className="space-y-1.5">
        <Label htmlFor={id("project")}>Practice project</Label>
        <Textarea id={id("project")} rows={3} value={f.project} onChange={set("project")} />
      </div>
      <div className="grid grid-cols-2 gap-3">
        <div className="space-y-1.5">
          <Label htmlFor={id("hours")}>Estimated hours</Label>
          <Input id={id("hours")} type="number" min={0} max={500} value={f.hours} onChange={set("hours")} />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor={id("date")}>Target date</Label>
          <Input id={id("date")} type="date" value={f.date} onChange={set("date")} />
        </div>
      </div>
      <div className="space-y-1.5">
        <Label htmlFor={id("notes")}>Your notes</Label>
        <Textarea id={id("notes")} rows={2} value={f.notes} onChange={set("notes")} />
      </div>
      <div className="flex gap-2">
        <Button type="submit" size="sm">
          Save milestone
        </Button>
        <Button type="button" size="sm" variant="ghost" onClick={onDone}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

export function MilestoneItem({
  m,
  index,
  count,
  roadmapId,
  overdue,
  onMove,
}: {
  m: Milestone;
  index: number;
  count: number;
  roadmapId: string;
  overdue: boolean;
  onMove: (dir: -1 | 1) => void;
}) {
  const [editing, setEditing] = React.useState(false);
  const update = useUpdateMilestone(roadmapId);
  const del = useDeleteMilestone(roadmapId);
  const setSkill = useSetSkillStatus();
  // Finishing a milestone doesn't change your profile by itself; it offers to, so matches can update.
  const offerSkills = () => {
    if (!m.skills.length) return;
    const names = m.skills.map((s) => s.display).join(", ");
    toast(`Add ${names} to your profile?`, {
      description: "Marked as a skill you're still building, so matches and skill gaps take it into account.",
      action: {
        label: "Add",
        onClick: () =>
          Promise.all(m.skills.map((s) => setSkill.mutateAsync({ skill: s.skill, status: "needs_improvement" }))).then(
            () => toast.success(`Added ${names}`),
          ),
      },
      duration: 10000,
    });
  };
  const done = m.status === "completed";
  const save = (p: MilestonePatch, msg?: string) =>
    update.mutate(
      { id: m.id, ...p },
      {
        onSuccess: () => msg && toast.success(msg),
        onError: (e) => toast.error(e instanceof Error ? e.message : "Couldn't save that."),
      },
    );

  return (
    <li
      className={cn(
        "grid grid-cols-[2.25rem_minmax(0,1fr)] gap-x-3 border-t py-5",
        m.status === "skipped" && "opacity-60",
      )}
    >
      <div className="flex flex-col items-center gap-2 pt-1">
        <Checkbox
          id={`done-${m.id}`}
          checked={done}
          disabled={update.isPending}
          onCheckedChange={(c) =>
            update.mutate(
              { id: m.id, status: c === true ? "completed" : "in_progress" },
              {
                onSuccess: () => {
                  if (c !== true) return;
                  toast.success(`Completed “${m.title}”`);
                  offerSkills();
                },
                onError: (e) => toast.error(e instanceof Error ? e.message : "Couldn't save that."),
              },
            )
          }
          aria-label={done ? `Mark “${m.title}” not completed` : `Mark “${m.title}” completed`}
        />
        <span className="tabular font-display text-lg font-semibold text-muted-foreground">{index + 1}</span>
      </div>
      <div className="min-w-0">
        {editing ? (
          <EditForm m={m} onDone={() => setEditing(false)} save={(p) => save(p, "Milestone saved")} />
        ) : (
          <>
            <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
              <h3 className="font-sans text-base font-semibold">{m.title}</h3>
              <div className="flex flex-wrap items-center gap-3 text-xs text-muted-foreground">
                {m.estimated_hours != null && <span className="tabular">~{m.estimated_hours} h</span>}
                {m.target_date && (
                  <span className={cn("tabular", overdue && "font-medium text-rust")}>
                    {overdue ? "Overdue · " : "By "}
                    {formatDate(m.target_date)}
                  </span>
                )}
                <label className="sr-only" htmlFor={`status-${m.id}`}>
                  Status of {m.title}
                </label>
                <select
                  id={`status-${m.id}`}
                  value={m.status}
                  disabled={update.isPending}
                  onChange={(e) => save({ status: e.target.value as MilestoneStatus })}
                  className="h-7 rounded-md border bg-background px-1.5 text-xs text-foreground"
                >
                  {Object.entries(STATUS_LABEL).map(([v, l]) => (
                    <option key={v} value={v}>
                      {l}
                    </option>
                  ))}
                </select>
              </div>
            </div>
            {m.skills.length > 0 && (
              <div className="mt-1.5 flex flex-wrap gap-1.5">
                {m.skills.map((s) => (
                  <Badge key={s.skill} variant="secondary">
                    {s.display}
                  </Badge>
                ))}
              </div>
            )}
            {m.objective && <p className="mt-2 max-w-prose text-sm">{m.objective}</p>}
            {m.topics.length > 0 && (
              <p className="mt-2 text-sm text-muted-foreground">
                <span className="font-medium text-foreground">Topics: </span>
                {m.topics.join(" · ")}
              </p>
            )}
            {m.project && (
              <p className="mt-2 max-w-prose text-sm">
                <span className="font-medium">Project: </span>
                {m.project}
              </p>
            )}
            {m.resources.length > 0 && (
              <ul className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-sm">
                {m.resources.map((r) => (
                  <li key={r.title}>
                    {r.url ? (
                      <a
                        href={r.url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 text-primary hover:underline"
                      >
                        {r.title}
                        <ExternalLink className="size-3" aria-hidden />
                      </a>
                    ) : (
                      <span className="text-muted-foreground">{r.title}</span>
                    )}
                  </li>
                ))}
              </ul>
            )}
            {m.notes && <p className="mt-2 rounded-md bg-muted p-2 text-sm">{m.notes}</p>}
            <div className="mt-3 flex flex-wrap gap-1">
              <Button size="sm" variant="ghost" onClick={() => setEditing(true)}>
                <Pencil aria-hidden />
                Edit
              </Button>
              <Button
                size="sm"
                variant="ghost"
                disabled={index === 0}
                onClick={() => onMove(-1)}
                aria-label={`Move “${m.title}” up`}
              >
                <ArrowUp aria-hidden />
              </Button>
              <Button
                size="sm"
                variant="ghost"
                disabled={index === count - 1}
                onClick={() => onMove(1)}
                aria-label={`Move “${m.title}” down`}
              >
                <ArrowDown aria-hidden />
              </Button>
              <ConfirmDialog
                trigger={
                  <Button
                    size="sm"
                    variant="ghost"
                    className="text-muted-foreground hover:text-rust"
                    aria-label={`Delete “${m.title}”`}
                  >
                    <Trash2 aria-hidden />
                  </Button>
                }
                title="Delete this milestone?"
                description={`“${m.title}” will be removed from the roadmap.`}
                confirmLabel="Delete milestone"
                destructive
                onConfirm={() => del.mutate(m.id, { onSuccess: () => toast("Milestone deleted") })}
              />
            </div>
          </>
        )}
      </div>
    </li>
  );
}
