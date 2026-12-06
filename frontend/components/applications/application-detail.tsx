"use client";

import * as React from "react";
import Link from "next/link";
import { Dialog } from "radix-ui";
import { ExternalLink, Trash2, X } from "lucide-react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/common/confirm-dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { useDeleteApplication, useUpdateApplication } from "@/hooks/use-applications";
import { ApiError } from "@/lib/api/client";
import { formatDate } from "@/lib/format";
import type { Application, AppStatus } from "@/types/applications";

export const STATUSES: { value: AppStatus; label: string }[] = [
  { value: "saved", label: "Saved" },
  { value: "interested", label: "Interested" },
  { value: "applied", label: "Applied" },
  { value: "assessment", label: "Assessment" },
  { value: "interview", label: "Interview" },
  { value: "offer", label: "Offer" },
  { value: "rejected", label: "Rejected" },
  { value: "withdrawn", label: "Withdrawn" },
];
export const STATUS_LABEL = Object.fromEntries(STATUSES.map((s) => [s.value, s.label])) as Record<AppStatus, string>;

/** ISO timestamp → value for <input type="date">, in local time. */
function toDate(iso: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}
/** <input type="date"> value → ISO at local noon (so the day doesn't shift across time zones). */
function fromDate(v: string): string | null {
  return v ? new Date(`${v}T12:00:00`).toISOString() : null;
}

function Form({ app, onClose }: { app: Application; onClose: () => void }) {
  const update = useUpdateApplication();
  const del = useDeleteApplication();
  const [f, setF] = React.useState({
    company: app.company,
    role: app.role,
    job_url: app.job_url ?? "",
    status: app.status,
    note: "",
    applied_at: toDate(app.applied_at),
    interview_at: toDate(app.interview_at),
    followup_at: toDate(app.followup_at),
    recruiter_name: app.recruiter_name ?? "",
    recruiter_email: app.recruiter_email ?? "",
    notes: app.notes ?? "",
    outcome: app.outcome ?? "",
  });
  const [errors, setErrors] = React.useState<Record<string, string>>({});
  const set =
    (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) =>
      setF({ ...f, [k]: e.target.value });
  const id = (k: string) => `app-${k}`;

  return (
    <form
      className="grid gap-4"
      onSubmit={(e) => {
        e.preventDefault();
        setErrors({});
        update.mutate(
          {
            id: app.id,
            company: f.company,
            role: f.role,
            job_url: f.job_url || null,
            status: f.status,
            ...(f.note.trim() ? { note: f.note.trim() } : {}),
            applied_at: fromDate(f.applied_at),
            interview_at: fromDate(f.interview_at),
            followup_at: fromDate(f.followup_at),
            recruiter_name: f.recruiter_name || null,
            recruiter_email: f.recruiter_email || null,
            notes: f.notes || null,
            outcome: f.outcome || null,
          },
          {
            onSuccess: () => {
              toast.success("Application saved");
              onClose();
            },
            onError: (err) => {
              if (err instanceof ApiError && err.status === 422) setErrors(err.fieldErrors());
              else toast.error(err instanceof Error ? err.message : "Couldn't save.");
            },
          },
        );
      }}
    >
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="space-y-1.5">
          <Label htmlFor={id("role")}>Role</Label>
          <Input id={id("role")} value={f.role} onChange={set("role")} required />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor={id("company")}>Company</Label>
          <Input id={id("company")} value={f.company} onChange={set("company")} required />
        </div>
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="space-y-1.5">
          <Label htmlFor={id("status")}>Status</Label>
          <select
            id={id("status")}
            className="h-9 w-full rounded-md border bg-background px-2 text-sm"
            value={f.status}
            onChange={set("status")}
          >
            {STATUSES.map((s) => (
              <option key={s.value} value={s.value}>
                {s.label}
              </option>
            ))}
          </select>
        </div>
        <div className="space-y-1.5">
          <Label htmlFor={id("note")}>Note for this change (optional)</Label>
          <Input id={id("note")} value={f.note} onChange={set("note")} placeholder="e.g. Online test on HackerRank" />
        </div>
      </div>
      <div className="grid gap-3 sm:grid-cols-3">
        <div className="space-y-1.5">
          <Label htmlFor={id("applied")}>Applied on</Label>
          <Input id={id("applied")} type="date" value={f.applied_at} onChange={set("applied_at")} />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor={id("interview")}>Interview on</Label>
          <Input id={id("interview")} type="date" value={f.interview_at} onChange={set("interview_at")} />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor={id("followup")}>Follow up on</Label>
          <Input id={id("followup")} type="date" value={f.followup_at} onChange={set("followup_at")} />
        </div>
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="space-y-1.5">
          <Label htmlFor={id("rname")}>Recruiter</Label>
          <Input id={id("rname")} value={f.recruiter_name} onChange={set("recruiter_name")} />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor={id("remail")}>Recruiter email</Label>
          <Input
            id={id("remail")}
            type="email"
            value={f.recruiter_email}
            onChange={set("recruiter_email")}
            aria-invalid={!!errors.recruiter_email}
          />
          {errors.recruiter_email && <p className="text-xs text-destructive">Enter a valid email address.</p>}
        </div>
      </div>
      <div className="space-y-1.5">
        <Label htmlFor={id("url")}>Posting link</Label>
        <Input id={id("url")} type="url" value={f.job_url} onChange={set("job_url")} placeholder="https://" />
      </div>
      <div className="space-y-1.5">
        <Label htmlFor={id("notes")}>Notes</Label>
        <Textarea id={id("notes")} rows={4} value={f.notes} onChange={set("notes")} />
      </div>
      {["offer", "rejected", "withdrawn"].includes(f.status) && (
        <div className="space-y-1.5">
          <Label htmlFor={id("outcome")}>Outcome</Label>
          <Textarea id={id("outcome")} rows={2} value={f.outcome} onChange={set("outcome")} />
        </div>
      )}

      <section aria-labelledby="hist-h">
        <h3 id="hist-h" className="font-sans text-sm font-semibold">
          History
        </h3>
        <ol className="mt-2 space-y-1 border-l pl-4 text-sm">
          {app.status_history.map((h, i) => (
            <li key={i}>
              <span className="font-medium">{STATUS_LABEL[h.status] ?? h.status}</span>{" "}
              <span className="text-muted-foreground">
                · {formatDate(h.at)} · {h.by === "matches" ? "from your matches" : "by you"}
              </span>
              {h.note && <span className="block text-muted-foreground">{h.note}</span>}
            </li>
          ))}
        </ol>
      </section>

      <div className="flex flex-wrap items-center justify-between gap-2 border-t pt-4">
        <div className="flex gap-2">
          <Button type="submit" disabled={update.isPending}>
            Save changes
          </Button>
          <Button type="button" variant="ghost" onClick={onClose}>
            Cancel
          </Button>
        </div>
        <ConfirmDialog
          trigger={
            <Button type="button" variant="ghost" className="text-muted-foreground hover:text-rust">
              <Trash2 aria-hidden />
              Remove
            </Button>
          }
          title="Remove from your tracker?"
          description={`${app.role} at ${app.company} and its history will be removed. If it came from your matches, it's no longer marked as saved or applied there.`}
          confirmLabel="Remove"
          destructive
          onConfirm={() =>
            del.mutate(app.id, {
              onSuccess: () => {
                toast("Removed from your tracker");
                onClose();
              },
            })
          }
        />
      </div>
    </form>
  );
}

