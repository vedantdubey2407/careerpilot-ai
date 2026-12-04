"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { Check, Loader2 } from "lucide-react";
import { toast } from "sonner";

import { Logo } from "@/components/brand/logo";
import { ChipGroup } from "@/components/common/chip-group";
import { FormAlert } from "@/components/common/form-alert";
import { RequireAuth } from "@/components/common/route-guard";
import { TagInput } from "@/components/common/tag-input";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { useProfile, useUpdatePreferences, useUpdateProfile } from "@/hooks/use-profile";
import { EMPLOYMENT_TYPES, EXPERIENCE_LEVELS, LOCATION_SUGGESTIONS, ROLE_SUGGESTIONS, WORK_MODES } from "@/lib/options";
import { cn } from "@/lib/utils";
import type { EmploymentType, ExperienceLevel, WorkMode } from "@/types/api";

const STEPS = ["Your goal", "Where and how", "Memory"] as const;

interface Draft {
  career_goal: string;
  target_roles: string[];
  experience_level: ExperienceLevel[];
  preferred_locations: string[];
  work_modes: WorkMode[];
  employment_types: EmploymentType[];
  location: string;
  memory_consent: boolean;
}

function Stepper({ step }: { step: number }) {
  return (
    <ol className="flex gap-2" aria-label="Onboarding progress">
      {STEPS.map((label, i) => {
        const done = i < step;
        const current = i === step;
        return (
          <li key={label} className="flex-1" aria-current={current ? "step" : undefined}>
            <div className={cn("h-1 rounded-full", done || current ? "bg-signal" : "bg-border")} />
            <div
              className={cn(
                "mt-2 flex items-center gap-1.5 text-sm",
                current ? "text-foreground" : "text-muted-foreground",
              )}
            >
              <span className="tabular font-display text-base font-semibold">
                {done ? <Check className="size-4" /> : i + 1}
              </span>
              {label}
            </div>
          </li>
        );
      })}
    </ol>
  );
}

