// Mirrors backend/app/api/career/routes.py (SSE events) and app/schemas/career.py.

export interface JobLite {
  id: string;
  title: string;
  company: string;
  location: string | null;
  work_mode: string;
  employment_type: string;
  experience_level: string;
  url: string;
  is_demo: boolean;
  match_score: number | null;
}

export interface Source {
  id: string; // S1, S2...
  source_type: "resume" | "job" | string;
  source_id: string;
  title: string;
  snippet: string;
}

export type Card =
  | { type: "jobs"; query: string; total: number; interpretation?: string[]; items: JobLite[] }
  | { type: "job"; item: JobLite }
  | {
      type: "match";
      job: JobLite;
      components: Record<string, number | null>;
      explanation: { summary: string; concerns: string[]; skills_missing_required: string[] };
    }
  | {
      type: "skill_gap";
      job: JobLite;
      have_required: string[];
      missing_required: string[];
      have_preferred: string[];
      missing_preferred: string[];
    }
  | { type: "skill_priorities"; analysed_postings: number; items: { skill: string; postings: number }[] }
  | {
      type: "skill_gaps";
      target: string;
      mode: "role" | "job";
      market?: { sample_size: number; caveat: string } | null;
      summary: { gaps: number; high_importance: number; high_importance_on_profile: number };
      gaps: { rank: number; skill: string; status: string; priority: string; why: string[]; hours: number }[];
      strengths: string[];
      href: string;
    }
  | {
      type: "market";
      role: string | null;
      location: string | null;
      sample_size: number;
      enough_data: boolean;
      caveat: string;
      top_skills: { skill: string; postings: number; share: number }[];
    }
  | {
      type: "document";
      id: string;
      title: string;
      kind_label: string;
      excerpt: string;
      needs_review: boolean;
      warnings: string[];
      href: string;
    }
  | {
      type: "interview";
      id: string;
      target: string;
      questions: { category: string; question: string }[];
      href: string;
    }
  | {
      type: "roadmap";
      id: string;
      title: string;
      target_role: string;
      progress: { milestones: number; completed: number; hours_total: number; hours_completed: number };
      milestones: { title: string; status: string; hours: number | null; due: string | null }[];
      warnings: string[];
      href: string;
    }
  | { type: "resume_analysis"; resume_id: string; overall_score: number; top_actions: string[] }
  | {
      type: "rewrite";
      kind: string;
      original: string;
      improved: string | null;
      what_changed: string | null;
      passed_integrity_check: boolean;
    }
  | {
      type: "applications";
      items: (Omit<JobLite, "id"> & { id: string | null; status: string; application_id?: string })[];
    }
  | { type: "action"; done: boolean; status?: string; job: JobLite };

export interface Approval {
  action: string;
  summary: string;
  job?: JobLite;
  status?: string;
}

export interface SavedMemoryNote {
  id: string;
  category: string;
  key: string;
  value: string;
}

export type ChatEvent =
  | { type: "conversation"; id: string; title: string | null; new: boolean }
  | { type: "status"; text: string; agent?: string; error?: boolean }
  | { type: "plan"; agents: { name: string; label: string }[]; routed_by: "model" | "keywords" }
  | {
      type: "tool";
      status: "start" | "end" | "error";
      agent: string;
      tool: string;
      id: string;
      summary?: string;
    }
  | { type: "token"; text: string }
  | { type: "memory"; items: SavedMemoryNote[] }
  | ({ type: "approval" } & Approval)
  | ({ type: "done"; message_id: string; answer: string } & AnswerMeta)
  | { type: "error"; message: string };

export interface AnswerMeta {
  agents: string[];
  routed_by?: string | null;
  cards: Card[];
  sources: Source[];
  citations: string[];
  memories_saved: SavedMemoryNote[];
  failed_agents: string[];
  /** Why the answer couldn't be written (AI provider problem); the answer then lists what was found. */
  degraded?: string | null;
  next_steps: { label: string; href: string }[];
}

export interface Conversation {
  id: string;
  title: string | null;
  created_at: string;
  updated_at: string;
}

export interface StoredMessage {
  id: string;
  role: "user" | "assistant" | "tool" | "system";
  content: string;
  meta: Partial<AnswerMeta> & { pending_approval?: Approval | null; resolved?: string };
  created_at: string;
}

export interface ConversationDetail extends Conversation {
  messages: StoredMessage[];
  pending_approval: Approval | null;
}
