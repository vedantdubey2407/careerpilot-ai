"use client";

import * as React from "react";
import { AlertTriangle, Loader2, Pencil, ShieldAlert } from "lucide-react";
import { toast } from "sonner";

import { TagInput } from "@/components/common/tag-input";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { useSkills } from "@/hooks/use-profile";
import { useCandidate, useUpdateCandidate } from "@/hooks/use-resume";
import { cn } from "@/lib/utils";
import type { FieldConfidence, ParseResult, SkillEvidence } from "@/types/resume";

const FIELD_LABELS: Record<string, string> = {
  full_name: "Name",
  email: "Email",
  phone: "Phone",
  location: "Location",
  summary: "Summary",
  links: "Links",
  education: "Education",
  experience: "Experience",
  projects: "Projects",
  skills: "Skills",
  certifications: "Certifications",
  achievements: "Achievements",
};

function confidenceText(c?: FieldConfidence) {
  if (!c) return null;
  const level = c.confidence >= 0.85 ? "High" : c.confidence >= 0.6 ? "Medium" : "Low";
  const src =
    c.source === "user"
      ? "you edited this"
      : c.source === "rules+llm"
        ? "rules and AI agree"
        : c.source === "llm"
          ? "found by AI"
          : "found by rules";
  return { level, src };
}

function Confidence({ c }: { c?: FieldConfidence }) {
  const t = confidenceText(c);
  if (!t) return null;
  return (
    <span
      className={cn(
        "text-xs",
        t.level === "High"
          ? "text-moss"
          : t.level === "Medium"
            ? "text-muted-foreground"
            : "text-[#9a6b00] dark:text-signal",
      )}
    >
      {t.level} confidence, {t.src}
    </span>
  );
}

function Row({ label, value, conf }: { label: string; value: React.ReactNode; conf?: FieldConfidence }) {
  return (
    <div className="grid gap-1 py-3 sm:grid-cols-[8rem_1fr]">
      <dt className="text-sm text-muted-foreground">{label}</dt>
      <dd className="min-w-0">
        <div className="break-words">{value || <span className="text-muted-foreground">Not found</span>}</div>
        <Confidence c={conf} />
      </dd>
    </div>
  );
}

function SkillGroups({ skills }: { skills: SkillEvidence[] }) {
  const used = skills.filter((s) => s.evidence.some((e) => e.section === "projects" || e.section === "experience"));
  const listed = skills.filter((s) => !used.includes(s));
  const where = (s: SkillEvidence) =>
    s.evidence
      .filter((e) => e.item)
      .map((e) => e.item)
      .filter((v, i, a) => a.indexOf(v) === i)
      .join(", ");
  return (
    <div className="space-y-5">
      <div>
        <h4 className="text-sm font-medium">Used in your projects or roles ({used.length})</h4>
        <div className="mt-2 flex flex-wrap gap-1.5">
          {used.map((s) => (
            <Badge key={s.skill} variant="matched" title={`Seen in: ${where(s)}`}>
              {s.display}
            </Badge>
          ))}
          {!used.length && <span className="text-sm text-muted-foreground">None found.</span>}
        </div>
      </div>
      <div>
        <h4 className="text-sm font-medium">Listed only ({listed.length})</h4>
        <p className="text-xs text-muted-foreground">
          Mentioned in your skills list but not in a project or role. Showing how you used them makes them more
          credible.
        </p>
        <div className="mt-2 flex flex-wrap gap-1.5">
          {listed.map((s) => (
            <Badge key={s.skill} variant="secondary">
              {s.display}
            </Badge>
          ))}
        </div>
      </div>
    </div>
  );
}

