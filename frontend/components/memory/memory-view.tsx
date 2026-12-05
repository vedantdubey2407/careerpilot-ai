"use client";

import * as React from "react";
import { Pencil, Trash2 } from "lucide-react";
import { toast } from "sonner";

import { PageHeader } from "@/components/layout/app-shell";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { useEditMemory, useForgetAll, useForgetMemory, useMemory } from "@/hooks/use-memory";
import { useUpdateProfile } from "@/hooks/use-profile";
import { formatDate } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { Memory } from "@/types/memory";

const CATEGORY: Record<string, string> = {
  job_preference: "Job preferences",
  career_goal: "Career goals",
  profile: "About you",
  skills: "Skills",
  learning_progress: "Learning progress",
  interaction: "How you like answers",
  application_context: "Applications",
};
const KEY: Record<string, string> = {
  target_roles: "Target roles",
  preferred_locations: "Locations",
  work_modes: "Work modes",
  employment_types: "Job types",
  company_preferences: "Companies",
  avoid: "Avoid",
  salary_expectation: "Salary expectation",
  goal: "Goal",
  timeline: "Timeline",
  current_status: "Current status",
  experience_summary: "Experience",
  learning_now: "Learning now",
  want_to_learn: "Want to learn",
  strengths: "Strengths",
  completed: "Completed",
  progress_note: "Progress",
  response_style: "Answer style",
  note: "Note",
};

function MemoryRow({ m }: { m: Memory }) {
  const [editing, setEditing] = React.useState(false);
  const isList = m.items.length > 0;
  const [value, setValue] = React.useState(isList ? m.items.join(", ") : m.value);
  const edit = useEditMemory();
  const forget = useForgetMemory();
  const label = KEY[m.key] ?? m.key;

  const save = () => {
    const items = isList
      ? value
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean)
      : undefined;
    edit.mutate(
      { id: m.id, value: isList ? "" : value, items },
      {
        onSuccess: () => {
          setEditing(false);
          toast.success(`Updated “${label}”`);
        },
        onError: (e) => toast.error(e instanceof Error ? e.message : "Couldn't save that."),
      },
    );
  };

  return (
    <li
      className={cn("grid gap-1 border-t py-3 sm:grid-cols-[10rem_minmax(0,1fr)_auto]", !m.is_active && "opacity-60")}
    >
      <span className="text-sm text-muted-foreground">{label}</span>
      <div className="min-w-0">
        {editing ? (
          <form
            className="flex gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              save();
            }}
          >
            <Label htmlFor={`m-${m.id}`} className="sr-only">
              {label}
            </Label>
            <Input id={`m-${m.id}`} value={value} onChange={(e) => setValue(e.target.value)} autoFocus />
            <Button type="submit" size="sm" disabled={edit.isPending}>
              Save
            </Button>
            <Button type="button" size="sm" variant="ghost" onClick={() => setEditing(false)}>
              Cancel
            </Button>
          </form>
        ) : (
          <p>{isList ? m.items.join(", ") : m.value}</p>
        )}
        <p className="mt-0.5 text-xs text-muted-foreground">
          {m.user_edited ? "Set by you" : m.evidence ? `From your words: “${m.evidence}”` : "From a conversation"} ·{" "}
          {m.is_active
            ? `since ${formatDate(m.valid_from)}`
            : `${formatDate(m.valid_from)} to ${m.valid_until ? formatDate(m.valid_until) : "?"} (replaced)`}
          {isList &&
          m.key in { work_modes: 1, employment_types: 1, preferred_locations: 1, target_roles: 1 } &&
          m.is_active
            ? " · used in your matches"
            : ""}
        </p>
      </div>
      {m.is_active && !editing && (
        <div className="flex gap-1 sm:justify-end">
          <Button size="sm" variant="ghost" onClick={() => setEditing(true)} aria-label={`Edit ${label}`}>
            <Pencil aria-hidden />
          </Button>
          <Button
            size="sm"
            variant="ghost"
            className="text-muted-foreground hover:text-rust"
            aria-label={`Forget ${label}`}
            disabled={forget.isPending}
            onClick={() => forget.mutate(m.id, { onSuccess: () => toast(`Forgot “${label}”`) })}
          >
            <Trash2 aria-hidden />
          </Button>
        </div>
      )}
    </li>
  );
}

