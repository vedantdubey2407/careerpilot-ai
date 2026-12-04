// Mirrors backend/app/schemas/resume.py and app/services/resume/{schemas,analysis,improvement}.py

export type ResumeStatus = "uploaded" | "processing" | "parsed" | "failed";

export interface VersionSummary {
  id: string;
  version_number: number;
  label: string | null;
  target_role: string | null;
  is_optimized: boolean;
  created_at: string;
  overall_score: number | null;
}

export interface Resume {
  id: string;
  original_filename: string;
  content_type: string;
  size_bytes: number;
  status: ResumeStatus;
  error: string | null;
  is_primary: boolean;
  created_at: string;
  versions: VersionSummary[];
}

export interface UploadResponse {
  resume: Resume;
  processing: "inline" | "queued";
}

export interface EducationItem {
  institution: string | null;
  degree: string | null;
  field_of_study: string | null;
  start_year: number | null;
  graduation_year: number | null;
  grade: string | null;
  location: string | null;
}
export interface ExperienceItem {
  company: string | null;
  title: string | null;
  kind: "job" | "internship" | "other";
  start: string | null;
  end: string | null;
  location: string | null;
  bullets: string[];
}
export interface ProjectItem {
  name: string | null;
  description: string | null;
  technologies: string[];
  bullets: string[];
  link: string | null;
}
export interface CertificationItem {
  name: string | null;
  issuer: string | null;
  year: number | null;
}
export interface ParsedResume {
  full_name: string | null;
  email: string | null;
  phone: string | null;
  location: string | null;
  links: string[];
  summary: string | null;
  education: EducationItem[];
  experience: ExperienceItem[];
  projects: ProjectItem[];
  certifications: CertificationItem[];
  achievements: string[];
  skills: string[];
}
export interface SkillEvidence {
  skill: string;
  display: string;
  category: string | null;
  evidence: { section: string; item?: string }[];
}
export interface FieldConfidence {
  confidence: number;
  source: "rules" | "llm" | "rules+llm" | "user";
}
export interface OptimizationChange {
  location: string;
  original: string;
  improved: string | null;
  blocked: boolean;
  issues: string[];
  suggestion_for_user: string | null;
}
export interface ParseResult {
  resume: ParsedResume;
  skills: SkillEvidence[];
  confidence: Record<string, FieldConfidence>;
  missing_fields: string[];
  warnings: string[];
  method: "rules" | "rules+llm";
  llm_model: string | null;
  dropped_ungrounded: string[];
  extraction: { method?: string; page_count?: number; kind?: string };
  taxonomy_version: string;
  optimization?: { base_version_id: string; changes: OptimizationChange[] };
}

export type Severity = "good" | "info" | "warning" | "issue";
export interface Finding {
  severity: Severity;
  message: string;
  evidence: string[];
}
export interface CategoryScore {
  key: string;
  label: string;
  score: number;
  weight: number;
  applicable: boolean;
  explanation: string;
  findings: Finding[];
}
export interface WeakBullet {
  text: string;
  location: string;
  reasons: string[];
}
export interface AnalysisReport {
  rubric_version: string;
  overall_score: number;
  target_role: string | null;
  matched_role_profile: string | null;
  categories: CategoryScore[];
  weak_bullets: WeakBullet[];
  strengths: string[];
  top_actions: string[];
  stats: { words: number; bullets: number; skills_recognised: number; pages: number };
  disclaimer: string;
}

export interface VersionDetail extends VersionSummary {
  parsed: ParseResult;
  analysis: AnalysisReport | null;
}

export interface Improvement {
  kind: "bullet" | "summary" | "project_description";
  original: string;
  improved: string | null;
  what_changed: string | null;
  suggestion_for_user: string | null;
  guard: { passed: boolean; issues: string[] };
  model: string | null;
}

export interface CandidateProfile {
  full_name: string | null;
  email: string | null;
  phone: string | null;
  location: string | null;
  summary: string | null;
  education: EducationItem[];
  experience: ExperienceItem[];
  projects: ProjectItem[];
  certifications: CertificationItem[];
  achievements: string[];
  extraction_confidence: Record<string, FieldConfidence>;
  missing_fields: string[];
  user_corrected: boolean;
  resume_version_id: string | null;
}