function OnboardingFlow() {
  const router = useRouter();
  const { data } = useProfile();
  const updateProfile = useUpdateProfile();
  const updatePrefs = useUpdatePreferences();
  const [step, setStep] = React.useState(0);
  const [error, setError] = React.useState<string | null>(null);
  const [stepError, setStepError] = React.useState<string | null>(null);

  const p = data?.profile;
  const [draft, setDraft] = React.useState<Draft>(() => ({
    career_goal: p?.career_goal ?? "",
    target_roles: p?.target_roles ?? [],
    experience_level: p && p.experience_level !== "unknown" ? [p.experience_level] : [],
    preferred_locations: p?.preferred_locations ?? [],
    work_modes: p?.work_modes ?? [],
    employment_types: p?.employment_types ?? [],
    location: p?.location ?? "",
    memory_consent: p?.memory_consent ?? false,
  }));
  const set = <K extends keyof Draft>(k: K, v: Draft[K]) => setDraft((d) => ({ ...d, [k]: v }));

  const validate = (): string | null => {
    if (step === 0) {
      if (!draft.target_roles.length) return "Add at least one role you're aiming for.";
      if (!draft.experience_level.length) return "Choose your experience level.";
    }
    if (step === 1) {
      if (!draft.work_modes.length) return "Choose at least one way of working.";
      if (!draft.employment_types.length) return "Choose at least one job type.";
    }
    return null;
  };

  const next = () => {
    const e = validate();
    setStepError(e);
    if (!e) setStep((s) => s + 1);
  };

  const finish = async () => {
    setError(null);
    try {
      await updatePrefs.mutateAsync({
        target_roles: draft.target_roles,
        preferred_locations: draft.preferred_locations,
        work_modes: draft.work_modes,
        employment_types: draft.employment_types,
        experience_level: draft.experience_level[0] ?? "unknown",
      });
      await updateProfile.mutateAsync({
        career_goal: draft.career_goal.trim() || null,
        location: draft.location.trim() || null,
        memory_consent: draft.memory_consent,
        onboarding_completed: true,
      });
      toast.success("Preferences saved");
      router.replace("/dashboard");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn't save your preferences.");
    }
  };

  const saving = updatePrefs.isPending || updateProfile.isPending;

  return (
    <div className="mx-auto flex min-h-dvh w-full max-w-2xl flex-col px-6 py-8">
      <Logo />
      <div className="mt-10 space-y-2">
        <h1 className="text-4xl font-semibold">Set your heading</h1>
        <p className="text-muted-foreground">
          CareerPilot uses these answers to filter and rank jobs. You can change any of them later in Settings.
        </p>
      </div>
      <div className="mt-8">
        <Stepper step={step} />
      </div>

      <form
        className="mt-10 grid flex-1 content-start gap-7"
        onSubmit={(e) => {
          e.preventDefault();
          if (step < STEPS.length - 1) next();
          else finish();
        }}
      >
        <FormAlert message={stepError ?? error} />

        {step === 0 && (
          <>
            <Field id="target_roles" label="Roles you're aiming for" hint="Press Enter after each role.">
              <TagInput
                value={draft.target_roles}
                onChange={(v) => set("target_roles", v)}
                placeholder="e.g. Backend Developer"
                suggestions={ROLE_SUGGESTIONS}
              />
            </Field>
            <div className="grid gap-2">
              <Label>Experience level</Label>
              <ChipGroup
                label="Experience level"
                multiple={false}
                options={EXPERIENCE_LEVELS}
                value={draft.experience_level}
                onChange={(v) => set("experience_level", v)}
              />
            </div>
            <Field
              id="career_goal"
              label="What are you working towards?"
              hint="Optional. A sentence or two is plenty, e.g. 'An entry-level backend role at a product company by mid-2027.'"
            >
              <Textarea
                value={draft.career_goal}
                onChange={(e) => set("career_goal", e.target.value)}
                maxLength={4000}
                rows={3}
              />
            </Field>
          </>
        )}

        {step === 1 && (
          <>
            <Field id="preferred_locations" label="Preferred locations" hint="Leave empty if you're open to anywhere.">
              <TagInput
                value={draft.preferred_locations}
                onChange={(v) => set("preferred_locations", v)}
                placeholder="e.g. Bengaluru"
                suggestions={LOCATION_SUGGESTIONS}
              />
            </Field>
            <div className="grid gap-2">
              <Label>How you want to work</Label>
              <ChipGroup
                label="Work mode"
                options={WORK_MODES}
                value={draft.work_modes}
                onChange={(v) => set("work_modes", v)}
              />
            </div>
            <div className="grid gap-2">
              <Label>Job types</Label>
              <ChipGroup
                label="Job types"
                options={EMPLOYMENT_TYPES}
                value={draft.employment_types}
                onChange={(v) => set("employment_types", v)}
              />
            </div>
            <Field id="location" label="Where you're based" hint="Optional. Used to judge commute and relocation.">
              <Input value={draft.location} onChange={(e) => set("location", e.target.value)} maxLength={200} />
            </Field>
          </>
        )}

        {step === 2 && (
          <div className="grid gap-4">
            <p className="text-muted-foreground">
              CareerPilot can remember things you tell the assistant, like &ldquo;I prefer backend roles&rdquo;, and use
              them in later recommendations. You can see, edit and delete everything it remembers on the Memory page.
            </p>
            <div className="flex items-start gap-3 rounded-md border bg-card p-4">
              <Checkbox
                id="memory_consent"
                checked={draft.memory_consent}
                onCheckedChange={(v) => set("memory_consent", v === true)}
              />
              <div className="grid gap-1">
                <Label htmlFor="memory_consent">Let CareerPilot remember my career preferences</Label>
                <p className="text-sm text-muted-foreground">
                  Off by default. Without it, each conversation starts fresh and only your saved settings are used.
                </p>
              </div>
            </div>
          </div>
        )}

        <div className="mt-auto flex items-center justify-between border-t pt-6">
          <Button
            type="button"
            variant="ghost"
            onClick={() => {
              setStepError(null);
              setStep((s) => s - 1);
            }}
            disabled={step === 0 || saving}
          >
            Back
          </Button>
          <Button type="submit" disabled={saving}>
            {saving && <Loader2 className="animate-spin" aria-hidden />}
            {step < STEPS.length - 1 ? "Continue" : "Finish setup"}
          </Button>
        </div>
      </form>
    </div>
  );
}

export default function OnboardingPage() {
  return (
    <RequireAuth requireOnboarding={false}>
      <OnboardingFlow />
    </RequireAuth>
  );
}
