"use client";

import * as React from "react";
import { Loader2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { toast } from "sonner";

import { ChipGroup } from "@/components/common/chip-group";
import { TagInput } from "@/components/common/tag-input";
import { PageHeader } from "@/components/layout/app-shell";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { useProfile, useUpdatePreferences, useUpdateProfile } from "@/hooks/use-profile";
import { ApiError } from "@/lib/api/client";
import { useAuth } from "@/lib/auth";
import { EMPLOYMENT_TYPES, EXPERIENCE_LEVELS, LOCATION_SUGGESTIONS, ROLE_SUGGESTIONS, WORK_MODES } from "@/lib/options";
import type { EmploymentType, ExperienceLevel, ProfileResponse, WorkMode } from "@/types/api";

function Section({ title, description, children }: { title: string; description: string; children: React.ReactNode }) {
  return (
    <section className="grid gap-6 border-b py-8 last:border-b-0 lg:grid-cols-[16rem_minmax(0,36rem)] lg:gap-12">
      <div className="space-y-1">
        <h2 className="text-2xl font-semibold">{title}</h2>
        <p className="text-sm text-muted-foreground">{description}</p>
      </div>
      {children}
    </section>
  );
}

function ProfileForm({ data }: { data: ProfileResponse }) {
  const update = useUpdateProfile();
  const [v, setV] = React.useState({
    full_name: data.user.full_name ?? "",
    headline: data.profile.headline ?? "",
    location: data.profile.location ?? "",
    career_goal: data.profile.career_goal ?? "",
    memory_consent: data.profile.memory_consent,
  });

  return (
    <form
      className="grid gap-5"
      onSubmit={async (e) => {
        e.preventDefault();
        try {
          await update.mutateAsync({
            full_name: v.full_name.trim() || null,
            headline: v.headline.trim() || null,
            location: v.location.trim() || null,
            career_goal: v.career_goal.trim() || null,
            memory_consent: v.memory_consent,
          });
          toast.success("Profile saved");
        } catch (err) {
          toast.error(err instanceof Error ? err.message : "Couldn't save your profile.");
        }
      }}
    >
      <Field id="full_name" label="Full name">
        <Input value={v.full_name} maxLength={200} onChange={(e) => setV({ ...v, full_name: e.target.value })} />
      </Field>
      <Field id="headline" label="Headline" hint="e.g. Final-year AI/ML student building backend systems">
        <Input value={v.headline} maxLength={300} onChange={(e) => setV({ ...v, headline: e.target.value })} />
      </Field>
      <Field id="location" label="Where you're based">
        <Input value={v.location} maxLength={200} onChange={(e) => setV({ ...v, location: e.target.value })} />
      </Field>
      <Field id="career_goal" label="Career goal">
        <Textarea
          value={v.career_goal}
          maxLength={4000}
          rows={3}
          onChange={(e) => setV({ ...v, career_goal: e.target.value })}
        />
      </Field>
      <div className="flex items-start gap-3">
        <Checkbox
          id="memory_consent"
          checked={v.memory_consent}
          onCheckedChange={(c) => setV({ ...v, memory_consent: c === true })}
        />
        <div className="grid gap-1">
          <Label htmlFor="memory_consent">Let CareerPilot remember my career preferences</Label>
          <p className="text-sm text-muted-foreground">
            You can review and delete remembered items on the Memory page.
          </p>
        </div>
      </div>
      <div>
        <Button type="submit" disabled={update.isPending}>
          {update.isPending && <Loader2 className="animate-spin" aria-hidden />}
          Save profile
        </Button>
      </div>
    </form>
  );
}

function PreferencesForm({ data }: { data: ProfileResponse }) {
  const update = useUpdatePreferences();
  const p = data.profile;
  const [roles, setRoles] = React.useState(p.target_roles);
  const [locations, setLocations] = React.useState(p.preferred_locations);
  const [modes, setModes] = React.useState<WorkMode[]>(p.work_modes);
  const [types, setTypes] = React.useState<EmploymentType[]>(p.employment_types);
  const [level, setLevel] = React.useState<ExperienceLevel[]>(
    p.experience_level === "unknown" ? [] : [p.experience_level],
  );

  return (
    <form
      className="grid gap-6"
      onSubmit={async (e) => {
        e.preventDefault();
        try {
          await update.mutateAsync({
            target_roles: roles,
            preferred_locations: locations,
            work_modes: modes,
            employment_types: types,
            experience_level: level[0] ?? "unknown",
          });
          toast.success("Preferences saved");
        } catch (err) {
          toast.error(err instanceof Error ? err.message : "Couldn't save your preferences.");
        }
      }}
    >
      <Field id="pref_roles" label="Target roles">
        <TagInput value={roles} onChange={setRoles} placeholder="Add a role" suggestions={ROLE_SUGGESTIONS} />
      </Field>
      <Field id="pref_locations" label="Preferred locations" hint="Leave empty if you're open to anywhere.">
        <TagInput
          value={locations}
          onChange={setLocations}
          placeholder="Add a location"
          suggestions={LOCATION_SUGGESTIONS}
        />
      </Field>
      <div className="grid gap-2">
        <Label>Experience level</Label>
        <ChipGroup
          label="Experience level"
          multiple={false}
          options={EXPERIENCE_LEVELS}
          value={level}
          onChange={setLevel}
        />
      </div>
      <div className="grid gap-2">
        <Label>Work mode</Label>
        <ChipGroup label="Work mode" options={WORK_MODES} value={modes} onChange={setModes} />
      </div>
      <div className="grid gap-2">
        <Label>Job types</Label>
        <ChipGroup label="Job types" options={EMPLOYMENT_TYPES} value={types} onChange={setTypes} />
      </div>
      <div>
        <Button type="submit" disabled={update.isPending}>
          {update.isPending && <Loader2 className="animate-spin" aria-hidden />}
          Save preferences
        </Button>
      </div>
    </form>
  );
}

function DeleteAccount() {
  const { deleteAccount } = useAuth();
  const router = useRouter();
  const [open, setOpen] = React.useState(false);
  const [password, setPassword] = React.useState("");
  const [error, setError] = React.useState<string | null>(null);
  const [pending, setPending] = React.useState(false);
  if (!open)
    return (
      <div>
        <Button variant="outline" className="border-rust/50 text-rust hover:bg-rust/10" onClick={() => setOpen(true)}>
          Delete my account
        </Button>
      </div>
    );
  return (
    <form
      className="space-y-3 rounded-lg border border-rust/40 p-4"
      onSubmit={async (e) => {
        e.preventDefault();
        setError(null);
        setPending(true);
        try {
          await deleteAccount(password);
          toast("Your account and all its data were deleted.");
          router.replace("/login");
        } catch (err) {
          setError(err instanceof ApiError ? err.message : "Couldn't delete the account. Try again.");
        } finally {
          setPending(false);
        }
      }}
    >
      <p className="text-sm">
        This deletes your resumes and their files, profile, matches, applications, interviews, documents, roadmaps,
        assistant conversations, memories and usage records. It can&apos;t be undone.
      </p>
      <Field id="delete-password" label="Your password" error={error ?? undefined}>
        <Input
          id="delete-password"
          type="password"
          autoComplete="current-password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          aria-invalid={!!error}
          required
        />
      </Field>
      <div className="flex gap-2">
        <Button type="submit" className="bg-rust text-white hover:bg-rust/90" disabled={!password || pending}>
          {pending && <Loader2 className="animate-spin" aria-hidden />}
          Delete everything
        </Button>
        <Button type="button" variant="ghost" onClick={() => setOpen(false)}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

export default function SettingsPage() {
  const { data, isPending } = useProfile();
  return (
    <>
      <PageHeader title="Settings" description="Your profile and the preferences used to filter and rank jobs." />
      <div className="px-6 lg:px-10">
        {isPending || !data ? (
          <div className="space-y-4 py-8">
            <Skeleton className="h-8 w-48" />
            <Skeleton className="h-40 w-full max-w-xl" />
          </div>
        ) : (
          <>
            <Section title="Profile" description={`Signed in as ${data.user.email}.`}>
              <ProfileForm data={data} />
            </Section>
            <Section
              title="Job preferences"
              description="Used to filter searches and to score location and preference fit."
            >
              <PreferencesForm data={data} />
            </Section>
            <Section
              title="Delete account"
              description="Remove your account and everything CareerPilot stores about you."
            >
              <DeleteAccount />
            </Section>
          </>
        )}
      </div>
    </>
  );
}
