"use client";

import * as React from "react";
import { Download, FileText, Loader2, MoreHorizontal, RefreshCw, Star, Trash2 } from "lucide-react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/common/confirm-dialog";
import { PageHeader } from "@/components/layout/app-shell";
import { DetailsPanel } from "@/components/resume/details-panel";
import { ReviewPanel } from "@/components/resume/review-panel";
import { UploadDropzone } from "@/components/resume/upload-dropzone";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useResumeAction, useResumes, useVersion } from "@/hooks/use-resume";
import { downloadFile } from "@/lib/api/client";
import { cn } from "@/lib/utils";
import type { Resume } from "@/types/resume";

function statusLabel(r: Resume) {
  switch (r.status) {
    case "parsed":
      return null;
    case "failed":
      return <Badge variant="missing">Couldn&apos;t read</Badge>;
    default:
      return (
        <Badge variant="secondary">
          <Loader2 className="animate-spin" aria-hidden /> Reading
        </Badge>
      );
  }
}

function fmtDate(iso: string) {
  return new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

function ResumeList({
  resumes,
  selected,
  versionId,
  onSelect,
}: {
  resumes: Resume[];
  selected?: string;
  versionId?: string;
  onSelect: (resumeId: string, versionId?: string) => void;
}) {
  return (
    <nav aria-label="Your resumes" className="space-y-4">
      {resumes.map((r) => {
        const active = r.id === selected;
        return (
          <div key={r.id} className={cn("rounded-lg border bg-card", active && "border-primary/50")}>
            <button
              className="flex w-full items-start gap-3 p-3 text-left"
              onClick={() => onSelect(r.id, r.versions.at(-1)?.id)}
              aria-current={active ? "true" : undefined}
            >
              <FileText className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
              <span className="min-w-0 flex-1">
                <span className="block truncate text-sm font-medium">{r.original_filename}</span>
                <span className="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
                  {fmtDate(r.created_at)}
                  {r.is_primary && (
                    <Badge variant="outline" className="text-[11px]">
                      <Star className="fill-signal text-signal" aria-hidden /> Main
                    </Badge>
                  )}
                  {statusLabel(r)}
                </span>
              </span>
            </button>
            {active && r.versions.length > 0 && (
              <ul className="border-t px-1.5 py-1.5" aria-label="Versions">
                {r.versions
                  .slice()
                  .reverse()
                  .map((v) => (
                    <li key={v.id}>
                      <button
                        onClick={() => onSelect(r.id, v.id)}
                        aria-current={v.id === versionId ? "true" : undefined}
                        className={cn(
                          "flex w-full items-center justify-between gap-2 rounded-md px-2 py-1.5 text-left text-sm",
                          v.id === versionId ? "bg-accent" : "hover:bg-muted",
                        )}
                      >
                        <span className="min-w-0 truncate">{v.label ?? `Version ${v.version_number}`}</span>
                        {v.overall_score !== null && (
                          <span className="tabular font-display text-base font-semibold">{v.overall_score}</span>
                        )}
                      </button>
                    </li>
                  ))}
              </ul>
            )}
          </div>
        );
      })}
    </nav>
  );
}

function ResumeActions({ resume, versionId }: { resume: Resume; versionId?: string }) {
  const action = useResumeAction();
  const [exporting, setExporting] = React.useState<string | null>(null);
  const run = async (a: "primary" | "reprocess" | "delete", ok: string) => {
    try {
      await action.mutateAsync({ id: resume.id, action: a });
      toast.success(ok);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "That didn't work.");
    }
  };
  const exportAs = async (fmt: "pdf" | "docx") => {
    if (!versionId) return;
    setExporting(fmt);
    try {
      await downloadFile(`/resume/${resume.id}/versions/${versionId}/export?format=${fmt}`, `resume.${fmt}`);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Export failed.");
    } finally {
      setExporting(null);
    }
  };
  return (
    <div className="flex flex-wrap gap-2">
      <Button variant="outline" size="sm" disabled={!versionId || !!exporting} onClick={() => exportAs("pdf")}>
        {exporting === "pdf" ? <Loader2 className="animate-spin" aria-hidden /> : <Download aria-hidden />} PDF
      </Button>
      <Button variant="outline" size="sm" disabled={!versionId || !!exporting} onClick={() => exportAs("docx")}>
        {exporting === "docx" ? <Loader2 className="animate-spin" aria-hidden /> : <Download aria-hidden />} Word
      </Button>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button variant="ghost" size="icon" aria-label="More resume actions">
            <MoreHorizontal />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end">
          {!resume.is_primary && (
            <DropdownMenuItem onSelect={() => run("primary", "Set as your main resume")}>
              <Star /> Make main resume
            </DropdownMenuItem>
          )}
          <DropdownMenuItem onSelect={() => run("reprocess", "Resume read again")}>
            <RefreshCw /> Read again
          </DropdownMenuItem>
          <DropdownMenuSeparator />
          <ConfirmDialog
            trigger={
              <DropdownMenuItem
                onSelect={(e) => e.preventDefault()}
                className="text-destructive focus:text-destructive"
              >
                <Trash2 className="!text-destructive" /> Delete resume
              </DropdownMenuItem>
            }
            title="Delete this resume?"
            description={`${resume.original_filename} and all its versions will be permanently deleted. Skills taken from it are removed from your profile.`}
            confirmLabel="Delete resume"
            destructive
            onConfirm={() => run("delete", "Resume deleted")}
          />
        </DropdownMenuContent>
      </DropdownMenu>
    </div>
  );
}

