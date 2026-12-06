"use client";

import { ChevronDown } from "lucide-react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { useSetSkillStatus } from "@/hooks/use-career";
import type { SelfStatus, SkillStatus } from "@/types/career";

const SHORT: Record<SkillStatus, string> = {
  strong: "Strong",
  intermediate: "Intermediate",
  needs_improvement: "Needs improvement",
  not_assessed: "On your profile",
  missing: "Don't have yet",
  not_mentioned: "Not on your resume",
};

export function StatusBadge({ status }: { status: SkillStatus }) {
  const variant =
    status === "missing"
      ? "missing"
      : status === "strong" || status === "intermediate" || status === "not_assessed"
        ? "matched"
        : status === "needs_improvement"
          ? "signal"
          : "outline";
  return (
    <Badge variant={variant} className={status === "not_mentioned" ? "border-dashed text-muted-foreground" : ""}>
      {SHORT[status]}
    </Badge>
  );
}

const OPTIONS: { value: SelfStatus; label: string }[] = [
  { value: "have", label: "I have this" },
  { value: "strong", label: "I'm strong at this" },
  { value: "intermediate", label: "I'm intermediate" },
  { value: "needs_improvement", label: "I need to improve this" },
  { value: "lack", label: "I don't have this yet" },
];

const DONE: Record<SelfStatus, string> = {
  have: "added to your profile",
  strong: "marked strong",
  intermediate: "marked intermediate",
  needs_improvement: "marked as needing improvement",
  lack: "marked as one you don't have yet",
  clear: "answer cleared",
};

/** Lets the user say what the resume doesn't: whether they have a skill, and how well. */
export function SkillStatusMenu({ skill, display, status }: { skill: string; display: string; status: SkillStatus }) {
  const set = useSetSkillStatus();
  const choose = (s: SelfStatus) =>
    set.mutate(
      { skill, status: s },
      {
        onSuccess: () => toast.success(`${display}: ${DONE[s]}`),
        onError: (e) => toast.error(e instanceof Error ? e.message : "Couldn't save that."),
      },
    );
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button size="sm" variant="outline" disabled={set.isPending} aria-label={`Update ${display}`}>
          Update
          <ChevronDown aria-hidden />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        <DropdownMenuLabel>{display}</DropdownMenuLabel>
        {OPTIONS.map((o) => (
          <DropdownMenuItem key={o.value} onSelect={() => choose(o.value)}>
            {o.label}
          </DropdownMenuItem>
        ))}
        {status !== "not_mentioned" && (
          <>
            <DropdownMenuSeparator />
            <DropdownMenuItem onSelect={() => choose("clear")}>Clear my answer</DropdownMenuItem>
          </>
        )}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
