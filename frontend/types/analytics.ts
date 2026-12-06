export interface Rate {
  num: number;
  den: number;
  rate: number | null;
}

export interface Analytics {
  generated_at: string;
  weeks: number;
  funnel: {
    discovered: number;
    matched: number;
    strong_matches: number;
    tracked: number;
    applied: number;
    interviews: number;
    offers: number;
  };
  conversion: { tracked_to_applied: Rate; applied_to_interview: Rate; interview_to_offer: Rate };
  status_distribution: { status: string; count: number }[];
  applications_over_time: { week: string; added: number; applied: number }[];
  top_roles: { role: string; matches: number; avg_score: number }[];
  job_categories: { category: string; count: number }[];
  recommendation_trend: {
    at: string;
    kept: number;
    avg_score: number | null;
    top_score: number | null;
    strong: number;
  }[];
  skills:
    | { available: false; reason: string }
    | {
        available: true;
        role: string;
        sample_size: number;
        sufficient: boolean;
        caveat: string;
        demand: { skill: string; postings: number; share: number; on_profile: boolean }[];
        top_gaps: { rank: number; skill: string; priority: string; status: string }[];
        profile_available: boolean;
      };
  learning: {
    roadmaps: number;
    milestones: number;
    completed: number;
    hours_total: number;
    hours_completed: number;
    completions_by_week: { week: string; completed: number }[];
  };
  interviews: { sessions: number; answers: number; scored_sessions: { at: string; target: string; overall: number }[] };
  activity: {
    week: string;
    application_updates: number;
    interview_answers: number;
    documents: number;
    milestones_completed: number;
    assistant_messages: number;
  }[];
}

export interface FeatureUsage {
  feature: string;
  calls: number;
  failed: number;
  errors: Record<string, number>;
  p50_ms: number | null;
  p95_ms: number | null;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number | null;
  models: Record<string, number>;
}

export interface AIUsage {
  days: number;
  scope: string;
  totals: {
    calls: number;
    failed: number;
    input_tokens: number;
    output_tokens: number;
    cost_usd: number | null;
    cost_configured: boolean;
  };
  features: FeatureUsage[];
  assistant: {
    runs: number;
    runs_with_failures: number;
    tool_calls: number;
    tools: { tool: string; calls: number; failed: number }[];
  };
  note: string;
}
