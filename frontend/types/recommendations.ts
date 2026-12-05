// Mirrors backend/app/schemas/recommendations.py
import type { FeedbackType, JobCard } from "@/types/jobs";

export type ComponentKey = "skills" | "experience" | "semantic" | "location" | "preference";

export interface ComponentScore {
  score: number | null;
  weight: number;
  effective_weight: number;
  contribution: number;
}

export interface MatchExplanation {
  summary: string;
  positives: string[];
  concerns: string[];
  skills_matched: string[];
  skills_missing_required: string[];
  skills_missing_preferred: string[];
}

export interface ScoreCap {
  rule: "outside_your_country" | "seniority_gap" | string;
  cap: number;
  reason: string;
}

export interface Recommendation {
  id: string;
  /** Final score, after any cap. */
  score: number;
  /** Sum of the weighted parts before caps. */
  weighted_score: number;
  caps_applied: ScoreCap[];
  job: JobCard;
  components: Record<ComponentKey, ComponentScore>;
  explanation: MatchExplanation;
  feedback: FeedbackType | null;
  scoring_version: string;
  updated_at: string;
}

export interface SkillRow {
  skill: string;
  importance: "required" | "preferred" | "mentioned";
  weight: number;
  strength: number;
  basis: string;
}

export interface RecommendationDetail extends Recommendation {
  weights: Record<ComponentKey, number>;
  breakdown: {
    components: Record<ComponentKey, ComponentScore & { details: Record<string, unknown> & { skills?: SkillRow[] } }>;
    formula: string;
    scoring_version: string;
  };
}

export interface RecommendationList {
  items: Recommendation[];
  total: number;
  page: number;
  page_size: number;
  generated_at: string | null;
  weights: Record<ComponentKey, number>;
  scoring_version: string;
}

export interface GenerateResponse {
  generated: number;
  scored: number;
  pool: number;
  excluded_by_feedback: number;
  semantic_available: boolean;
  embedding_model: string | null;
  notes: string[];
  generated_at: string;
}

export type MatchStatus = "active" | "new" | "saved" | "interested" | "applied" | "dismissed" | "not_relevant";