export default function ResumePage() {
  const resumes = useResumes();
  const [sel, setSel] = React.useState<{ resume?: string; version?: string }>({});
  const [tab, setTab] = React.useState("review");

  const list = resumes.data ?? [];
  const current = list.find((r) => r.id === sel.resume) ?? list.find((r) => r.is_primary) ?? list[0];
  const versionId =
    current && (current.versions.some((v) => v.id === sel.version) ? sel.version : current.versions.at(-1)?.id);
  const version = useVersion(current?.status === "parsed" ? current.id : undefined, versionId);

  return (
    <>
      <PageHeader
        title="Resume"
        description="See what CareerPilot read from your resume, how it scores, and what to improve."
        actions={list.length > 0 ? <UploadDropzone compact onUploaded={(r) => setSel({ resume: r.id })} /> : undefined}
      />
      <div className="px-6 py-8 lg:px-10">
        {resumes.isPending ? (
          <div className="grid gap-6 lg:grid-cols-[18rem_1fr]">
            <Skeleton className="h-40" />
            <Skeleton className="h-96" />
          </div>
        ) : resumes.isError ? (
          <p role="alert" className="text-destructive">
            Your resumes didn&apos;t load: {resumes.error.message}
          </p>
        ) : list.length === 0 ? (
          <div className="mx-auto max-w-2xl space-y-6">
            <UploadDropzone onUploaded={(r) => setSel({ resume: r.id })} />
            <div className="grid gap-6 text-sm text-muted-foreground sm:grid-cols-3">
              <p>
                <span className="block font-medium text-foreground">What gets read</span>
                Contact details, education, experience, projects, skills and certifications.
              </p>
              <p>
                <span className="block font-medium text-foreground">What you get</span>A scored review with the
                reasoning behind each part, and bullets worth strengthening.
              </p>
              <p>
                <span className="block font-medium text-foreground">Privacy</span>
                Your file is stored privately for your account. You can delete it any time.
              </p>
            </div>
          </div>
        ) : (
          <div className="grid gap-8 lg:grid-cols-[18rem_minmax(0,1fr)]">
            <ResumeList
              resumes={list}
              selected={current?.id}
              versionId={versionId}
              onSelect={(resume, version) => setSel({ resume, version })}
            />
            <div className="min-w-0">
              {current?.status === "failed" ? (
                <div className="max-w-xl space-y-3 rounded-lg border border-rust/30 bg-rust/5 p-5">
                  <p className="font-medium">We couldn&apos;t read {current.original_filename}.</p>
                  <p className="text-sm text-muted-foreground">{current.error}</p>
                  <ResumeActions resume={current} />
                </div>
              ) : current && current.status !== "parsed" ? (
                <div className="flex items-center gap-3 text-muted-foreground" role="status">
                  <Loader2 className="size-5 animate-spin" aria-hidden /> Reading {current.original_filename}. This
                  usually takes a few seconds.
                </div>
              ) : version.isPending ? (
                <Skeleton className="h-96" />
              ) : version.isError ? (
                <p role="alert" className="text-destructive">
                  {version.error.message}
                </p>
              ) : version.data && current ? (
                <>
                  <div className="mb-2 flex flex-wrap items-center justify-between gap-3">
                    <div>
                      <h2 className="text-3xl font-semibold">{version.data.label ?? "Resume"}</h2>
                      {version.data.is_optimized && (
                        <p className="text-sm text-muted-foreground">
                          A generated version. Review it before sending it anywhere.
                        </p>
                      )}
                    </div>
                    <ResumeActions resume={current} versionId={versionId} />
                  </div>
                  <Tabs value={tab} onValueChange={setTab}>
                    <TabsList>
                      <TabsTrigger value="review">Review</TabsTrigger>
                      <TabsTrigger value="details">Extracted details</TabsTrigger>
                    </TabsList>
                    <TabsContent value="review">
                      <ReviewPanel
                        version={version.data}
                        resumeId={current.id}
                        onVersionCreated={(v) => setSel({ resume: current.id, version: v.id })}
                      />
                    </TabsContent>
                    <TabsContent value="details">
                      <DetailsPanel
                        parsed={version.data.parsed}
                        isPrimary={current.is_primary && !version.data.is_optimized}
                        generated={version.data.is_optimized}
                      />
                    </TabsContent>
                  </Tabs>
                </>
              ) : null}
            </div>
          </div>
        )}
      </div>
    </>
  );
}