function CorrectionForm({ onDone }: { onDone: () => void }) {
  const cand = useCandidate();
  const skills = useSkills();
  const update = useUpdateCandidate();
  const c = cand.data;
  const [v, setV] = React.useState({
    full_name: c?.full_name ?? "",
    email: c?.email ?? "",
    phone: c?.phone ?? "",
    location: c?.location ?? "",
    summary: c?.summary ?? "",
  });
  const [skillList, setSkillList] = React.useState<string[]>(() => (skills.data ?? []).map((s) => s.skill));

  return (
    <form
      className="grid max-w-xl gap-5"
      onSubmit={async (e) => {
        e.preventDefault();
        try {
          await update.mutateAsync({
            full_name: v.full_name.trim() || null,
            email: v.email.trim() || null,
            phone: v.phone.trim() || null,
            location: v.location.trim() || null,
            summary: v.summary.trim() || null,
            skills: skillList,
          });
          toast.success("Profile corrections saved");
          onDone();
        } catch (err) {
          toast.error(err instanceof Error ? err.message : "Couldn't save your corrections.");
        }
      }}
    >
      <p className="text-sm text-muted-foreground">
        Corrections update the profile CareerPilot uses for matching. Your resume file isn&apos;t changed, and
        re-processing the resume won&apos;t overwrite what you edit here.
      </p>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field id="c_name" label="Name">
          <Input value={v.full_name} onChange={(e) => setV({ ...v, full_name: e.target.value })} maxLength={200} />
        </Field>
        <Field id="c_location" label="Location">
          <Input value={v.location} onChange={(e) => setV({ ...v, location: e.target.value })} maxLength={200} />
        </Field>
        <Field id="c_email" label="Email">
          <Input type="email" value={v.email} onChange={(e) => setV({ ...v, email: e.target.value })} maxLength={320} />
        </Field>
        <Field id="c_phone" label="Phone">
          <Input value={v.phone} onChange={(e) => setV({ ...v, phone: e.target.value })} maxLength={50} />
        </Field>
      </div>
      <Field id="c_summary" label="Summary">
        <Textarea
          value={v.summary}
          onChange={(e) => setV({ ...v, summary: e.target.value })}
          rows={3}
          maxLength={3000}
        />
      </Field>
      <Field id="c_skills" label="Skills" hint="Add skills the parser missed, or remove ones it got wrong.">
        <TagInput value={skillList} onChange={setSkillList} placeholder="Add a skill" max={150} />
      </Field>
      <div className="flex gap-2">
        <Button type="submit" disabled={update.isPending}>
          {update.isPending && <Loader2 className="animate-spin" aria-hidden />}
          Save corrections
        </Button>
        <Button type="button" variant="ghost" onClick={onDone}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

export function DetailsPanel({
  parsed,
  isPrimary,
  generated = false,
}: {
  parsed: ParseResult;
  isPrimary: boolean;
  generated?: boolean;
}) {
  const [editing, setEditing] = React.useState(false);
  const r = parsed.resume;
  // Extraction confidence describes how the original upload was read; it doesn't apply to generated text.
  const conf: ParseResult["confidence"] = generated ? {} : parsed.confidence;

  return (
    <div className="space-y-10">
      {(parsed.warnings.length > 0 || parsed.dropped_ungrounded.length > 0) && (
        <div className="space-y-2">
          {parsed.warnings.map((w) => (
            <p key={w} className="flex gap-2 text-sm text-muted-foreground">
              <AlertTriangle className="mt-0.5 size-4 shrink-0 text-[#9a6b00] dark:text-signal" aria-hidden />
              {w}
            </p>
          ))}
          {parsed.dropped_ungrounded.length > 0 && (
            <details className="text-sm text-muted-foreground">
              <summary className="flex cursor-pointer gap-2">
                <ShieldAlert className="mt-0.5 size-4 shrink-0 text-moss" aria-hidden />
                {parsed.dropped_ungrounded.length} detail(s) the AI suggested weren&apos;t in your resume, so they were
                left out.
              </summary>
              <ul className="mt-2 list-disc pl-10">
                {parsed.dropped_ungrounded.map((d) => (
                  <li key={d}>{d}</li>
                ))}
              </ul>
            </details>
          )}
        </div>
      )}

      {parsed.missing_fields.length > 0 && (
        <p className="text-sm">
          <span className="font-medium">Not found in your resume: </span>
          <span className="text-muted-foreground">
            {parsed.missing_fields.map((f) => FIELD_LABELS[f] ?? f).join(", ")}.
          </span>
        </p>
      )}

      <section aria-labelledby="contact-heading">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <h2 id="contact-heading" className="text-2xl font-semibold">
            Extracted details
          </h2>
          {isPrimary && !editing && (
            <Button variant="outline" size="sm" onClick={() => setEditing(true)}>
              <Pencil /> Correct details
            </Button>
          )}
        </div>
        {editing ? (
          <div className="mt-4">
            <CorrectionForm onDone={() => setEditing(false)} />
          </div>
        ) : (
          <dl className="mt-3 divide-y border-y">
            <Row label="Name" value={r.full_name} conf={conf.full_name} />
            <Row label="Email" value={r.email} conf={conf.email} />
            <Row label="Phone" value={r.phone} conf={conf.phone} />
            <Row label="Location" value={r.location} conf={conf.location} />
            <Row label="Links" value={r.links.join(", ")} conf={conf.links} />
            <Row label="Summary" value={r.summary} conf={conf.summary} />
          </dl>
        )}
        {generated ? (
          <p className="mt-2 text-xs text-muted-foreground">
            This is a generated version. Corrections are made on the original upload, which is what matching uses.
          </p>
        ) : (
          !isPrimary && (
            <p className="mt-2 text-xs text-muted-foreground">
              Make this your main resume to use it for matching and to correct its details.
            </p>
          )
        )}
      </section>

      <section aria-labelledby="skills-heading">
        <h2 id="skills-heading" className="text-2xl font-semibold">
          Skills
        </h2>
        <p className="mt-1 mb-4 text-sm text-muted-foreground">
          {parsed.skills.length} found. CareerPilot doesn&apos;t guess how good you are at a skill from your resume;
          that comes later from your own assessment.
        </p>
        <SkillGroups skills={parsed.skills} />
      </section>

      {r.education.length > 0 && (
        <section aria-labelledby="edu-heading">
          <h2 id="edu-heading" className="text-2xl font-semibold">
            Education
          </h2>
          <ul className="mt-3 divide-y border-y">
            {r.education.map((e, i) => (
              <li key={i} className="py-3">
                <p className="font-medium">{e.institution ?? "Institution not found"}</p>
                <p className="text-sm text-muted-foreground">
                  {[
                    [e.degree, e.field_of_study].filter(Boolean).join(", "),
                    e.graduation_year ? `graduating ${e.graduation_year}` : null,
                    e.grade,
                  ]
                    .filter(Boolean)
                    .join(", ")}
                </p>
              </li>
            ))}
          </ul>
        </section>
      )}

      {(r.experience.length > 0 || r.projects.length > 0) && (
        <section aria-labelledby="work-heading">
          <h2 id="work-heading" className="text-2xl font-semibold">
            Experience and projects
          </h2>
          <ul className="mt-3 divide-y border-y">
            {r.experience.map((x, i) => (
              <li key={`x${i}`} className="py-4">
                <p className="font-medium">
                  {[x.title, x.company].filter(Boolean).join(" at ")}
                  {x.kind === "internship" && (
                    <Badge variant="outline" className="ml-2 align-middle">
                      Internship
                    </Badge>
                  )}
                </p>
                <p className="text-sm text-muted-foreground">{[x.start, x.end].filter(Boolean).join(" to ")}</p>
                <ul className="mt-2 list-disc space-y-1 pl-5 text-sm">
                  {x.bullets.map((b) => (
                    <li key={b}>{b}</li>
                  ))}
                </ul>
              </li>
            ))}
            {r.projects.map((p, i) => (
              <li key={`p${i}`} className="py-4">
                <p className="font-medium">{p.name}</p>
                {p.technologies.length > 0 && (
                  <p className="text-sm text-muted-foreground">{p.technologies.join(", ")}</p>
                )}
                {p.description && <p className="mt-1 text-sm">{p.description}</p>}
                <ul className="mt-2 list-disc space-y-1 pl-5 text-sm">
                  {p.bullets.map((b) => (
                    <li key={b}>{b}</li>
                  ))}
                </ul>
              </li>
            ))}
          </ul>
        </section>
      )}

      {(r.certifications.length > 0 || r.achievements.length > 0) && (
        <section aria-labelledby="extra-heading" className="grid gap-8 md:grid-cols-2">
          {r.certifications.length > 0 && (
            <div>
              <h2 id="extra-heading" className="text-2xl font-semibold">
                Certifications
              </h2>
              <ul className="mt-3 space-y-2 text-sm">
                {r.certifications.map((c, i) => (
                  <li key={i}>
                    {c.name}
                    <span className="text-muted-foreground">
                      {[c.issuer, c.year]
                        .filter(Boolean)
                        .map((x) => `, ${x}`)
                        .join("")}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {r.achievements.length > 0 && (
            <div>
              <h2 className="text-2xl font-semibold">Achievements</h2>
              <ul className="mt-3 list-disc space-y-1 pl-5 text-sm">
                {r.achievements.map((a) => (
                  <li key={a}>{a}</li>
                ))}
              </ul>
            </div>
          )}
        </section>
      )}

      <p className="text-xs text-muted-foreground">
        Read with {parsed.method === "rules+llm" ? `rules and AI (${parsed.llm_model})` : "rules only"}
        {parsed.extraction.method === "ocr" ? ", text recognised from a scanned PDF" : ""}.
      </p>
    </div>
  );
}
