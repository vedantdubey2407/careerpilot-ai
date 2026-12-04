// Mirrors backend/app/schemas/jobs.py and app/services/jobs/query_parser.py
import type { EmploymentType, ExperienceLevel, WorkMode } from "@/types/api";

export interface SearchCriteria {
  text: string;
  skills: string[];
  locations: string[];
  remote_ok: boolean;
  work_modes: WorkMode[];
  employment_types: EmploymentType[];
  experience_levels: ExperienceLevel[];
  companies: string[];
  posted_within_days: number | null;
  salary_min: number | null;
}

export interface Salary {
  min: number | null;
  max: number | null;
  currency: string | null;
  period: string | null;
  is_estimated: boolean;
}

export interface SkillOverlap {
  required_matched: string[];
  required_not_in_profile: string[];
  preferred_matched: string[];
  preferred_not_in_profile: string[];
}

export interface JobCard {
  id: string;
  title: string;
  company: string;
  location: string | null;
  country: string | null;
  work_mode: WorkMode;
  employment_type: EmploymentType;
  experience_level: ExperienceLevel;
  min_years: number | null;
  max_years: number | null;
  salary: Salary | null;
  posted_at: string | null;
  retrieved_at: string;
  source: string;
  attribution: string;
  url: string;
  is_demo: boolean;
  description_is_snippet: boolean;
  required_skills: string[];
  preferred_skills: string[];
  mentioned_skills: string[];
  overlap: SkillOverlap | null;
  /** Your match score for this job, if it's in your latest generated matches. */
  match_score?: number | null;
  /** Your latest feedback on this job. */
  feedback?: FeedbackType | null;
}

export type FeedbackType = "saved" | "interested" | "applied" | "dismissed" | "not_relevant";

export interface SearchExplanation {
  score: number;
  keyword_rank: number | null;
  semantic_rank: number | null;
  similarity: number | null;
  matched_terms: string[];
  keyword_contribution: number;
  semantic_contribution: number;
}

export interface SearchResponse {
  query: string;
  criteria: SearchCriteria;
  interpretation: string[];
  mode_used: "hybrid" | "keyword" | "semantic";
  semantic_available: boolean;
  embedding_model: string | null;
  weights: { semantic: number; keyword: number; rrf_k: number };
  notes: string[];
  total: number;
  page: number;
  page_size: number;
  hits: { job: JobCard; explanation: SearchExplanation }[];
}

export interface JobDetail extends JobCard {
  description: string;
  category: string | null;
  expires_at: string | null;
  is_active: boolean;
  similar: [JobCard, number][];
}

export interface IngestionRun {
  source: string;
  scope: string | null;
  status: "running" | "succeeded" | "failed" | "skipped";
  started_at: string;
  finished_at: string | null;
  fetched: number;
  created: number;
  updated: number;
  expired: number;
  error: string | null;
}

export interface SourceStatus {
  source: string;
  attribution: string;
  enabled: boolean;
  scopes: string[];
  active_jobs: number;
  last_run: IngestionRun | null;
  terms: string;
}
