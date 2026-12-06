export type SkillStatus =
  "strong" | "intermediate" | "needs_improvement" | "not_assessed" | "missing" | "not_mentioned";
export type Level = "high" | "medium" | "low";

export interface MarketBasis {
  sample_size: number;
  sufficient: boolean;
  min_sample: number;
  window: { from: string | null; to: string | null };
  sources: Record<string, number>;
  caveat: string;
}

export interface Requirement {
  skill: string;
  display: string;
  category: string | null;
  importance: number;
  importance_label: Level;
  reasons: string[];
  baseline?: "core" | "common" | null;
  postings?: number;
  share?: number;
  required_postings?: number;
  job_importance?: "required" | "preferred" | "mentioned";
  status: SkillStatus;
  status_label: string;
  evidence: string;
  priority?: number;
  priority_label?: Level;
  exercise?: string;
  estimated_hours?: number;
  rank?: number;
}

export interface SkillGapResponse {
  version: string;
  profile_available: boolean;
  basis: {
    mode: "role" | "job";
    role?: string;
    role_known?: boolean;
    location?: string | null;
    market?: MarketBasis;
    job?: { id: string; title: string; company: string; url: string };
    method: string;
    note?: string;
  };
  summary: {
    requirements: number;
    on_profile: number;
    high_importance: number;
    high_importance_on_profile: number;
    gaps: number;
    not_mentioned: number;
    missing: number;
  };
  gaps: Requirement[];
  strengths: Requirement[];
  requirements: Requirement[];
  note: string;
}

export interface RoleOption {
  role: string;
  baseline: string | null;
  yours: boolean;
  postings: number;
}
export interface RolesResponse {
  roles: RoleOption[];
  preferred_locations: string[];
  min_sample: number;
}

export interface TrendRow {
  skill: string;
  display: string;
  recent_share: number;
  previous_share: number;
  recent_postings: number;
  previous_postings: number;
}

export interface MarketInsights {
  role: string | null;
  role_known: boolean;
  location: string | null;
  sample_size: number;
  total_active_postings: number;
  sufficient: boolean;
  min_sample: number;
  window: { from: string | null; to: string | null };
  sources: Record<string, number>;
  skills: {
    skill: string;
    display: string;
    category: string | null;
    postings: number;
    share: number;
    required_postings: number;
  }[];
  combinations: { skills: string[]; postings: number; share: number }[];
  locations: { location: string; postings: number }[];
  work_modes: Record<string, number>;
  trends: {
    available: boolean;
    reason: string;
    window_days?: number;
    recent?: { postings: number };
    previous?: { postings: number };
    rising?: TrendRow[];
    falling?: TrendRow[];
  };
  caveat: string;
}

export type MilestoneStatus = "not_started" | "in_progress" | "completed" | "skipped";

export interface Resource {
  title: string;
  url: string | null;
  kind: string;
}

export interface Milestone {
  id: string;
  position: number;
  title: string;
  objective: string | null;
  topics: string[];
  resources: Resource[];
  project: string | null;
  estimated_hours: number | null;
  skills: { skill: string; display: string }[];
  target_date: string | null;
  notes: string | null;
  status: MilestoneStatus;
  completed_at: string | null;
  user_edited: boolean;
}

export interface RoadmapProgress {
  milestones: number;
  completed: number;
  in_progress: number;
  skipped: number;
  hours_total: number;
  hours_completed: number;
  next_milestone_id: string | null;
  overdue: number;
}

export interface Roadmap {
  id: string;
  title: string;
  target_role: string;
  deadline: string | null;
  weekly_hours: number | null;
  status: "active" | "archived" | "completed";
  generated_by: "template" | "ai" | "ai+template";
  basis: {
    mode?: "role" | "job";
    role?: string;
    job?: { id: string; title: string; company: string };
    location?: string | null;
    market?: MarketBasis;
    method?: string;
    gaps?: { skill: string; display: string; status: SkillStatus; priority_label: Level }[];
    schedule?: { total_hours: number; weeks?: number | null; end?: string; hours_per_week_needed?: number };
    warnings?: string[];
    ai_notes?: string[];
    estimates_note?: string;
    generated_at?: string;
  };
  created_at: string;
  updated_at: string;
  progress: RoadmapProgress;
  milestones: Milestone[];
}

export interface Reassessment {
  available: boolean;
  reason?: string;
  now_on_profile?: { skill: string; display: string; status: string }[];
  new_gaps?: { skill: string; display: string; status: SkillStatus; priority_label: Level; reasons: string[] }[];
  note?: string;
}

export interface RoadmapCreate {
  role?: string;
  job_id?: string;
  location?: string;
  deadline?: string;
  weekly_hours?: number;
  max_skills?: number;
  skills?: string[];
}

export type SelfStatus = "have" | "strong" | "intermediate" | "needs_improvement" | "lack" | "clear";
