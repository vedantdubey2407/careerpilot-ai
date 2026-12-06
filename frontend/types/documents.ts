export type DocKind =
  | "cover_letter"
  | "recruiter_outreach"
  | "followup"
  | "interview_introduction"
  | "professional_summary"
  | "linkedin_summary"
  | "project_description";

export interface DocKindInfo {
  kind: DocKind;
  label: string;
  needs: "target" | "application" | "project" | null;
  words: [number, number];
}

export interface CareerDocument {
  id: string;
  kind: DocKind;
  kind_label: string;
  title: string;
  content: string;
  job_id: string | null;
  application_id: string | null;
  user_edited: boolean;
  checks: { passed?: boolean; errors?: string[]; warnings?: string[]; words?: number };
  needs_review: boolean;
  target: { company?: string; role?: string };
  project: string | null;
  tone: string | null;
  model: string | null;
  created_at: string;
  updated_at: string;
}

export interface GenerateInput {
  kind: DocKind;
  job_id?: string;
  application_id?: string;
  target_role?: string;
  project?: string;
  tone?: "professional" | "warm" | "concise";
  notes?: string;
}
