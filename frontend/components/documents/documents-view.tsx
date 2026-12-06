"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { AlertTriangle, Download, Loader2, Trash2 } from "lucide-react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/common/confirm-dialog";
import { PageHeader } from "@/components/layout/app-shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { useApplications } from "@/hooks/use-applications";
import {
  useDeleteDocument,
  useDocKinds,
  useDocuments,
  useGenerateDocument,
  useUpdateDocument,
} from "@/hooks/use-documents";
import { useCandidate } from "@/hooks/use-resume";
import { ApiError, downloadFile } from "@/lib/api/client";
import { formatDate } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { CareerDocument, DocKind, GenerateInput } from "@/types/documents";

const SELECT = "h-9 w-full rounded-md border bg-background px-2 text-sm";

function GenerateForm({ onDone }: { onDone: (d: CareerDocument) => void }) {
  const params = useSearchParams();
  const kinds = useDocKinds();
  const apps = useApplications();
  const cand = useCandidate();
  const gen = useGenerateDocument();
  const [kind, setKind] = React.useState<DocKind>((params.get("kind") as DocKind) || "cover_letter");
  const [appId, setAppId] = React.useState(params.get("application") ?? "");
  const [role, setRole] = React.useState("");
  const [project, setProject] = React.useState("");
  const [tone, setTone] = React.useState<GenerateInput["tone"]>("professional");
  const [notes, setNotes] = React.useState("");
  const [problem, setProblem] = React.useState<{ code: string; message: string } | null>(null);
  const info = kinds.data?.find((k) => k.kind === kind);
  const projects = (cand.data?.projects ?? []).map((p) => p.name).filter(Boolean) as string[];
  const tracked = apps.data?.items ?? [];

  return (
    <form
      className="grid gap-4"
      onSubmit={(e) => {
        e.preventDefault();
        setProblem(null);
        gen.mutate(
          {
            kind,
            tone,
            ...(appId && info?.needs !== "project" ? { application_id: appId } : {}),
            ...(info?.needs === null && role.trim() ? { target_role: role.trim() } : {}),
            ...(info?.needs === "project" ? { project } : {}),
            ...(notes.trim() ? { notes: notes.trim() } : {}),
          },
          {
            onSuccess: (d) => {
              toast.success(d.needs_review ? "Draft ready: check the flagged parts" : "Draft ready");
              onDone(d);
            },
            onError: (err) => {
              if (err instanceof ApiError) setProblem({ code: err.code, message: err.message });
              else toast.error("Couldn't write the draft.");
            },
          },
        );
      }}
    >
      <div className="space-y-1.5">
        <Label htmlFor="doc-kind">Document type</Label>
        <select id="doc-kind" className={SELECT} value={kind} onChange={(e) => setKind(e.target.value as DocKind)}>
          {kinds.data?.map((k) => (
            <option key={k.kind} value={k.kind}>
              {k.label}
            </option>
          ))}
        </select>
        {info && (
          <p className="text-xs text-muted-foreground">
            About {info.words[0]}–{info.words[1]} words.
          </p>
        )}
      </div>

      {info?.needs === "project" ? (
        <div className="space-y-1.5">
          <Label htmlFor="doc-project">Project from your resume</Label>
          <select
            id="doc-project"
            className={SELECT}
            value={project}
            onChange={(e) => setProject(e.target.value)}
            required
          >
            <option value="">Choose a project</option>
            {projects.map((p) => (
              <option key={p} value={p}>
                {p}
              </option>
            ))}
          </select>
        </div>
      ) : (
        <div className="space-y-1.5">
          <Label htmlFor="doc-app">For {info?.needs === null ? "(optional)" : ""}</Label>
          <select id="doc-app" className={SELECT} value={appId} onChange={(e) => setAppId(e.target.value)}>
            <option value="">{info?.needs === null ? "No specific job" : "Choose a tracked job"}</option>
            {tracked.map((a) => (
              <option key={a.id} value={a.id}>
                {a.role} · {a.company}
              </option>
            ))}
          </select>
          {tracked.length === 0 && info?.needs && (
            <p className="text-xs text-muted-foreground">
              Jobs come from your{" "}
              <Link href="/applications" className="text-primary hover:underline">
                application tracker
              </Link>
              . Save a match or add one there first.
            </p>
          )}
        </div>
      )}

      {info?.needs === null && !appId && (
        <div className="space-y-1.5">
          <Label htmlFor="doc-role">Target role (optional)</Label>
          <Input
            id="doc-role"
            value={role}
            onChange={(e) => setRole(e.target.value)}
            placeholder="e.g. Backend developer"
          />
        </div>
      )}

      <div className="space-y-1.5">
        <Label htmlFor="doc-tone">Tone</Label>
        <select
          id="doc-tone"
          className={SELECT}
          value={tone}
          onChange={(e) => setTone(e.target.value as GenerateInput["tone"])}
        >
          <option value="professional">Professional</option>
          <option value="warm">Warm</option>
          <option value="concise">Concise</option>
        </select>
      </div>
      <div className="space-y-1.5">
        <Label htmlFor="doc-notes">Anything to include (optional)</Label>
        <Textarea
          id="doc-notes"
          rows={3}
          value={notes}
          onChange={(e) => setNotes(e.target.value)}
          placeholder="Facts about you that aren't on your resume, or what to emphasise. Only what you write here is added."
        />
      </div>
      {problem && (
        <div role="alert" className="rounded-lg border border-signal/60 bg-signal/10 p-3 text-sm">
          <p>{problem.message}</p>
          {problem.code === "no_profile" && (
            <Button asChild size="sm" className="mt-2">
              <Link href="/resume">Upload a resume</Link>
            </Button>
          )}
        </div>
      )}
      <Button type="submit" disabled={gen.isPending || (info?.needs === "application" && !appId)}>
        {gen.isPending && <Loader2 className="animate-spin" aria-hidden />}
        {gen.isPending ? "Writing and checking…" : "Write draft"}
      </Button>
      <p className="text-xs text-muted-foreground">
        Drafts use only your resume, the job and your notes, and are checked for numbers, skills and names that
        aren&apos;t in them. Need a resume tailored to a role?{" "}
        <Link href="/resume" className="text-primary hover:underline">
          Tailor it on the Resume page
        </Link>
        .
      </p>
    </form>
  );
}

