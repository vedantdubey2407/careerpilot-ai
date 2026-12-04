"use client";

import * as React from "react";
import { FileUp, Loader2 } from "lucide-react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { useUploadResume } from "@/hooks/use-resume";
import { ApiError } from "@/lib/api/client";
import { cn } from "@/lib/utils";
import type { Resume } from "@/types/resume";

const ACCEPT = ".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document";
const MAX_MB = 5;

export function UploadDropzone({
  onUploaded,
  compact = false,
}: {
  onUploaded?: (r: Resume) => void;
  compact?: boolean;
}) {
  const upload = useUploadResume();
  const inputRef = React.useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);

  const send = async (file: File) => {
    setError(null);
    const ext = file.name.toLowerCase().split(".").pop();
    if (!["pdf", "docx"].includes(ext ?? "")) return setError("Upload a PDF or Word (.docx) file.");
    if (file.size > MAX_MB * 1024 * 1024) return setError(`Files must be ${MAX_MB} MB or smaller.`);
    try {
      const res = await upload.mutateAsync(file);
      if (res.resume.status === "failed") {
        setError(res.resume.error ?? "We couldn't read this resume.");
      } else {
        toast.success(res.processing === "queued" ? "Resume uploaded. Reading it now" : "Resume read");
      }
      onUploaded?.(res.resume);
    } catch (err) {
      setError(err instanceof ApiError || err instanceof Error ? err.message : "Upload failed.");
    } finally {
      if (inputRef.current) inputRef.current.value = "";
    }
  };

  const busy = upload.isPending;

  if (compact) {
    return (
      <>
        <input
          ref={inputRef}
          type="file"
          accept={ACCEPT}
          className="sr-only"
          aria-label="Upload a resume"
          onChange={(e) => e.target.files?.[0] && send(e.target.files[0])}
        />
        <Button onClick={() => inputRef.current?.click()} disabled={busy}>
          {busy ? <Loader2 className="animate-spin" aria-hidden /> : <FileUp aria-hidden />}
          {busy ? "Reading resume" : "Upload resume"}
        </Button>
        {error && (
          <p role="alert" className="text-sm text-destructive">
            {error}
          </p>
        )}
      </>
    );
  }

  return (
    <div className="grid gap-3">
      <label
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          const f = e.dataTransfer.files?.[0];
          if (f) send(f);
        }}
        className={cn(
          "flex cursor-pointer flex-col items-center gap-3 rounded-lg border-2 border-dashed bg-card px-6 py-14 text-center transition-colors focus-within:ring-[3px] focus-within:ring-ring/40",
          dragging ? "border-primary bg-primary/5" : "border-input hover:border-primary/60",
          busy && "pointer-events-none opacity-70",
        )}
      >
        <input
          ref={inputRef}
          type="file"
          accept={ACCEPT}
          className="sr-only"
          aria-label="Upload a resume"
          onChange={(e) => e.target.files?.[0] && send(e.target.files[0])}
        />
        {busy ? (
          <Loader2 className="size-8 animate-spin text-primary" aria-hidden />
        ) : (
          <FileUp className="size-8 text-muted-foreground" aria-hidden />
        )}
        <span className="font-display text-2xl font-semibold">
          {busy ? "Reading your resume" : "Drop your resume here, or browse"}
        </span>
        <span className="text-sm text-muted-foreground">
          PDF or Word (.docx), up to {MAX_MB} MB. Text-based PDFs work best.
        </span>
      </label>
      {error && (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      )}
    </div>
  );
}
