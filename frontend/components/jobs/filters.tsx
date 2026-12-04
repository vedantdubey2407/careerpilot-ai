"use client";

import { ChipGroup } from "@/components/common/chip-group";
import { TagInput } from "@/components/common/tag-input";
import { Label } from "@/components/ui/label";
import { EMPLOYMENT_TYPES, LOCATION_SUGGESTIONS, WORK_MODES } from "@/lib/options";
import type { ExperienceLevel } from "@/types/api";
import type { SearchCriteria } from "@/types/jobs";

const LEVELS: { value: ExperienceLevel; label: string }[] = [
  { value: "internship", label: "Internship" },
  { value: "entry", label: "Entry" },
  { value: "mid", label: "Mid" },
  { value: "senior", label: "Senior" },
];
const POSTED: { value: string; label: string }[] = [
  { value: "any", label: "Any time" },
  { value: "1", label: "24 hours" },
  { value: "7", label: "7 days" },
  { value: "30", label: "30 days" },
];

export const EMPTY_CRITERIA: SearchCriteria = {
  text: "",
  skills: [],
  locations: [],
  remote_ok: false,
  work_modes: [],
  employment_types: [],
  experience_levels: [],
  companies: [],
  posted_within_days: null,
  salary_min: null,
};

export function Filters({ value, onChange }: { value: SearchCriteria; onChange: (c: SearchCriteria) => void }) {
  const set = <K extends keyof SearchCriteria>(k: K, v: SearchCriteria[K]) => onChange({ ...value, [k]: v });
  return (
    <div className="grid gap-6">
      <div className="grid gap-2">
        <Label>Work mode</Label>
        <ChipGroup
          label="Work mode"
          options={WORK_MODES}
          value={value.work_modes}
          onChange={(v) => set("work_modes", v)}
        />
      </div>
      <div className="grid gap-2">
        <Label>Job type</Label>
        <ChipGroup
          label="Job type"
          options={EMPLOYMENT_TYPES}
          value={value.employment_types}
          onChange={(v) => set("employment_types", v)}
        />
      </div>
      <div className="grid gap-2">
        <Label>Level</Label>
        <ChipGroup
          label="Level"
          options={LEVELS}
          value={value.experience_levels}
          onChange={(v) => set("experience_levels", v)}
        />
        <p className="text-xs text-muted-foreground">Postings that don&apos;t state a level are kept.</p>
      </div>
      <div className="grid gap-2">
        <Label htmlFor="f-locations">Locations</Label>
        <TagInput
          id="f-locations"
          value={value.locations}
          onChange={(v) => set("locations", v)}
          placeholder="Add a city or country"
          suggestions={LOCATION_SUGGESTIONS.filter((l) => !l.startsWith("Remote"))}
        />
        {value.locations.length > 0 && (
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={value.remote_ok}
              onChange={(e) => set("remote_ok", e.target.checked)}
              className="size-4 accent-[var(--primary)]"
            />
            Also include remote roles open there
          </label>
        )}
      </div>
      <div className="grid gap-2">
        <Label htmlFor="f-skills">Must mention</Label>
        <TagInput
          id="f-skills"
          value={value.skills}
          onChange={(v) =>
            set(
              "skills",
              v.map((x) => x.toLowerCase()),
            )
          }
          placeholder="e.g. fastapi"
        />
      </div>
      <div className="grid gap-2">
        <Label>Posted within</Label>
        <ChipGroup
          label="Posted within"
          multiple={false}
          options={POSTED}
          value={[value.posted_within_days ? String(value.posted_within_days) : "any"]}
          onChange={(v) => set("posted_within_days", v[0] === "any" ? null : Number(v[0]))}
        />
      </div>
    </div>
  );
}