function Editor({ d, onDeleted }: { d: CareerDocument; onDeleted: () => void }) {
  const update = useUpdateDocument();
  const del = useDeleteDocument();
  const [title, setTitle] = React.useState(d.title);
  const [content, setContent] = React.useState(d.content);
  const dirty = title !== d.title || content !== d.content;
  const errors = d.checks.errors ?? [];
  const warnings = d.checks.warnings ?? [];

  return (
    <article aria-label="Document" className="space-y-4">
      <div className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
        <Badge variant="secondary">{d.kind_label}</Badge>
        {d.target.role && (
          <span>
            {d.target.role}
            {d.target.company ? ` · ${d.target.company}` : ""}
          </span>
        )}
        <span>· {formatDate(d.created_at)}</span>
        {d.user_edited && <span>· edited by you</span>}
      </div>

      {d.needs_review && (
        <div role="alert" className="rounded-lg border border-rust/40 bg-rust/8 p-4 text-sm">
          <p className="flex items-center gap-2 font-medium">
            <AlertTriangle className="size-4 text-rust" aria-hidden />
            Check this draft before using it
          </p>
          <ul className="mt-1 list-disc pl-5">
            {errors.map((e) => (
              <li key={e}>{e}</li>
            ))}
          </ul>
          <p className="mt-1 text-muted-foreground">Edit the text to fix these; the warning goes away once you save.</p>
        </div>
      )}
      {!d.needs_review && warnings.length > 0 && !d.user_edited && (
        <div className="rounded-lg border border-signal/60 bg-signal/10 p-3 text-sm">
          {warnings.map((w) => (
            <p key={w}>{w}</p>
          ))}
        </div>
      )}

      <div className="space-y-1.5">
        <Label htmlFor="doc-title">Title</Label>
        <Input id="doc-title" value={title} onChange={(e) => setTitle(e.target.value)} />
      </div>
      <div className="space-y-1.5">
        <Label htmlFor="doc-content">Text</Label>
        <Textarea
          id="doc-content"
          rows={16}
          value={content}
          onChange={(e) => setContent(e.target.value)}
          className="font-serif text-base leading-relaxed"
        />
        <p className="tabular text-xs text-muted-foreground">
          {content.trim() ? content.trim().split(/\s+/).length : 0} words
        </p>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Button
          disabled={!dirty || update.isPending}
          onClick={() =>
            update.mutate(
              { id: d.id, title, content },
              {
                onSuccess: () => toast.success("Document saved"),
                onError: (e) => toast.error(e instanceof Error ? e.message : "Couldn't save."),
              },
            )
          }
        >
          Save changes
        </Button>
        <Button
          variant="outline"
          disabled={dirty}
          title={dirty ? "Save first" : undefined}
          onClick={() => downloadFile(`/documents/${d.id}/export?format=pdf`, `${d.title}.pdf`)}
        >
          <Download aria-hidden />
          PDF
        </Button>
        <Button
          variant="outline"
          disabled={dirty}
          title={dirty ? "Save first" : undefined}
          onClick={() => downloadFile(`/documents/${d.id}/export?format=docx`, `${d.title}.docx`)}
        >
          <Download aria-hidden />
          Word
        </Button>
        <Button
          variant="ghost"
          onClick={() => navigator.clipboard.writeText(content).then(() => toast("Copied to clipboard"))}
        >
          Copy text
        </Button>
        <ConfirmDialog
          trigger={
            <Button variant="ghost" className="ml-auto text-muted-foreground hover:text-rust">
              <Trash2 aria-hidden />
              Delete
            </Button>
          }
          title="Delete this document?"
          description={`“${d.title}” will be deleted.`}
          confirmLabel="Delete"
          destructive
          onConfirm={() => del.mutate(d.id, { onSuccess: onDeleted })}
        />
      </div>
    </article>
  );
}