export function ApplicationDetail({ app, onClose }: { app: Application | null; onClose: () => void }) {
  return (
    <Dialog.Root open={!!app} onOpenChange={(o) => !o && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/40" />
        <Dialog.Content className="fixed inset-y-0 right-0 z-50 w-full max-w-xl overflow-y-auto border-l bg-background p-6 shadow-xl focus:outline-none">
          {app && (
            <>
              <div className="mb-5 flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <Dialog.Title className="font-display text-2xl font-semibold">{app.role}</Dialog.Title>
                  <Dialog.Description className="text-sm text-muted-foreground">
                    {app.company}
                    {app.job?.location ? ` · ${app.job.location}` : ""}
                    {app.job && !app.job.is_active ? " · posting closed" : ""}
                  </Dialog.Description>
                  <div className="mt-1 flex flex-wrap gap-3 text-sm">
                    <Link
                      href={`/documents?kind=cover_letter&application=${app.id}`}
                      className="text-primary hover:underline"
                    >
                      Draft a cover letter
                    </Link>
                    <Link
                      href={`/documents?kind=followup&application=${app.id}`}
                      className="text-primary hover:underline"
                    >
                      Draft a follow-up
                    </Link>
                    {app.job_id && (
                      <Link href={`/jobs/${app.job_id}`} className="text-primary hover:underline">
                        Posting details
                      </Link>
                    )}
                    {app.job_url && (
                      <a
                        href={app.job_url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 text-primary hover:underline"
                      >
                        Original posting
                        <ExternalLink className="size-3" aria-hidden />
                      </a>
                    )}
                  </div>
                </div>
                <Dialog.Close asChild>
                  <Button variant="ghost" size="icon" aria-label="Close">
                    <X aria-hidden />
                  </Button>
                </Dialog.Close>
              </div>
              <Form key={app.id + app.updated_at} app={app} onClose={onClose} />
            </>
          )}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
