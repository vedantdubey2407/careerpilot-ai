export type QuestionCategory = "technical" | "hr" | "behavioral" | "resume" | "project" | "job_specific";
export type Criterion =
  "technical_correctness" | "conceptual_understanding" | "clarity" | "relevance" | "depth" | "communication";

export interface Evaluation {
  id: string;
  answer: string;
  created_at: string;
  method: "ai_rubric" | "basic_checks" | null;
  scores: Partial<Record<Criterion, { score: number | null; reason: string }>>;
  average: number | null;
  subjective: boolean;
  strengths: string[];
  improvements: string[];
  feedback: string | null;
  improved_answer: string | null;
  improved_answer_withheld: string[];
}

export interface Question {
  id: string;
  position: number;
  category: QuestionCategory;
  category_label: string;
  question: string;
  about: string | null;
  source: "ai" | "template";
  answers: Evaluation[];
  answered: boolean;
}

export interface InterviewResult {
  questions: number;
  answered: number;
  scored: number;
  criteria: Record<Criterion, number | null>;
  overall: number | null;
  strongest: Criterion | null;
  weakest: Criterion | null;
  by_category: Record<string, number>;
  scale: string;
  compared_with?: { session_id: string; date: string; change: Partial<Record<Criterion, number>> };
}

export interface InterviewSession {
  id: string;
  target: string;
  job_id: string | null;
  status: "active" | "completed" | "abandoned";
  created_at: string;
  updated_at: string;
  notes: string[];
  question_sources: string[];
  next_question_id: string | null;
  progress: { answered: number; questions: number };
  result: InterviewResult | null;
  live: InterviewResult | null;
  questions: Question[];
  criteria: Record<Criterion, string>;
}