export function MemoryView() {
  const [history, setHistory] = React.useState(false);
  const [confirmAll, setConfirmAll] = React.useState(false);
  const mem = useMemory(history);
  const consent = useUpdateProfile();
  const forgetAll = useForgetAll();
  const data = mem.data;
  const groups = React.useMemo(() => {
    const g: Record<string, Memory[]> = {};
    for (const m of data?.items ?? []) (g[m.category] ??= []).push(m);
    return g;
  }, [data]);

  return (
    <>
      <PageHeader
        title="Memory"
        description="Career facts you've told the assistant, kept only if you allow it. Every fact shows the words it came from, and you can change or delete any of them."
      />
      <div className="max-w-4xl px-6 py-8 lg:px-10">
        {mem.isPending ? (
          <Skeleton className="h-40" />
        ) : mem.isError ? (
          <p role="alert" className="text-destructive">
            Couldn&apos;t load your memory: {mem.error.message}
          </p>
        ) : (
          <>
            <section className="mb-8 rounded-lg border p-5">
              <div className="flex items-start gap-3">
                <Checkbox
                  id="memory-consent"
                  checked={data!.consent}
                  disabled={consent.isPending}
                  onCheckedChange={(c) =>
                    consent.mutate(
                      { memory_consent: c === true },
                      {
                        onSuccess: () => {
                          mem.refetch();
                          toast(c === true ? "Memory is on" : "Memory is off");
                        },
                      },
                    )
                  }
                />
                <div>
                  <Label htmlFor="memory-consent" className="font-medium">
                    Let CareerPilot remember career preferences from my messages
                  </Label>
                  <p className="mt-1 text-sm text-muted-foreground">
                    When on, the assistant saves stated preferences (roles, locations, work modes, goals) and uses them
                    in answers and job matches. It never stores whole conversations. When off, nothing new is saved and
                    existing memories aren&apos;t used.
                  </p>
                </div>
              </div>
            </section>

            <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <Checkbox id="history" checked={history} onCheckedChange={(c) => setHistory(c === true)} />
                <Label htmlFor="history" className="text-sm">
                  Show earlier values
                </Label>
              </div>
              {data!.items.length > 0 &&
                (confirmAll ? (
                  <div className="flex items-center gap-2 text-sm">
                    <span>Forget everything?</span>
                    <Button
                      size="sm"
                      variant="destructive"
                      disabled={forgetAll.isPending}
                      onClick={() =>
                        forgetAll.mutate(undefined, {
                          onSuccess: () => {
                            setConfirmAll(false);
                            toast("Forgot everything");
                          },
                        })
                      }
                    >
                      Yes, forget all
                    </Button>
                    <Button size="sm" variant="ghost" onClick={() => setConfirmAll(false)}>
                      Keep
                    </Button>
                  </div>
                ) : (
                  <Button size="sm" variant="outline" onClick={() => setConfirmAll(true)}>
                    Forget everything
                  </Button>
                ))}
            </div>

            {data!.items.length === 0 ? (
              <div className="rounded-lg border border-dashed p-6 text-sm">
                <p className="font-medium">Nothing remembered yet.</p>
                <p className="mt-1 text-muted-foreground">
                  {data!.consent
                    ? "Tell the assistant your preferences, like “I prefer remote backend roles or jobs in Bangalore”, and they'll appear here."
                    : "Turn memory on above if you'd like the assistant to keep your stated preferences."}
                </p>
              </div>
            ) : (
              Object.entries(groups).map(([cat, items]) => (
                <section key={cat} className="mb-6">
                  <h2 className="mb-1 font-sans text-base font-semibold">{CATEGORY[cat] ?? cat}</h2>
                  <ul>
                    {items.map((m) => (
                      <MemoryRow key={m.id} m={m} />
                    ))}
                  </ul>
                </section>
              ))
            )}
          </>
        )}
      </div>
    </>
  );
}