export function DocumentsView() {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const list = useDocuments();
  const docs = list.data ?? [];
  const id = params.get("id");
  const current = docs.find((d) => d.id === id) ?? null;
  const open = (d: CareerDocument | null) => router.replace(d ? `${pathname}?id=${d.id}` : pathname, { scroll: false });

  return (
    <>
      <PageHeader
        title="Documents"
        description="Cover letters, recruiter messages, follow-ups and summaries written from your own resume, checked for anything it doesn't say, and yours to edit and export."
      />
      <div className="grid gap-10 px-6 py-8 lg:grid-cols-[20rem_minmax(0,1fr)] lg:px-10">
        <div className="space-y-8">
          <section aria-labelledby="new-h" className="rounded-lg border bg-card p-5">
            <h2 id="new-h" className="mb-4 font-sans text-base font-semibold">
              New draft
            </h2>
            <GenerateForm onDone={(d) => open(d)} />
          </section>
          <section aria-labelledby="list-h">
            <h2 id="list-h" className="font-sans text-base font-semibold">
              Your documents
            </h2>
            {list.isPending ? (
              <Skeleton className="mt-2 h-24" />
            ) : docs.length === 0 ? (
              <p className="mt-2 text-sm text-muted-foreground">Nothing yet.</p>
            ) : (
              <ul className="mt-2 divide-y border-y">
                {docs.map((d) => (
                  <li key={d.id}>
                    <button
                      type="button"
                      onClick={() => open(d)}
                      aria-current={d.id === current?.id ? "true" : undefined}
                      className={cn(
                        "block w-full px-2 py-2.5 text-left text-sm hover:bg-muted",
                        d.id === current?.id && "bg-accent",
                      )}
                    >
                      <span className="block truncate font-medium">{d.title}</span>
                      <span className="text-xs text-muted-foreground">
                        {d.kind_label} · {formatDate(d.updated_at)}
                        {d.needs_review && <span className="text-rust"> · needs review</span>}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
        <div className="min-w-0">
          {current ? (
            <Editor key={current.id + current.updated_at} d={current} onDeleted={() => open(null)} />
          ) : (
            <div className="rounded-lg border p-6 text-sm text-muted-foreground">
              Write a draft on the left, or open one from your list. Everything is written only from your resume, the
              job and what you add, then checked; nothing is sent anywhere.
            </div>
          )}
        </div>
      </div>
    </>
  );
}
