"use client";

import * as React from "react";
import Link from "next/link";
import { BellRing, CalendarClock, Plus } from "lucide-react";
import { toast } from "sonner";

import { ApplicationDetail, STATUSES, STATUS_LABEL } from "@/components/applications/application-detail";
import { PageHeader } from "@/components/layout/app-shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { useApplications, useCreateApplication, useReminders, useUpdateApplication } from "@/hooks/use-applications";
import { ApiError } from "@/lib/api/client";
import { formatDate } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { Application, AppStatus } from "@/types/applications";

const ACCENT: Record<AppStatus, string> = {
  saved: "border-t-muted-foreground/40",
  interested: "border-t-[#7a8db5]",
  applied: "border-t-primary",
  assessment: "border-t-[#3b5288]",
  interview: "border-t-signal",
  offer: "border-t-moss",
  rejected: "border-t-rust/60",
  withdrawn: "border-t-muted",
};

function Card({ a, onOpen }: { a: Application; onOpen: () => void }) {
  return (
    <li
      draggable
      onDragStart={(e) => {
        e.dataTransfer.setData("text/application", a.id);
        e.dataTransfer.effectAllowed = "move";
      }}
      className="cursor-grab rounded-md border bg-card p-3 text-sm shadow-xs active:cursor-grabbing"
    >
      <button type="button" onClick={onOpen} className="block w-full text-left focus-visible:outline-none">
        <span className="block font-medium leading-snug hover:text-primary">{a.role}</span>
        <span className="block text-muted-foreground">{a.company}</span>
      </button>
      <div className="mt-2 flex flex-wrap gap-1.5 text-xs">
        {a.interview_at && (
          <span className="inline-flex items-center gap-1 text-foreground">
            <CalendarClock className="size-3" aria-hidden />
            Interview {formatDate(a.interview_at)}
          </span>
        )}
        {a.followup_at && (
          <span
            className={cn(
              "inline-flex items-center gap-1",
              a.followup_due ? "font-medium text-rust" : "text-muted-foreground",
            )}
          >
            <BellRing className="size-3" aria-hidden />
            {a.followup_due ? "Follow up now" : `Follow up ${formatDate(a.followup_at)}`}
          </span>
        )}
        {a.job?.is_demo && <Badge variant="signal">Sample</Badge>}
        {a.job && !a.job.is_active && <span className="text-muted-foreground">Posting closed</span>}
      </div>
    </li>
  );
}

function Column({
  status,
  items,
  onOpen,
  onDropApp,
}: {
  status: AppStatus;
  items: Application[];
  onOpen: (a: Application) => void;
  onDropApp: (id: string, status: AppStatus) => void;
}) {
  const [over, setOver] = React.useState(false);
  return (
    <section
      aria-labelledby={`col-${status}`}
      onDragOver={(e) => {
        if (e.dataTransfer.types.includes("text/application")) {
          e.preventDefault();
          setOver(true);
        }
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        setOver(false);
        const id = e.dataTransfer.getData("text/application");
        if (id) onDropApp(id, status);
      }}
      className={cn(
        "flex w-64 shrink-0 flex-col rounded-lg border border-t-4 bg-muted/40 p-2",
        ACCENT[status],
        over && "bg-accent",
      )}
    >
      <h2
        id={`col-${status}`}
        className="flex items-baseline justify-between px-1 pb-2 font-sans text-sm font-semibold"
      >
        {STATUS_LABEL[status]}
        <span className="tabular text-xs font-normal text-muted-foreground">{items.length}</span>
      </h2>
      <ul className="flex min-h-16 flex-col gap-2">
        {items.map((a) => (
          <Card key={a.id} a={a} onOpen={() => onOpen(a)} />
        ))}
      </ul>
    </section>
  );
}

