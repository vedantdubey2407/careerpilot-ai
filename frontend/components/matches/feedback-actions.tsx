"use client";

import { Bookmark, Check, Send, Star, ThumbsDown, X } from "lucide-react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { useJobFeedback } from "@/hooks/use-recommendations";
import { cn } from "@/lib/utils";
import type { FeedbackType } from "@/types/jobs";

const POSITIVE: { value: FeedbackType; label: string; done: string; icon: typeof Bookmark }[] = [
  { value: "saved", label: "Save", done: "Saved", icon: Bookmark },
  { value: "interested", label: "Interested", done: "Interested", icon: Star },
  { value: "applied", label: "Applied", done: "Applied", icon: Send },
];
const NEGATIVE: { value: FeedbackType; label: string; done: string; icon: typeof X }[] = [
  { value: "not_relevant", label: "Not relevant", done: "Marked not relevant", icon: ThumbsDown },
  { value: "dismissed", label: "Dismiss", done: "Dismissed", icon: X },
];

/** Feedback on a job. The latest choice counts; choosing the active one again clears it. */
export function FeedbackActions({
  jobId,
  current,
  className,
}: {
  jobId: string;
  current: FeedbackType | null | undefined;
  className?: string;
}) {
  const fb = useJobFeedback();
  const set = (value: FeedbackType, done: string) => {
    const clearing = current === value;
    fb.mutate(
      { jobId, feedback: clearing ? null : value },
      {
        onSuccess: () => {
          if (clearing) return toast(`Removed “${done}”`);
          const negative = value === "dismissed" || value === "not_relevant";
          toast.success(done, {
            description: negative ? "It won't be recommended again, and similar jobs rank lower." : undefined,
            action: { label: "Undo", onClick: () => fb.mutate({ jobId, feedback: current ?? null }) },
          });
        },
        onError: (e) => toast.error(e instanceof Error ? e.message : "Couldn't save that."),
      },
    );
  };
  return (
    <div className={cn("flex flex-wrap items-center gap-1.5", className)} role="group" aria-label="Your feedback">
      {POSITIVE.map(({ value, label, done, icon: Icon }) => {
        const on = current === value;
        return (
          <Button
            key={value}
            size="sm"
            variant={on ? "default" : "outline"}
            aria-pressed={on}
            disabled={fb.isPending}
            onClick={() => set(value, done)}
          >
            {on ? <Check aria-hidden /> : <Icon aria-hidden />}
            {on ? done : label}
          </Button>
        );
      })}
      <span className="mx-1 h-5 w-px bg-border" aria-hidden />
      {NEGATIVE.map(({ value, label, done, icon: Icon }) => {
        const on = current === value;
        return (
          <Button
            key={value}
            size="sm"
            variant="ghost"
            aria-pressed={on}
            disabled={fb.isPending}
            className={cn("text-muted-foreground", on && "bg-rust/10 text-rust")}
            onClick={() => set(value, done)}
          >
            <Icon aria-hidden />
            {on ? done : label}
          </Button>
        );
      })}
    </div>
  );
}
