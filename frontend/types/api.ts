// Mirrors backend Pydantic schemas (backend/app/schemas). Keep in sync.

export type WorkMode = "remote" | "hybrid" | "onsite" | "unknown";
export type EmploymentType = "full_time" | "part_time" | "internship" | "contract" | "temporary" | "unknown";
export type ExperienceLevel = "internship" | "entry" | "mid" | "senior" | "lead" | "unknown";

export interface User {
  id: string;
  email: string;
  full_name: string | null;
  is_active: boolean;
}

export interface TokenResponse {
  access_token: string;
  token_type: "bearer";
  expires_in: number;
}

export interface UserProfile {
  headline: string | null;
  location: string | null;
  career_goal: string | null;
  target_roles: string[];
  preferred_locations: string[];
  work_modes: WorkMode[];
  employment_types: EmploymentType[];
  experience_level: ExperienceLevel;
  onboarding_completed: boolean;
  memory_consent: boolean;
}

export interface ProfileResponse {
  user: User;
  profile: UserProfile;
}

export interface ProfileUpdate {
  full_name?: string | null;
  headline?: string | null;
  location?: string | null;
  career_goal?: string | null;
  onboarding_completed?: boolean;
  memory_consent?: boolean;
}

export interface PreferencesUpdate {
  target_roles?: string[];
  preferred_locations?: string[];
  work_modes?: WorkMode[];
  employment_types?: EmploymentType[];
  experience_level?: ExperienceLevel;
}

export interface SkillEntry {
  skill: string;
  category: string | null;
  level: string;
  evidence: unknown[];
  source: string;
  confidence: number;
}

export interface SystemStatus {
  integrations: {
    llm: { configured: boolean; provider: string };
    embeddings: { provider: string; model: string; dim: number };
    job_providers: Record<"adzuna" | "remotive" | "arbeitnow" | "greenhouse" | "lever" | "demo_dataset", boolean>;
    storage: string;
  };
  scoring_weights: Record<"skills" | "experience" | "semantic" | "location" | "preference", number>;
}

export interface ApiErrorBody {
  error: { code: string; message: string; details?: unknown };
}