function AddForm({ onDone }: { onDone: () => void }) {
  const create = useCreateApplication();
  const [f, setF] = React.useState({ company: "", role: "", job_url: "", status: "saved" as AppStatus });
  return (
    <form
      className="mb-6 grid max-w-4xl gap-3 rounded-lg border bg-card p-4 sm:grid-cols-[1fr_1fr_1fr_10rem_auto] sm:items-end"
      onSubmit={(e) => {
        e.preventDefault();
        create.mutate(
          { company: f.company.trim(), role: f.role.trim(), job_url: f.job_url.trim() || undefined, status: f.status },
          {
            onSuccess: () => {
              toast.success(`Added ${f.role} at ${f.company}`);
              onDone();
            },
            onError: (err) => toast.error(err instanceof ApiError ? err.message : "Couldn't add it."),
          },
        );
      }}
    >
      <div className="space-y-1.5">
        <Label htmlFor="new-role">Role</Label>
        <Input id="new-role" value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })} required autoFocus />
      </div>
      <div className="space-y-1.5">
        <Label htmlFor="new-company">Company</Label>
        <Input id="new-company" value={f.company} onChange={(e) => setF({ ...f, company: e.target.value })} required />
      </div>
      <div className="space-y-1.5">
        <Label htmlFor="new-url">Posting link (optional)</Label>
        <Input
          id="new-url"
          type="url"
          value={f.job_url}
          onChange={(e) => setF({ ...f, job_url: e.target.value })}
          placeholder="https://"
        />
      </div>
      <div className="space-y-1.5">
        <Label htmlFor="new-status">Status</Label>
        <select
          id="new-status"
          className="h-9 w-full rounded-md border bg-background px-2 text-sm"
          value={f.status}
          onChange={(e) => setF({ ...f, status: e.target.value as AppStatus })}
        >
          {STATUSES.map((s) => (
            <option key={s.value} value={s.value}>
              {s.label}
            </option>
          ))}
        </select>
      </div>
      <div className="flex gap-2">
        <Button type="submit" disabled={create.isPending}>
          Add
        </Button>
        <Button type="button" variant="ghost" onClick={onDone}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

export function ApplicationsView() {
  const list = useApplications();
  const reminders = useReminders();
  const update = useUpdateApplication();
  const [openId, setOpenId] = React.useState<string | null>(null);
  const [adding, setAdding] = React.useState(false);
  const items = list.data?.items ?? [];
  const open = items.find((a) => a.id === openId) ?? null;
  const due = reminders.data ?? [];

  const move = (id: string, status: AppStatus) => {
    const a = items.find((x) => x.id === id);
    if (!a || a.status === status) return;
    update.mutate(
      { id, status },
      {
        onSuccess: () => toast(`Moved to ${STATUS_LABEL[status]}`),
        onError: (e) => toast.error(e instanceof Error ? e.message : "Couldn't move it."),
      },
    );
  };

  return (
    <>
      <PageHeader
        title="Applications"
        description="Every job you're pursuing, from saved to offer. Drag a card to change its status, or open it to add dates, recruiter details and notes. CareerPilot never applies on your behalf."
        actions={
          !adding && (
            <Button onClick={() => setAdding(true)}>
              <Plus aria-hidden />
              Add an application
            </Button>
          )
        }
      />
      <div className="px-6 py-8 lg:px-10">
        {adding && <AddForm onDone={() => setAdding(false)} />}

        {due.length > 0 && (
          <section
            aria-labelledby="due-h"
            className="mb-6 max-w-4xl rounded-lg border border-signal/60 bg-signal/10 p-4"
          >
            <h2 id="due-h" className="flex items-center gap-2 font-sans text-sm font-semibold">
              <BellRing className="size-4" aria-hidden />
              Follow-ups in the next 7 days
            </h2>
            <ul className="mt-2 space-y-1 text-sm">
              {due.map((a) => (
                <li key={a.id}>
                  <button type="button" className="text-left hover:underline" onClick={() => setOpenId(a.id)}>
                    <span className="font-medium">{a.role}</span> at {a.company}
                  </button>{" "}
                  <span className={a.followup_due ? "font-medium text-rust" : "text-muted-foreground"}>
                    · {a.followup_due ? "due" : formatDate(a.followup_at!)}
                  </span>
                </li>
              ))}
            </ul>
          </section>
        )}

        {list.isPending ? (
          <Skeleton className="h-80" />
        ) : list.isError ? (
          <p role="alert" className="text-destructive">
            Couldn&apos;t load your applications: {list.error.message}
          </p>
        ) : items.length === 0 && !adding ? (
          <div className="max-w-2xl rounded-lg border p-6">
            <p className="font-medium">Nothing tracked yet.</p>
            <p className="mt-1 text-sm text-muted-foreground">
              Save or mark jobs as applied from your matches and they appear here, or add one you found elsewhere.
            </p>
            <div className="mt-4 flex flex-wrap gap-2">
              <Button asChild>
                <Link href="/recommendations">Open your matches</Link>
              </Button>
              <Button variant="outline" onClick={() => setAdding(true)}>
                Add an application
              </Button>
            </div>
          </div>
        ) : (
          <div className="-mx-6 overflow-x-auto px-6 pb-4 lg:-mx-10 lg:px-10">
            <div className="flex gap-3" role="list" aria-label="Application board">
              {STATUSES.map((s) => (
                <div role="listitem" key={s.value}>
                  <Column
                    status={s.value}
                    items={items.filter((a) => a.status === s.value)}
                    onOpen={(a) => setOpenId(a.id)}
                    onDropApp={move}
                  />
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
      <ApplicationDetail app={open} onClose={() => setOpenId(null)} />
    </>
  );
}
